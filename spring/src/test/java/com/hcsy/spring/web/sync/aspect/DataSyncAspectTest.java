package com.hcsy.spring.web.sync.aspect;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.Set;

import org.aspectj.lang.ProceedingJoinPoint;
import org.aspectj.lang.reflect.MethodSignature;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.AsyncSyncService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.SyncChangeType;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.event.ChangeEvent;
import com.hcsy.spring.web.sync.annotation.DataSync;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;
import reactor.util.context.Context;

@ExtendWith(MockitoExtension.class)
class DataSyncAspectTest {

    @Mock
    private AsyncSyncService asyncSyncService;

    private DataSyncAspect aspect;

    @BeforeEach
    void setUp() {
        aspect = new DataSyncAspect(asyncSyncService);
        lenient().when(asyncSyncService.syncNeo4jAsync(anyString(), anyString(), any()))
            .thenReturn(Mono.empty());
        lenient().when(asyncSyncService.syncWarehouseAsync(any(), any(), any(), any()))
            .thenReturn(Mono.empty());
    }

    @Test
    @DisplayName("业务成功时同时触发图谱与数仓同步")
    void triggersBothSyncsOnBusinessSuccess() throws Throwable {
        Mono<?> result = invoke(Mono.just(Result.success()), 42L);

        StepVerifier.create(result).expectNextCount(1).verifyComplete();

        verify(asyncSyncService).syncNeo4jAsync(anyString(), anyString(), any());
        verify(asyncSyncService).syncWarehouseAsync(any(), any(), any(), any());
    }

    @Test
    @DisplayName("业务失败时不触发图谱与数仓同步")
    void skipsBothSyncsOnBusinessFailure() throws Throwable {
        Mono<?> result = invoke(Mono.just(Result.error(HttpCode.CONFLICT, "冲突")), 42L);

        StepVerifier.create(result).expectNextCount(1).verifyComplete();

        verify(asyncSyncService, never()).syncNeo4jAsync(anyString(), anyString(), any());
        verify(asyncSyncService, never()).syncWarehouseAsync(any(), any(), any(), any());
    }

    @Test
    @DisplayName("业务错误码为 404 时同样不触发同步")
    void skipsSyncsOnNotFound() throws Throwable {
        Mono<?> result = invoke(Mono.just(Result.error(HttpCode.NOT_FOUND, "不存在")), 42L);

        StepVerifier.create(result).expectNextCount(1).verifyComplete();

        verify(asyncSyncService, never()).syncNeo4jAsync(anyString(), anyString(), any());
        verify(asyncSyncService, never()).syncWarehouseAsync(any(), any(), any(), any());
    }

    @Test
    @DisplayName("主流程异常时不触发同步")
    void skipsSyncsOnUpstreamError() throws Throwable {
        Mono<?> result = invoke(Mono.error(new IllegalStateException("上游异常")), 42L);

        StepVerifier.create(result).expectError(IllegalStateException.class).verify();

        verify(asyncSyncService, never()).syncNeo4jAsync(anyString(), anyString(), any());
        verify(asyncSyncService, never()).syncWarehouseAsync(any(), any(), any(), any());
    }

    @Test
    @DisplayName("数仓同步只下发本次变更的资源表")
    void dispatchesChangedResourceOnly() throws Throwable {
        Mono<?> result = invoke(Mono.just(Result.success()), 42L);

        StepVerifier.create(result).expectNextCount(1).verifyComplete();

        ArgumentCaptor<Set<String>> captor = ArgumentCaptor.forClass(Set.class);
        verify(asyncSyncService).syncWarehouseAsync(any(), any(), captor.capture(), any());
        assertEquals(Set.of(SyncResource.COMMENTS), captor.getValue());
    }

    @Test
    @DisplayName("图谱同步事件携带资源、变更类型与受影响主键")
    void dispatchesExactChangeEvent() throws Throwable {
        Mono<?> result = invoke(Mono.just(Result.success()), 42L);

        StepVerifier.create(result).expectNextCount(1).verifyComplete();

        ArgumentCaptor<ChangeEvent> captor = ArgumentCaptor.forClass(ChangeEvent.class);
        verify(asyncSyncService).syncNeo4jAsync(anyString(), anyString(), captor.capture());
        ChangeEvent event = captor.getValue();
        assertEquals(SyncResource.COMMENTS, event.getResource());
        assertEquals(SyncChangeType.DELETE.value(), event.getChangeType());
        assertEquals(42L, event.getIds().get(0));
        assertEquals(7L, event.getTriggerUserId());
    }

    @Test
    @DisplayName("删除评论按主键解析受影响记录")
    void resolvesDeleteIds() throws Throwable {
        Mono<?> result = invoke(Mono.just(Result.success()), 42L);

        StepVerifier.create(result).expectNextCount(1).verifyComplete();

        ArgumentCaptor<ChangeEvent> captor = ArgumentCaptor.forClass(ChangeEvent.class);
        verify(asyncSyncService).syncNeo4jAsync(anyString(), anyString(), captor.capture());
        assertTrue(captor.getValue().getIds().contains(42L));
    }

    @Test
    void usesAuthenticatedUserAsTargetForBindingEndpoints() throws Throwable {
        StepVerifier.create(invoke(Mono.just(Result.success()), null, true))
            .expectNextCount(1).verifyComplete();

        ArgumentCaptor<ChangeEvent> captor = ArgumentCaptor.forClass(ChangeEvent.class);
        verify(asyncSyncService).syncNeo4jAsync(anyString(), anyString(), captor.capture());
        assertEquals(List.of(7L), captor.getValue().getIds());
    }

    private Mono<?> invoke(Mono<Result<?>> upstream, Long id) throws Throwable {
        return invoke(upstream, id, false);
    }

    private Mono<?> invoke(Mono<Result<?>> upstream, Long id, boolean currentUserAsTarget) throws Throwable {
        ProceedingJoinPoint joinPoint = mock(ProceedingJoinPoint.class);
        MethodSignature signature = mock(MethodSignature.class);
        DataSync dataSync = mock(DataSync.class);

        when(joinPoint.proceed()).thenReturn(upstream);
        lenient().when(joinPoint.getSignature()).thenReturn(signature);
        lenient().when(joinPoint.getArgs()).thenReturn(new Object[] { id });
        lenient().when(signature.toShortString()).thenReturn("fixture.method");
        // description 只在业务成功的同步触发路径上被读取，失败用例不会走到，故声明为宽松桩
        lenient().when(dataSync.description()).thenReturn("测试描述");
        lenient().when(dataSync.resource()).thenReturn(SyncResource.COMMENTS);
        lenient().when(dataSync.changeType()).thenReturn(SyncChangeType.DELETE);
        lenient().when(dataSync.currentUserAsTarget()).thenReturn(currentUserAsTarget);

        Mono<?> result = (Mono<?>) aspect.handleDataSync(joinPoint, dataSync);
        return result.contextWrite(Context.of(
            UserContext.CONTEXT_KEY_USER_ID, 7L,
            UserContext.CONTEXT_KEY_USERNAME, "tester"));
    }
}
