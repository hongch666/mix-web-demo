package com.hcsy.spring.application.task;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.observability.MetricsRecorder;

import reactor.core.publisher.Mono;
import reactor.core.publisher.Sinks;
import reactor.test.StepVerifier;

class TokenCleanupTaskTest {
    // 验证该场景的预期行为
    @Test
    @DisplayName("获取任务锁后执行清理并释放锁")
    void cleansAndReleasesLock() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        StepVerifier.create(new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class)).cleanupExpiredTokens())
            .verifyComplete();
        verify(service).cleanupExpiredTokens();
        verify(lock).unlock(anyString(), eq("lock"));
    }

    // 验证手动触发不走分布式锁，且前一个清理未完成时后一个等待
    @Test
    @DisplayName("手动清理不使用分布式锁并等待前一个任务完成")
    void manualCleanupSkipsLockAndWaitsForPrevious() throws InterruptedException {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        AtomicInteger calls = new AtomicInteger();
        CountDownLatch firstStarted = new CountDownLatch(1);
        CountDownLatch secondCalled = new CountDownLatch(1);
        Sinks.Empty<Void> firstGate = Sinks.empty();
        when(service.cleanupExpiredTokens()).thenAnswer(invocation -> {
            if (calls.incrementAndGet() == 1) {
                firstStarted.countDown();
                return firstGate.asMono();
            }
            secondCalled.countDown();
            return Mono.empty();
        });
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class));

        task.cleanupExpiredTokensManually().subscribe();
        assertTrue(firstStarted.await(1, TimeUnit.SECONDS));
        task.cleanupExpiredTokensManually().subscribe();

        assertFalse(secondCalled.await(100, TimeUnit.MILLISECONDS));
        firstGate.tryEmitEmpty();
        assertTrue(secondCalled.await(1, TimeUnit.SECONDS));
        verifyNoInteractions(lock);
    }
}
