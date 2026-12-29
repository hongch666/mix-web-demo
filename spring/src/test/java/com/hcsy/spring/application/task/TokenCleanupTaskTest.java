package com.hcsy.spring.application.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Duration;
import java.util.UUID;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.observability.MetricsRecorder;

import reactor.core.Disposable;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class TokenCleanupTaskTest {
    // 验证该场景的预期行为
    @Test
    @DisplayName("获取任务锁后执行清理并释放锁")
    void cleansAndReleasesLock() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        stubHeartbeatPassthrough(lock);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        StepVerifier.create(new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil).cleanupExpiredTokens())
            .verifyComplete();
        verify(service).cleanupExpiredTokens();
        verify(lock).withHeartbeat(anyString(), eq("lock"), anyLong(), any());
        verify(lock).unlock(anyString(), eq("lock"));
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    @Test
    @DisplayName("定时任务重复订阅每次生成不同锁标识并分别释放")
    void scheduledCleanupCreatesFreshLockValuePerSubscription() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        stubHeartbeatPassthrough(lock);
        when(lock.tryLock(anyString(), anyLong()))
            .thenAnswer(invocation -> Mono.just(UUID.randomUUID().toString()));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), anyString())).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        Mono<Void> scheduled = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil).cleanupExpiredTokens();

        StepVerifier.create(scheduled).verifyComplete();
        StepVerifier.create(scheduled).verifyComplete();

        ArgumentCaptor<String> lockValues = ArgumentCaptor.forClass(String.class);
        verify(lock, times(2)).unlock(anyString(), lockValues.capture());
        assertThat(lockValues.getAllValues()).hasSize(2).doesNotHaveDuplicates();
        verify(lock, times(2)).tryLock(anyString(), anyLong());
    }

    // 验证手动触发通过带最大等待时长的分布式锁串行执行，并在完成后释放锁
    @Test
    @DisplayName("手动清理在有限等待内获取锁成功后执行并释放锁")
    void manualCleanupAcquiresWaitingLockAndReleases() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        stubHeartbeatPassthrough(lock);
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class))).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil);

        StepVerifier.create(task.cleanupExpiredTokensManually())
            .verifyComplete();

        verify(service).cleanupExpiredTokens();
        verify(lock).acquireLock(anyString(), anyLong(), any(Duration.class));
        verify(lock).unlock(anyString(), eq("lock"));
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    @Test
    @DisplayName("手动清理等待锁超时时传播繁忙错误且不执行清理")
    void manualCleanupPropagatesBusyErrorOnLockTimeout() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class)))
            .thenReturn(Mono.error(BusinessException.builder()
                .httpStatus(HttpCode.TOO_MANY_REQUESTS).errorMessage(Messages.LOCK_BUSY).build()));
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil);

        StepVerifier.create(task.cleanupExpiredTokensManually())
            .expectErrorSatisfies(TokenCleanupTaskTest::assertBusy)
            .verify();

        verify(lock, times(0)).unlock(anyString(), anyString());
        verify(service, times(0)).cleanupExpiredTokens();
    }

    @Test
    @DisplayName("定时任务抢不到 Redis 锁时正常完成并打印跳过日志")
    void scheduledSkipsAndLogsWhenTryLockFails() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.empty());
        TokenCleanupTask task = new TokenCleanupTask(service, logger, lock,
            mock(MetricsRecorder.class), mock(RabbitMQUtil.class));

        StepVerifier.create(task.cleanupExpiredTokens()).verifyComplete();

        verify(logger, times(1)).info(contains("获取分布式锁失败"));
        verify(service, never()).cleanupExpiredTokens();
        verify(lock, never()).unlock(anyString(), anyString());
    }

    @Test
    @DisplayName("定时任务取消时仍释放分布式锁并归还本地许可")
    void scheduledReleasesLockAndPermitOnCancellation() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        stubHeartbeatPassthrough(lock);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.never());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), mock(RabbitMQUtil.class));

        Disposable subscription = task.cleanupExpiredTokens().subscribe();
        subscription.dispose();

        verify(lock).unlock(anyString(), eq("lock"));
        // 本地许可已归还，下一次订阅可以再次进入抢锁
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.empty());
        StepVerifier.create(task.cleanupExpiredTokens()).verifyComplete();
    }

    @Test
    @DisplayName("释放锁异常只记录日志不影响任务完成")
    void unlockErrorIsSwallowedAndLogged() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        stubHeartbeatPassthrough(lock);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock")))
            .thenReturn(Mono.error(new IllegalStateException("unlock failed")));
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        TokenCleanupTask task = new TokenCleanupTask(service, logger, lock,
            mock(MetricsRecorder.class), rabbitMQUtil);

        StepVerifier.create(task.cleanupExpiredTokens()).verifyComplete();

        verify(logger).error(contains("释放分布式锁失败"), any(Throwable.class));
    }

    @Test
    @DisplayName("手动任务本地已占用时立即返回 429 不重复抢分布式锁")
    void manualReturnsBusyImmediatelyWhenLocalPermitOccupied() throws Exception {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        stubHeartbeatPassthrough(lock);
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class))).thenReturn(Mono.just("lock"));
        CountDownLatch running = new CountDownLatch(1);
        when(service.cleanupExpiredTokens()).thenAnswer(invocation -> {
            running.countDown();
            return Mono.never();
        });
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), mock(RabbitMQUtil.class));

        Disposable first = task.cleanupExpiredTokensManually().subscribe();
        try {
            assertThat(running.await(2, TimeUnit.SECONDS)).isTrue();
            StepVerifier.create(task.cleanupExpiredTokensManually())
                .expectErrorSatisfies(TokenCleanupTaskTest::assertBusy)
                .verify();

            verify(lock, times(1)).acquireLock(anyString(), anyLong(), any(Duration.class));
        } finally {
            first.dispose();
        }
        verify(lock).unlock(anyString(), eq("lock"));
    }

    @Test
    @DisplayName("定时任务本地许可已被占用时跳过执行")
    void scheduledSkipsWhenLocalPermitOccupied() throws Exception {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        stubHeartbeatPassthrough(lock);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        CountDownLatch running = new CountDownLatch(1);
        when(service.cleanupExpiredTokens()).thenAnswer(invocation -> {
            running.countDown();
            return Mono.never();
        });
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), mock(RabbitMQUtil.class));

        Disposable first = task.cleanupExpiredTokens().subscribe();
        try {
            assertThat(running.await(2, TimeUnit.SECONDS)).isTrue();
            StepVerifier.create(task.cleanupExpiredTokens()).verifyComplete();
            verify(lock, times(1)).tryLock(anyString(), anyLong());
        } finally {
            first.dispose();
        }
    }

    @Test
    @DisplayName("解锁返回 false 时只记录告警不影响任务完成")
    void unlockFalseResultDoesNotFailTask() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        stubHeartbeatPassthrough(lock);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(false));
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        TokenCleanupTask task = new TokenCleanupTask(service, logger, lock,
            mock(MetricsRecorder.class), rabbitMQUtil);

        StepVerifier.create(task.cleanupExpiredTokens()).verifyComplete();

        verify(logger).warning(contains("释放分布式锁失败"));
    }

    private static void stubHeartbeatPassthrough(RedisDistributedLock lock) {
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
    }

    private static void assertBusy(Throwable error) {
        assertThat(error).isInstanceOf(BusinessException.class);
        BusinessException business = (BusinessException) error;
        assertThat(business.getHttpStatus()).isEqualTo(HttpCode.TOO_MANY_REQUESTS);
        assertThat(business.getErrorMessage()).isEqualTo(Messages.LOCK_BUSY);
    }
}
