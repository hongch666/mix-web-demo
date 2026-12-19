package com.hcsy.spring.application.service.impl;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.constants.SyncChangeType;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.constants.SyncTarget;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ChangeEvent;
import com.hcsy.spring.entity.event.SyncEventMessage;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class AsyncSyncServiceImplTest {

    private static final Long USER_ID = 1L;
    private static final String USERNAME = "alice";

    @Mock
    private RabbitMQUtil rabbitMQUtil;
    @Mock
    private SimpleLogger logger;

    private AsyncSyncServiceImpl asyncSyncService;

    @BeforeEach
    void setUp() {
        asyncSyncService = new AsyncSyncServiceImpl(rabbitMQUtil, logger);
        lenient().when(rabbitMQUtil.sendMessage(anyString(), any())).thenReturn(Mono.empty());
    }

    @Test
    @DisplayName("文章变更按开关发布到 ES、向量与数仓队列并共享同一事件标识")
    void syncArticlePublishesTargetedQueuesWithSharedEventId() {
        ChangeEvent event = changeEvent();

        StepVerifier.create(asyncSyncService.syncArticleAsync(USER_ID, USERNAME, true, true, event))
            .verifyComplete();

        SyncEventMessage esMessage = captureMessage(RabbitQueues.ES_SYNC);
        SyncEventMessage vectorMessage = captureMessage(RabbitQueues.VECTOR_SYNC);
        SyncEventMessage warehouseMessage = captureMessage(RabbitQueues.WAREHOUSE_SYNC);
        assertEquals(SyncTarget.ES, esMessage.target());
        assertEquals(SyncTarget.VECTOR, vectorMessage.target());
        assertEquals(SyncTarget.WAREHOUSE, warehouseMessage.target());
        assertEventFields(esMessage);
        assertEventFields(vectorMessage);
        assertEventFields(warehouseMessage);
        assertEquals(event.getEventId(), esMessage.eventId());
        assertEquals(esMessage.eventId(), vectorMessage.eventId());
        assertEquals(esMessage.eventId(), warehouseMessage.eventId());
        verify(rabbitMQUtil, never()).sendMessage(eq(RabbitQueues.NEO4J_SYNC), any());
    }

    @Test
    @DisplayName("文章变更关闭 ES 与向量开关时只发布数仓事件")
    void syncArticleOnlyPublishesWarehouseWhenSwitchesDisabled() {
        StepVerifier.create(asyncSyncService.syncArticleAsync(USER_ID, USERNAME, false, false, changeEvent()))
            .verifyComplete();

        verify(rabbitMQUtil, never()).sendMessage(eq(RabbitQueues.ES_SYNC), any());
        verify(rabbitMQUtil, never()).sendMessage(eq(RabbitQueues.VECTOR_SYNC), any());
        assertEquals(SyncTarget.WAREHOUSE, captureMessage(RabbitQueues.WAREHOUSE_SYNC).target());
    }

    @Test
    @DisplayName("单队列发布失败时其他同步队列仍正常发布")
    void publishFailureOnOneQueueDoesNotBlockOtherQueues() {
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.ES_SYNC), any()))
            .thenReturn(Mono.error(new IllegalStateException("mq down")));

        StepVerifier.create(asyncSyncService.syncArticleAsync(USER_ID, USERNAME, true, true, changeEvent()))
            .verifyComplete();

        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.ES_SYNC), any());
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.VECTOR_SYNC), any());
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.WAREHOUSE_SYNC), any());
    }

    @Test
    @DisplayName("数仓同步事件发布到数仓队列并携带资源与变更类型")
    void syncWarehousePublishesWarehouseQueue() {
        ChangeEvent event = ChangeEvent.of(SyncResource.COMMENTS, SyncChangeType.DELETE, List.of(42L), "delete");

        StepVerifier
            .create(asyncSyncService.syncWarehouseAsync(USER_ID, USERNAME, Set.of(SyncResource.COMMENTS), event))
            .verifyComplete();

        SyncEventMessage message = captureMessage(RabbitQueues.WAREHOUSE_SYNC);
        assertEquals(SyncTarget.WAREHOUSE, message.target());
        assertEquals(SyncResource.COMMENTS, message.resource());
        assertEquals(SyncChangeType.DELETE.value(), message.changeType());
        assertEquals(List.of(42L), message.ids());
    }

    @Test
    @DisplayName("图谱同步事件发布到 Neo4j 队列并在发布失败时降级完成")
    void syncNeo4jPublishesQueueAndDegradesOnFailure() {
        ChangeEvent event = changeEvent();
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.NEO4J_SYNC), any()))
            .thenReturn(Mono.error(new IllegalStateException("mq down")));

        StepVerifier.create(asyncSyncService.syncNeo4jAsync("createArticle", "新增文章", event))
            .verifyComplete();

        SyncEventMessage message = captureMessage(RabbitQueues.NEO4J_SYNC);
        assertEquals(SyncTarget.NEO4J, message.target());
        assertEquals(event.getEventId(), message.eventId());
    }

    @Test
    @DisplayName("空事件不产生任何 MQ 发布")
    void nullEventPublishesNothing() {
        StepVerifier.create(asyncSyncService.syncArticleAsync(USER_ID, USERNAME, true, true, null))
            .verifyComplete();

        verify(rabbitMQUtil, never()).sendMessage(anyString(), any());
    }

    private SyncEventMessage captureMessage(String queue) {
        ArgumentCaptor<Object> captor = ArgumentCaptor.forClass(Object.class);
        verify(rabbitMQUtil).sendMessage(eq(queue), captor.capture());
        SyncEventMessage message = (SyncEventMessage) captor.getValue();
        assertNotNull(message);
        return message;
    }

    private void assertEventFields(SyncEventMessage message) {
        assertEquals(SyncEventMessage.CURRENT_SCHEMA_VERSION, message.schemaVersion());
        assertNotNull(message.eventId());
        assertEquals(SyncResource.ARTICLES, message.resource());
        assertEquals(SyncChangeType.UPDATE.value(), message.changeType());
        assertEquals(List.of(23304L), message.ids());
        assertEquals(SyncAction.EDIT.value(), message.action());
        assertEquals(7L, message.triggerUserId());
        assertEquals("alice", message.triggerUsername());
        assertNotNull(message.occurredAt());
    }

    private ChangeEvent changeEvent() {
        ChangeEvent event = ChangeEvent.of(SyncResource.ARTICLES, SyncChangeType.UPDATE, List.of(23304L),
            SyncAction.EDIT.value());
        event.setTriggerUserId(7L);
        event.setTriggerUsername("alice");
        return event;
    }
}
