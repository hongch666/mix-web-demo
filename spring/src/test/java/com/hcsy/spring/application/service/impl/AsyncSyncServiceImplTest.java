package com.hcsy.spring.application.service.impl;

import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

import com.hcsy.spring.application.service.SyncOutboxService;
import com.hcsy.spring.common.constants.*;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ChangeEvent;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class AsyncSyncServiceImplTest {
    private final SyncOutboxService outbox = mock(SyncOutboxService.class);
    private final SimpleLogger logger = mock(SimpleLogger.class);
    private final AsyncSyncServiceImpl service = new AsyncSyncServiceImpl(outbox, logger);
    private final ChangeEvent event = ChangeEvent.of(SyncResource.ARTICLES, SyncChangeType.UPDATE, List.of(12L),
        "edit");

    @ParameterizedTest
    @CsvSource({ "true,true", "true,false", "false,true", "false,false" })
    void articleTargetsFollowOriginalSwitches(boolean es, boolean vector) {
        var targets = new ArrayList<String>();
        if (es) {
            targets.add(SyncTarget.ES);
        }
        if (vector) {
            targets.add(SyncTarget.VECTOR);
        }
        targets.add(SyncTarget.WAREHOUSE);
        when(outbox.enqueue(event, targets)).thenReturn(Mono.empty());
        StepVerifier.create(service.syncArticleAsync(1L, "用户", es, vector, event)).verifyComplete();
        verify(outbox).enqueue(same(event), eq(targets));
    }

    @Test
    void graphAndWarehouseUseOriginalEventAndSeparateTargets() {
        when(outbox.enqueue(same(event), anyList())).thenReturn(Mono.empty());
        StepVerifier.create(service.syncNeo4jAsync("方法", "描述", event)).verifyComplete();
        StepVerifier.create(service.syncWarehouseAsync(1L, "用户", Set.of(), event)).verifyComplete();
        verify(outbox).enqueue(event, List.of(SyncTarget.NEO4J));
        verify(outbox).enqueue(event, List.of(SyncTarget.WAREHOUSE));
    }

    @Test
    void enqueueErrorIsLoggedAndPreservesOriginalSideEffectSemantics() {
        when(outbox.enqueue(event, List.of(SyncTarget.NEO4J)))
            .thenReturn(Mono.error(new IllegalStateException("入队失败")));
        StepVerifier.create(service.syncNeo4jAsync("方法", "描述", event)).verifyComplete();
        verify(logger).error(eq(Messages.SYNC_OUTBOX_ENQUEUE_FAILED), any(Object[].class));
    }

    @Test
    void nullEventsSkipPersistence() {
        StepVerifier.create(service.syncArticleAsync(null, null, true, true, null)).verifyComplete();
        StepVerifier.create(service.syncNeo4jAsync("方法", "描述", null)).verifyComplete();
        StepVerifier.create(service.syncWarehouseAsync(null, null, Set.of(), null)).verifyComplete();
        verifyNoInteractions(outbox);
    }
}
