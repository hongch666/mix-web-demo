package com.hcsy.spring.application.service;

import java.time.Duration;
import java.time.LocalDateTime;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.r2dbc.core.R2dbcEntityTemplate;
import org.springframework.data.relational.core.query.Criteria;
import org.springframework.data.relational.core.query.Query;
import org.springframework.data.relational.core.query.Update;
import org.springframework.stereotype.Service;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;
import com.hcsy.spring.entity.event.InteractionNotificationEvent;
import com.hcsy.spring.entity.event.NotificationOutboxEvent;
import com.hcsy.spring.entity.po.NotificationOutbox;
import com.hcsy.spring.infra.repository.NotificationOutboxRepository;

import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 在业务事务中持久记录通知事件，并在后台确认投递到 RabbitMQ
 */
@Service
@RequiredArgsConstructor
public class NotificationOutboxService {

    private final NotificationOutboxRepository repository;
    private final R2dbcEntityTemplate entityTemplate;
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
        return Mono.defer(() -> repository
            .findTop100ByStatusAndNextAttemptAtLessThanEqualOrderByNextAttemptAtAscIdAsc(
                NotificationOutbox.Status.pending, LocalDateTime.now())
            .flatMap(this::publishOne, 8)
            .then());
    }

    /** 保存事件载荷及幂等键 */
    private Mono<Void> enqueue(String eventId, String eventType, Object payload) {
        return Mono.fromCallable(() -> {
            LocalDateTime now = LocalDateTime.now();
            NotificationOutbox event = new NotificationOutbox();
            event.setEventId(eventId);
            event.setEventType(eventType);
            event.setPayload(objectMapper.writeValueAsString(payload));
            event.setStatus(NotificationOutbox.Status.pending);
            event.setAttempts(0);
            event.setNextAttemptAt(now);
            event.setLastError("");
            event.setCreatedAt(now);
            return event;
        })
            .flatMap(event -> repository.save(event)
                .onErrorResume(DuplicateKeyException.class, ignored -> Mono.empty()))
            .then();
    }

    /**
     * 投递单条 outbox 记录并在发布确认后更新其状态
     */
    private Mono<Void> publishOne(NotificationOutbox row) {
        return Mono.fromCallable(() -> new NotificationOutboxEvent(
            row.getEventId(), row.getEventType(), objectMapper.readTree(row.getPayload())))
            .flatMap(event -> rabbitMQUtil.sendRoutedMessage(RabbitQueues.NOTIFICATION_EVENT, event))
            .timeout(Duration.ofSeconds(15))
            .then(Mono.defer(() -> entityTemplate.update(NotificationOutbox.class)
                .matching(Query.query(Criteria.where("id").is(row.getId())
                    .and("status").is(NotificationOutbox.Status.pending)))
                .apply(Update.update("status", NotificationOutbox.Status.sent)
                    .set("sentAt", LocalDateTime.now()).set("lastError", ""))))
            .then()
            .onErrorResume(error -> recordRetry(row, error));
    }

    /** 保存失败原因和退避时间，通过尝试次数条件避免并发覆盖 */
    private Mono<Void> recordRetry(NotificationOutbox row, Throwable error) {
        String message = error.getMessage() == null ? Messages.RABBITMQ_MESSAGE_UNCONFIRMED : error.getMessage();
        if (message.length() > 512) {
            message = message.substring(0, 512);
        }
        logger.error(Messages.NOTIFICATION_OUTBOX_RETRY + message, error);
        int attempts = row.getAttempts() + 1;
        long delaySeconds = Math.min(1L << Math.min(attempts, 8), 300);
        return entityTemplate.update(NotificationOutbox.class)
            .matching(Query.query(Criteria.where("id").is(row.getId())
                .and("status").is(NotificationOutbox.Status.pending)
                .and("attempts").is(row.getAttempts())))
            .apply(Update.update("status", attempts >= 10
                ? NotificationOutbox.Status.failed
                : NotificationOutbox.Status.pending)
                .set("attempts", attempts)
                .set("nextAttemptAt", LocalDateTime.now().plusSeconds(delaySeconds))
                .set("lastError", message))
            .then();
    }
}
