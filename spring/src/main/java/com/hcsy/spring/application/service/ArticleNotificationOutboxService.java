package com.hcsy.spring.application.service;

import java.time.LocalDateTime;

import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.stereotype.Service;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 在文章发布事务中持久记录通知事件，并在后台确认投递到 RabbitMQ
 */
@Service
@RequiredArgsConstructor
public class ArticleNotificationOutboxService {

    private final DatabaseClient databaseClient;
    private final RabbitMQUtil rabbitMQUtil;
    private final SimpleLogger logger;

    /**
     * 将文章发布事件加入当前数据库事务的 outbox
     */
    public Mono<Void> enqueue(ArticlePublishedNotificationEvent event) {
        return databaseClient.sql(Scripts.INSERT_ARTICLE_NOTIFICATION_OUTBOX)
            .bind("eventId", event.eventId())
            .bind("articleId", event.articleId())
            .bind("authorId", event.authorId())
            .bind("authorName", event.authorName())
            .bind("title", event.title())
            .bind("publishedAt", LocalDateTime.parse(event.publishedAt()))
            .fetch()
            .rowsUpdated()
            .then();
    }

    /**
     * 投递待处理 outbox 事件，确认成功后标记完成，失败时保留记录并延迟重试
     */
    public Mono<Void> publishPending() {
        return databaseClient.sql(Scripts.SELECT_PENDING_ARTICLE_NOTIFICATION_OUTBOX)
            .map((row, metadata) -> new OutboxRow(
                row.get("id", Long.class),
                row.get("event_id", String.class),
                row.get("article_id", Long.class),
                row.get("author_id", Long.class),
                row.get("author_name", String.class),
                row.get("title", String.class),
                row.get("published_at", LocalDateTime.class)))
            .all()
            .flatMap(this::publishOne, 8)
            .then();
    }

    /**
     * 投递单条 outbox 记录并在发布确认后更新其状态
     */
    private Mono<Void> publishOne(OutboxRow row) {
        ArticlePublishedNotificationEvent event = new ArticlePublishedNotificationEvent(
            row.eventId(), row.articleId(), row.authorId(), row.authorName(), row.title(),
            row.publishedAt().toString());
        return rabbitMQUtil.sendMessage(RabbitQueues.ARTICLE_NOTIFY, event)
            .then(databaseClient.sql(Scripts.MARK_ARTICLE_NOTIFICATION_OUTBOX_SENT).bind("id", row.id()).fetch()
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
        logger.error(Messages.ARTICLE_NOTIFY_OUTBOX_RETRY + finalMessage, error);
        return databaseClient.sql(Scripts.MARK_ARTICLE_NOTIFICATION_OUTBOX_RETRY)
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
        Long articleId,
        Long authorId,
        String authorName,
        String title,
        LocalDateTime publishedAt) {
    }
}
