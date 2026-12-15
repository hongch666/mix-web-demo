package com.hcsy.spring.application.task;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.observability.MetricsRecorder;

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
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        StepVerifier.create(new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil).cleanupExpiredTokens())
            .verifyComplete();
        verify(service).cleanupExpiredTokens();
        verify(lock).unlock(anyString(), eq("lock"));
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    // 验证手动触发通过阻塞获取分布式锁串行执行，并在完成后释放锁
    @Test
    @DisplayName("手动清理等待分布式锁获取成功后执行并释放锁")
    void manualCleanupAcquiresWaitingLockAndReleases() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(lock.acquireLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil);

        StepVerifier.create(task.cleanupExpiredTokensManually())
            .verifyComplete();

        verify(service).cleanupExpiredTokens();
        verify(lock).acquireLock(anyString(), anyLong());
        verify(lock).unlock(anyString(), eq("lock"));
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }
}
