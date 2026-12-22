package com.hcsy.spring.common.utils;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentMatchers;
import org.mockito.Mockito;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.ReactiveValueOperations;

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
        Mockito.verify(ops, Mockito.times(2))
            .setIfAbsent(ArgumentMatchers.anyString(), ArgumentMatchers.anyString(),
                ArgumentMatchers.any());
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
