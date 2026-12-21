package com.hcsy.spring.application.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDateTime;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.r2dbc.core.R2dbcEntityTemplate;
import org.springframework.data.r2dbc.core.ReactiveUpdateOperation;
import org.springframework.data.relational.core.query.Query;
import org.springframework.data.relational.core.query.Update;

import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;
import com.hcsy.spring.entity.event.NotificationOutboxEvent;
import com.hcsy.spring.entity.po.NotificationOutbox;
import com.hcsy.spring.infra.repository.NotificationOutboxRepository;

import com.fasterxml.jackson.databind.ObjectMapper;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class NotificationOutboxServiceTest {

    @Mock
    private NotificationOutboxRepository repository;
    @Mock
    private R2dbcEntityTemplate entityTemplate;
    @Mock
    private RabbitMQUtil rabbitMQUtil;
    @Mock
    private SimpleLogger logger;

    private NotificationOutboxService outboxService;

    @BeforeEach
    void setUp() {
        outboxService = new NotificationOutboxService(repository, entityTemplate, rabbitMQUtil, logger,
            new ObjectMapper());
    }

    @Test
    @DisplayName("入队时保存通知实体和驼峰 JSON 载荷")
    void enqueueSavesEntity() {
        when(repository.save(any(NotificationOutbox.class))).thenAnswer(call -> Mono.just(call.getArgument(0)));

        StepVerifier.create(outboxService.enqueue(articleEvent())).verifyComplete();

        ArgumentCaptor<NotificationOutbox> captor = ArgumentCaptor.forClass(NotificationOutbox.class);
        verify(repository).save(captor.capture());
        NotificationOutbox event = captor.getValue();
        assertThat(event.getId()).isNull();
        assertThat(event.getEventId()).isEqualTo("article-published:event-1");
        assertThat(event.getEventType()).isEqualTo("article_published");
        assertThat(event.getStatus()).isEqualTo(NotificationOutbox.Status.pending);
        assertThat(event.getAttempts()).isZero();
        assertThat(event.getPayload()).contains("\"articleId\":23304", "\"authorId\":3003");
    }

    @Test
    @DisplayName("重复事件视为已入队")
    void enqueueAcceptsDuplicateEvent() {
        when(repository.save(any(NotificationOutbox.class)))
            .thenReturn(Mono.error(new DuplicateKeyException("uk_event_id")));

        StepVerifier.create(outboxService.enqueue(articleEvent())).verifyComplete();
    }

    @Test
    @DisplayName("非重复键的插入失败继续传播")
    void enqueuePropagatesInsertFailure() {
        when(repository.save(any(NotificationOutbox.class)))
            .thenReturn(Mono.error(new IllegalStateException("insert failed")));

        StepVerifier.create(outboxService.enqueue(articleEvent()))
            .expectErrorMessage("insert failed")
            .verify();
    }

    @Test
    @DisplayName("确认投递后标记发送成功")
    void publishMarksConfirmedEventAsSent() {
        mockPendingEvent(0);
        var update = mockUpdate();
        when(rabbitMQUtil.sendRoutedMessage(eq(RabbitQueues.NOTIFICATION_EVENT), any(NotificationOutboxEvent.class)))
            .thenReturn(Mono.empty());

        StepVerifier.create(outboxService.publishPending()).verifyComplete();

        ArgumentCaptor<Update> captor = ArgumentCaptor.forClass(Update.class);
        verify(update).apply(captor.capture());
        assertThat(captor.getValue().getAssignments()).containsValue(NotificationOutbox.Status.sent);
    }

    @Test
    @DisplayName("第十次投递失败时标记为失败")
    void publishMarksExhaustedEventAsFailed() {
        mockPendingEvent(9);
        var update = mockUpdate();
        when(rabbitMQUtil.sendRoutedMessage(eq(RabbitQueues.NOTIFICATION_EVENT), any(NotificationOutboxEvent.class)))
            .thenReturn(Mono.error(new IllegalStateException("publish failed")));

        StepVerifier.create(outboxService.publishPending()).verifyComplete();

        ArgumentCaptor<Update> captor = ArgumentCaptor.forClass(Update.class);
        verify(update).apply(captor.capture());
        assertThat(captor.getValue().getAssignments()).containsValue(NotificationOutbox.Status.failed)
            .containsValue(10).containsValue("publish failed");
    }

    private ArticlePublishedNotificationEvent articleEvent() {
        return new ArticlePublishedNotificationEvent(
            "article-published:event-1", 23304L, 3003L, "作者", "微服务简介", "2026-12-19T16:49:28.638");
    }

    private void mockPendingEvent(int attempts) {
        NotificationOutbox event = new NotificationOutbox();
        event.setId(1L);
        event.setEventId("article-published:event-1");
        event.setEventType("article_published");
        event.setPayload("{}");
        event.setAttempts(attempts);
        when(repository.findTop100ByStatusAndNextAttemptAtLessThanEqualOrderByNextAttemptAtAscIdAsc(
            eq(NotificationOutbox.Status.pending), any(LocalDateTime.class))).thenReturn(Flux.just(event));
    }

    private ReactiveUpdateOperation.TerminatingUpdate mockUpdate() {
        var operation = mock(ReactiveUpdateOperation.ReactiveUpdate.class);
        var update = mock(ReactiveUpdateOperation.TerminatingUpdate.class);
        when(entityTemplate.update(NotificationOutbox.class)).thenReturn(operation);
        when(operation.matching(any(Query.class))).thenReturn(update);
        when(update.apply(any(Update.class))).thenReturn(Mono.just(1L));
        return update;
    }
}
