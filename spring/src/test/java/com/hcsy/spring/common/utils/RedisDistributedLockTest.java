package com.hcsy.spring.common.utils;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.when;

import java.time.Duration;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentMatchers;
import org.mockito.Mockito;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.ReactiveValueOperations;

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
        StepVerifier.create(new RedisDistributedLock(template).tryLock("k", 10)).verifyComplete();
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
        StepVerifier.create(new RedisDistributedLock(template).acquireLock("k", 10))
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

        StepVerifier.create(new RedisDistributedLock(template).acquireLock("k", 10, Duration.ZERO))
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

        StepVerifier.create(new RedisDistributedLock(template).acquireLock("k", 10, Duration.ofMillis(30)))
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
        StepVerifier.create(new RedisDistributedLock(template).unlock("k", "v")).expectNext(false).verifyComplete();
    }
}
