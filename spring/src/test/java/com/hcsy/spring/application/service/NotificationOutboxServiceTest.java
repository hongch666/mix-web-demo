package com.hcsy.spring.application.service;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;

import java.util.LinkedHashMap;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.r2dbc.core.FetchSpec;

import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;

import com.fasterxml.jackson.databind.ObjectMapper;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class NotificationOutboxServiceTest {

    @Mock
    private DatabaseClient databaseClient;
    @Mock
    private DatabaseClient.GenericExecuteSpec executeSpec;
    @Mock
    private FetchSpec<Map<String, Object>> fetchSpec;
    @Mock
    private RabbitMQUtil rabbitMQUtil;
    @Mock
    private SimpleLogger logger;

    private NotificationOutboxService outboxService;

    @BeforeEach
    void setUp() {
        outboxService = new NotificationOutboxService(databaseClient, rabbitMQUtil, logger, new ObjectMapper());
    }

    @Test
    @DisplayName("入队文章发布通知时绑定全部 outbox 字段并执行插入")
    void enqueueBindsFieldsAndExecutesInsert() {
        Map<String, Object> boundValues = new LinkedHashMap<>();
        when(databaseClient.sql(Scripts.INSERT_NOTIFICATION_OUTBOX)).thenReturn(executeSpec);
        when(executeSpec.bind(anyString(), any())).thenAnswer(invocation -> {
            boundValues.put(invocation.getArgument(0), invocation.getArgument(1));
            return executeSpec;
        });
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.rowsUpdated()).thenReturn(Mono.just(1L));
        ArticlePublishedNotificationEvent event = new ArticlePublishedNotificationEvent(
            "article-published:event-1", 23304L, 3003L, "chusc", "微服务简介", "2026-12-19T16:49:28.638");

        StepVerifier.create(outboxService.enqueue(event)).verifyComplete();

        assertThat(boundValues)
            .containsEntry("eventId", "article-published:event-1")
            .containsEntry("eventType", "article_published");
        assertThat((String) boundValues.get("payload")).contains("\"articleId\":23304", "\"authorId\":3003");
    }

    @Test
    @DisplayName("outbox 插入失败时向上传递错误")
    void enqueuePropagatesInsertFailure() {
        when(databaseClient.sql(Scripts.INSERT_NOTIFICATION_OUTBOX)).thenReturn(executeSpec);
        when(executeSpec.bind(anyString(), any())).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.rowsUpdated()).thenReturn(Mono.error(new IllegalStateException("insert failed")));
        ArticlePublishedNotificationEvent event = new ArticlePublishedNotificationEvent(
            "article-published:event-2", 23304L, 3003L, "chusc", "微服务简介", "2026-12-19T16:49:28.638");

        StepVerifier.create(outboxService.enqueue(event))
            .expectErrorMatches(error -> error.getMessage().equals("insert failed"))
            .verify();
    }
}
