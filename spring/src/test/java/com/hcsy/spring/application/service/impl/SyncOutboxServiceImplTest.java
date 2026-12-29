package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import java.nio.charset.StandardCharsets;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.mockito.ArgumentCaptor;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.SyncOutboxService;
import com.hcsy.spring.common.constants.*;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.properties.SyncOutboxProperties;
import com.hcsy.spring.entity.event.ChangeEvent;
import com.hcsy.spring.entity.po.SyncEventOutbox;
import com.hcsy.spring.infra.repository.SyncEventOutboxRepository;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.rabbitmq.client.AMQP;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.rabbitmq.OutboundMessage;
import reactor.rabbitmq.OutboundMessageResult;
import reactor.test.StepVerifier;

class SyncOutboxServiceImplTest {
    private final SyncEventOutboxRepository repository = mock(SyncEventOutboxRepository.class);
    private final RabbitMQUtil mq = mock(RabbitMQUtil.class);
    private final List<SyncEventOutbox> inserted = new ArrayList<>();

    private final TransactionalOperator transaction = mock(TransactionalOperator.class,
        invocation -> invocation.getArgument(0));
    private SyncOutboxService service;

    @BeforeEach
    void setup() {
        service = new SyncOutboxServiceImpl(repository, mq, new ObjectMapper(), transaction,
            new SyncOutboxProperties(60),
            mock(SimpleLogger.class));
    }

    void stubInsert() {
        when(repository.upsert(anyString(), anyString(), anyString(), anyString(), anyString(), nullable(String.class)))
            .thenAnswer(invocation -> {
                var row = new SyncEventOutbox();
                row.setEventId(invocation.getArgument(0));
                row.setTarget(invocation.getArgument(1));
                row.setPayload(invocation.getArgument(4));
                row.setDedupeKey(invocation.getArgument(5));
                inserted.add(row);
                return Mono.just(1);
            });
    }

    void stubRows(List<SyncEventOutbox> rows) {
        when(repository.findTop100ByStatusAndNextAttemptAtLessThanEqualOrderByNextAttemptAtAscIdAsc(
            eq(SyncEventOutbox.Status.pending), any())).thenReturn(Flux.fromIterable(rows));
        when(repository.deleteSentBefore(any(), eq(1000))).thenReturn(Mono.just(0));
        when(repository.deleteFailedBefore(any(), eq(1000))).thenReturn(Mono.just(0));
    }

    @Test
    void articleInsertExpandsTargetsWithSharedEventAndRawJson() throws Exception {
        stubInsert();
        StepVerifier.create(service.enqueue(event(SyncAction.ADD),
            List.of(SyncTarget.ES, SyncTarget.VECTOR, SyncTarget.NEO4J, SyncTarget.WAREHOUSE))).verifyComplete();
        assertThat(inserted).extracting(SyncEventOutbox::getTarget)
            .containsExactly(SyncTarget.ES, SyncTarget.VECTOR, SyncTarget.NEO4J, SyncTarget.WAREHOUSE);
        ObjectMapper mapper = new ObjectMapper();
        assertThat(mapper.readTree(inserted.get(0).getPayload()).get("event_id").asText())
            .isEqualTo(mapper.readTree(inserted.get(3).getPayload()).get("event_id").asText());
    }

    @Test
    void viewUsesWindowKeyAndOnlyRefreshesPendingRows() {
        stubInsert();
        StepVerifier.create(service.enqueue(event(SyncAction.VIEW), List.of(SyncTarget.NEO4J, SyncTarget.WAREHOUSE)))
            .verifyComplete();
        assertThat(inserted.get(0).getDedupeKey()).startsWith("view:neo4j:2:");
        assertThat(inserted.get(1).getDedupeKey()).startsWith("view:warehouse:2:");
    }

    @Test
    void emptyTargetsSkipPersistence() {
        StepVerifier.create(service.enqueue(event(SyncAction.EDIT), List.of())).verifyComplete();
        verifyNoInteractions(repository);
    }

    @Test
    void storageFailurePropagatesToBusinessTransaction() {
        when(repository.upsert(anyString(), anyString(), anyString(), anyString(), anyString(), nullable(String.class)))
            .thenThrow(new IllegalStateException("数据库写入失败"));
        StepVerifier.create(service.enqueue(event(SyncAction.ADD), List.of(SyncTarget.WAREHOUSE)))
            .expectError(IllegalStateException.class).verify();
    }

    @ParameterizedTest
    @CsvSource({ "0,1,pending,2", "8,9,pending,300", "9,10,failed,300" })
    void publishFailureUsesCappedBackoffAndAttemptGuard(int previous, int attempts, String status, long delay) {
        SyncEventOutbox row = row(1L, previous);
        stubRows(List.of(row));
        when(mq.sendJsonBatch(anyString(), anyMap())).thenReturn(Flux.error(new IllegalStateException("发布失败")));
        when(repository.recordRetry(eq(1L), eq("event-1"), eq(previous), eq(attempts), eq(status), any(), eq("发布失败")))
            .thenReturn(Mono.just(1));
        LocalDateTime before = LocalDateTime.now();
        StepVerifier.create(service.publishPending()).verifyComplete();
        ArgumentCaptor<LocalDateTime> next = ArgumentCaptor.forClass(LocalDateTime.class);
        verify(repository).recordRetry(eq(1L), eq("event-1"), eq(previous), eq(attempts), eq(status), next.capture(),
            eq("发布失败"));
        assertThat(next.getValue()).isBetween(before.plusSeconds(delay), LocalDateTime.now().plusSeconds(delay));
    }

