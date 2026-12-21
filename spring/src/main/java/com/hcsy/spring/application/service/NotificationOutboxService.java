package com.hcsy.spring.application.service;

import java.time.Duration;

import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.stereotype.Service;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;
import com.hcsy.spring.entity.event.InteractionNotificationEvent;
import com.hcsy.spring.entity.event.NotificationOutboxEvent;

import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 在业务事务中持久记录通知事件，并在后台确认投递到 RabbitMQ
 */
@Service
@RequiredArgsConstructor
public class NotificationOutboxService {

    private final DatabaseClient databaseClient;
    private final RabbitMQUtil rabbitMQUtil;
    private final SimpleLogger logger;
    private final ObjectMapper objectMapper;

    /**
     * 将文章发布事件加入当前数据库事务的 outbox
     */
    public Mono<Void> enqueue(ArticlePublishedNotificationEvent event) {
        return enqueue(event.eventId(), ArticlePublishedNotificationEvent.TYPE, event);
    }

    /** 将用户互动事件加入当前业务事务 */
    public Mono<Void> enqueue(InteractionNotificationEvent.Type type, Long recordId,
        InteractionNotificationEvent payload) {
        if (payload.senderId().equals(payload.receiverId())) {
            return Mono.empty();
        }
        return enqueue(type.eventId(recordId), type.value(), payload);
    }

    /**
     * 投递待处理 outbox 事件，确认成功后标记完成，失败时保留记录并延迟重试
     */
    public Mono<Void> publishPending() {
        return databaseClient.sql(Scripts.SELECT_PENDING_NOTIFICATION_OUTBOX)
            .map((row, metadata) -> new OutboxRow(
                row.get("id", Long.class),
                row.get("event_id", String.class),
                row.get("event_type", String.class),
                row.get("payload", String.class)))
            .all()
            .flatMap(this::publishOne, 8)
            .then();
    }

    /** 保存事件载荷及幂等键 */
    private Mono<Void> enqueue(String eventId, String eventType, Object payload) {
        return Mono.fromCallable(() -> objectMapper.writeValueAsString(payload))
            .flatMap(json -> databaseClient.sql(Scripts.INSERT_NOTIFICATION_OUTBOX)
                .bind("eventId", eventId)
                .bind("eventType", eventType)
                .bind("payload", json)
                .fetch()
                .rowsUpdated())
            .then();
    }

    /**
     * 投递单条 outbox 记录并在发布确认后更新其状态
     */
    private Mono<Void> publishOne(OutboxRow row) {
        return Mono.fromCallable(() -> new NotificationOutboxEvent(
            row.eventId(), row.eventType(), objectMapper.readTree(row.payload())))
            .flatMap(event -> rabbitMQUtil.sendRoutedMessage(RabbitQueues.NOTIFICATION_EVENT, event))
            .timeout(Duration.ofSeconds(15))
            .then(databaseClient.sql(Scripts.MARK_NOTIFICATION_OUTBOX_SENT).bind("id", row.id()).fetch()
                .rowsUpdated().then())
            .onErrorResume(error -> recordRetry(row.id(), error));
    }

    /**
     * 保存投递失败原因并安排下一次重试
     */
    private Mono<Void> recordRetry(Long id, Throwable error) {
        String message = error.getMessage() == null ? Messages.RABBITMQ_MESSAGE_UNCONFIRMED : error.getMessage();
        if (message.length() > 512) {
            message = message.substring(0, 512);
        }
        String finalMessage = message;
        logger.error(Messages.NOTIFICATION_OUTBOX_RETRY + finalMessage, error);
        return databaseClient.sql(Scripts.MARK_NOTIFICATION_OUTBOX_RETRY)
            .bind("id", id)
            .bind("lastError", finalMessage)
            .fetch()
            .rowsUpdated()
            .then();
    }

    /**
     * 保存 outbox 数据库查询结果
     */
    private record OutboxRow(
        Long id,
        String eventId,
        String eventType,
        String payload) {
    }
}
