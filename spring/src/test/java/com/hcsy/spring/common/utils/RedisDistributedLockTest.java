package com.hcsy.spring.common.utils;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Duration;
import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentMatchers;
import org.mockito.Mockito;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.ReactiveValueOperations;
import org.springframework.data.redis.core.script.RedisScript;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class RedisDistributedLockTest {
    // 验证该场景的预期行为
    @Test
    @DisplayName("获取锁失败时返回空结果")
    void returnsEmptyWhenLockBusy() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
            ArgumentMatchers.any())).thenReturn(Mono.just(false));
        StepVerifier.create(newLock(template).tryLock("k", 10)).verifyComplete();
    }

    // 验证锁被占用时按间隔重试，获取成功后返回锁标识
    @Test
    @DisplayName("阻塞获取分布式锁在占用时重试")
    void acquireLockRetriesUntilAcquired() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
            ArgumentMatchers.any()))
            .thenReturn(Mono.just(false), Mono.just(true));
        StepVerifier.create(newLock(template).acquireLock("k", 10))
            .expectNextCount(1)
            .verifyComplete();
        Mockito.verify(ops, times(2))
            .setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
                ArgumentMatchers.any());
    }

    @Test
    @DisplayName("零等待时首次抢锁失败立即返回429繁忙错误")
    void acquireLockReturnsBusyImmediatelyWhenMaxWaitIsZero() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
            ArgumentMatchers.any())).thenReturn(Mono.just(false));

        StepVerifier.create(newLock(template).acquireLock("k", 10, Duration.ZERO))
            .expectErrorSatisfies(error -> assertBusy(error))
            .verify();
        Mockito.verify(ops, times(1))
            .setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
                ArgumentMatchers.any());
    }

    @Test
    @DisplayName("超过最大等待时长后停止重试并返回429繁忙错误")
    void acquireLockStopsRetryingAfterMaxWait() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
            ArgumentMatchers.any())).thenReturn(Mono.just(false));

        StepVerifier.create(newLock(template).acquireLock("k", 10, Duration.ofMillis(30)))
            .expectErrorSatisfies(error -> assertBusy(error))
            .verify();
        Mockito.verify(ops, Mockito.atLeast(2))
            .setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
                ArgumentMatchers.any());
    }

    private static void assertBusy(Throwable error) {
        assertThat(error).isInstanceOf(BusinessException.class);
        BusinessException busy = (BusinessException) error;
        assertThat(busy.getHttpStatus()).isEqualTo(HttpCode.TOO_MANY_REQUESTS);
        assertThat(busy.getErrorMessage()).isEqualTo(Messages.LOCK_BUSY);
    }

    // 验证该场景的预期行为

    @Test
    @DisplayName("解锁脚本无结果时返回 false")
    void unlockDefaultsFalse() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        when(template.execute(ArgumentMatchers.any(), ArgumentMatchers.anyList(),
            ArgumentMatchers.anyList())).thenReturn(Flux.empty());
        StepVerifier.create(newLock(template).unlock("k", "v")).expectNext(false).verifyComplete();
    }

    @Test
    @DisplayName("续期脚本按持有者返回 1 为成功，否则为 false")
    void renewLockChecksOwnerResult() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        when(template.execute(any(RedisScript.class), anyList(), anyList()))
            .thenReturn(Flux.just(1L))
            .thenReturn(Flux.just(0L))
            .thenReturn(Flux.empty());
        RedisDistributedLock lock = newLock(template);

        StepVerifier.create(lock.renewLock("k", "owner-1", 10)).expectNext(true).verifyComplete();
        StepVerifier.create(lock.renewLock("k", "owner-2", 10)).expectNext(false).verifyComplete();
        StepVerifier.create(lock.renewLock("k", "missing", 10)).expectNext(false).verifyComplete();
        verify(template).execute(any(RedisScript.class), anyList(), ArgumentMatchers.eq(List.of("owner-1", "10")));
        verify(template).execute(any(RedisScript.class), anyList(), ArgumentMatchers.eq(List.of("owner-2", "10")));
    }

    @Test
    @DisplayName("usingLock 执行期间按心跳续期并在完成后只释放一次锁")
    void usingLockRenewsHeartbeatAndReleasesOnceOnComplete() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(anyString(), anyString(), any())).thenReturn(Mono.just(true));
        when(template.execute(any(RedisScript.class), anyList(), anyList())).thenReturn(Flux.just(1L));

        StepVerifier.withVirtualTime(() -> newLock(template)
            .usingLock("k", 3, 1000, () -> Mono.delay(Duration.ofSeconds(5)).thenReturn("done")))
            .expectSubscription()
            .expectNoEvent(Duration.ofMillis(500))
            .thenAwait(Duration.ofSeconds(3))
            .thenAwait(Duration.ofSeconds(2))
            .expectNext("done")
            .verifyComplete();

        verify(template, Mockito.atLeast(2)).execute(any(RedisScript.class), anyList(), anyList());
        verify(template, times(1)).execute(any(RedisScript.class), anyList(),
            ArgumentMatchers.argThat(args -> args != null && args.size() == 1));
        verify(template, Mockito.atLeastOnce()).execute(any(RedisScript.class), anyList(),
            ArgumentMatchers.argThat(args -> args != null && args.size() == 2));
    }

    @Test
    @DisplayName("usingLock 任务异常时释放锁，释放异常不覆盖任务原异常")
    void usingLockPreservesTaskErrorWhenUnlockFails() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(anyString(), anyString(), any())).thenReturn(Mono.just(true));
        when(template.execute(any(RedisScript.class), anyList(), anyList()))
            .thenReturn(Flux.error(new IllegalStateException("redis unlock down")));

        StepVerifier.create(newLock(template)
            .usingLock("k", 30, 1000, () -> Mono.error(new IllegalArgumentException("task failed"))))
            .expectErrorMatches(error -> "task failed".equals(error.getMessage()))
            .verify();

        verify(template, times(1)).execute(any(RedisScript.class), anyList(),
            ArgumentMatchers.argThat(args -> args != null && args.size() == 1));
    }

    @Test
    @DisplayName("usingLock 取消时停止心跳并释放锁")
    void usingLockReleasesLockOnCancellation() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(anyString(), anyString(), any())).thenReturn(Mono.just(true));
        when(template.execute(any(RedisScript.class), anyList(), anyList())).thenReturn(Flux.just(1L));

        var subscription = newLock(template).usingLock("k", 30, 1000, () -> Mono.never()).subscribe();
        subscription.dispose();

        verify(template, times(1)).execute(any(RedisScript.class), anyList(),
            ArgumentMatchers.argThat(args -> args != null && args.size() == 1));
    }

    @Test
    @DisplayName("usingLock 抢锁失败时不执行心跳也不释放锁")
    void usingLockDoesNotReleaseWhenAcquireFails() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(anyString(), anyString(), any())).thenReturn(Mono.just(false));

        StepVerifier.create(newLock(template).usingLock("k", 30, 0,
            () -> Mono.just("unreachable")))
            .expectErrorSatisfies(RedisDistributedLockTest::assertBusy)
            .verify();

        verify(template, never()).execute(any(RedisScript.class), anyList(), anyList());
    }

    private RedisDistributedLock newLock(ReactiveStringRedisTemplate template) {
        return new RedisDistributedLock(template, mock(SimpleLogger.class));
    }

    @Test
    @DisplayName("续期返回 false 或异常、释放返回 false 时仅告警且任务正常完成")
    void heartbeatAndReleaseFalseResultsOnlyLogWarnings() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(anyString(), anyString(), any())).thenReturn(Mono.just(true));
        when(template.execute(any(RedisScript.class), anyList(), anyList()))
            .thenAnswer(invocation -> {
                List<String> args = invocation.getArgument(2);
                return Flux.just(0L);
            });

        StepVerifier.withVirtualTime(() -> new RedisDistributedLock(template, logger)
            .usingLock("k", 3, 1000, () -> Mono.delay(Duration.ofSeconds(3)).thenReturn("ok")))
            .expectSubscription()
            .thenAwait(Duration.ofSeconds(3))
            .expectNext("ok")
            .verifyComplete();

        verify(logger, Mockito.atLeastOnce()).warning(contains("分布式锁续期失败"));
        verify(logger, Mockito.atLeastOnce()).warning(contains("释放分布式锁失败"));
    }

    @Test
    @DisplayName("acquireLock 的 maxWait 为 null 时立即按零等待处理")
    void acquireLockNullMaxWaitTreatedAsZero() {
        ReactiveStringRedisTemplate template = mock(ReactiveStringRedisTemplate.class);
        var ops = mock(ReactiveValueOperations.class);
        when(template.opsForValue()).thenReturn(ops);
        when(ops.setIfAbsent(anyString(), anyString(), any())).thenReturn(Mono.just(false));

        StepVerifier.create(newLock(template).acquireLock("k", 10, null))
            .expectErrorSatisfies(RedisDistributedLockTest::assertBusy)
            .verify();
    }
}