    @Test
    void partialConfirmMarksOnlyAcknowledgedRowsAndRetriesReturnedRow() {
        var acknowledged = row(1L, 0);
        stubRows(List.of(acknowledged, row(2L, 0)));
        when(repository.markSent(acknowledged.getId(), acknowledged.getAttempts(), acknowledged.getEventId()))
            .thenReturn(Mono.just(1));
        var first = confirm(1L, false);
        var second = confirm(2L, true);
        when(mq.sendJsonBatch(anyString(), anyMap())).thenReturn(Flux.just(first, second));
        when(repository.recordRetry(eq(2L), anyString(), eq(0), eq(1), eq("pending"), any(), anyString()))
            .thenReturn(Mono.just(1));
        StepVerifier.create(service.publishPending()).verifyComplete();
        verify(repository).markSent(acknowledged.getId(), acknowledged.getAttempts(), acknowledged.getEventId());
        verify(repository).recordRetry(eq(2L), eq("event-2"), eq(0), eq(1), eq("pending"), any(), anyString());
    }

    @Test
    void concurrentConfirmCallbacksMarkEveryAcknowledgedRowSent() throws Exception {
        int count = 12;
        List<SyncEventOutbox> rows = new ArrayList<>();
        for (long id = 1; id <= count; id++) {
            rows.add(row(id, 0));
        }
        stubRows(rows);
        for (SyncEventOutbox row : rows) {
            when(repository.markSent(row.getId(), row.getAttempts(), row.getEventId()))
                .thenReturn(Mono.just(1));
        }
        when(mq.sendJsonBatch(anyString(), anyMap())).thenReturn(Flux.create(sink -> {
            ExecutorService pool = Executors.newFixedThreadPool(4);
            CountDownLatch emitted = new CountDownLatch(count);
            for (SyncEventOutbox row : rows) {
                pool.submit(() -> {
                    try {
                        sink.next(confirm(row.getId(), false));
                    } finally {
                        emitted.countDown();
                    }
                });
            }
            try {
                emitted.await(5, TimeUnit.SECONDS);
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
            } finally {
                pool.shutdownNow();
                sink.complete();
            }
        }));

        StepVerifier.create(service.publishPending()).verifyComplete();

        for (SyncEventOutbox row : rows) {
            verify(repository).markSent(row.getId(), row.getAttempts(), row.getEventId());
        }
    }

    SyncEventOutbox row(Long id, int attempts) {
        SyncEventOutbox row = new SyncEventOutbox();
        row.setId(id);
        row.setEventId("event-" + id);
        row.setTarget(SyncTarget.ES);
        row.setPayload("{}");
        row.setAttempts(attempts);
        return row;
    }

    OutboundMessageResult confirm(Long id, boolean returned) {
        OutboundMessage message = new OutboundMessage("", RabbitQueues.ES_SYNC,
            new AMQP.BasicProperties.Builder().messageId(id.toString()).build(), "{}".getBytes(StandardCharsets.UTF_8));
        OutboundMessageResult result = mock(OutboundMessageResult.class);
        when(result.getOutboundMessage()).thenReturn(message);
        when(result.isAck()).thenReturn(true);
        when(result.isReturned()).thenReturn(returned);
        return result;
    }
    ChangeEvent event(SyncAction action) {
        return ChangeEvent.of(SyncResource.ARTICLES,
            SyncChangeType.fromAction(action), List.of(2L), action.value());
    }
    @Test
    void originalEventIdentityAndTriggerContextSurvivePersistence() throws Exception {
        stubInsert();
        var original = event(SyncAction.EDIT);
        original.setTriggerUserId(7L);
        original.setTriggerUsername("触发用户");
        StepVerifier.create(service.enqueue(original, List.of(SyncTarget.NEO4J))).verifyComplete();
        var payload = new ObjectMapper().readTree(inserted.get(0).getPayload());
        assertThat(payload.get("event_id").asText()).isEqualTo(original.getEventId());
        assertThat(payload.get("occurred_at").asText()).isEqualTo(original.getOccurredAt());
        assertThat(payload.get("trigger_user_id").asLong()).isEqualTo(7L);
        assertThat(payload.get("trigger_username").asText()).isEqualTo("触发用户");
    }

    @Test
    void emptyIdsRetainOriginalFullSyncMeaning() throws Exception {
        stubInsert();
        var original = event(SyncAction.EDIT);
        original.setIds(List.of());
        StepVerifier.create(service.enqueue(original, List.of(SyncTarget.NEO4J))).verifyComplete();
        assertThat(new ObjectMapper().readTree(inserted.get(0).getPayload()).get("ids").size()).isZero();
    }
}
