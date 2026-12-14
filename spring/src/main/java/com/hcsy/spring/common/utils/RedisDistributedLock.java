package com.hcsy.spring.common.utils;

import java.time.Duration;
import java.util.List;
import java.util.UUID;

import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Scripts;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * Redis 响应式分布式锁
 */
@Component
@RequiredArgsConstructor
public class RedisDistributedLock {

    private static final RedisScript<Long> UNLOCK_SCRIPT = RedisScript.of(
        Scripts.REDIS_UNLOCK, Long.class);

    private final ReactiveStringRedisTemplate redisTemplate;

    /**
     * 通过 setIfAbsent 抢占分布式锁并返回唯一锁持有者标识
     */
    public Mono<String> tryLock(String lockKey, long expireSeconds) {
        String lockValue = UUID.randomUUID().toString();
        return redisTemplate.opsForValue()
            .setIfAbsent(lockKey, lockValue, Duration.ofSeconds(expireSeconds))
            .filter(Boolean.TRUE::equals)
            .map(ignored -> lockValue);
    }

    /**
     * 阻塞式获取分布式锁，锁被占用时按固定间隔重试，直到前一个持有者释放后返回锁标识
     */
    public Mono<String> acquireLock(String lockKey, long expireSeconds) {
        return tryLock(lockKey, expireSeconds)
            .switchIfEmpty(Mono.defer(() -> Mono.delay(Duration.ofMillis(Defaults.LOCK_WAIT_INTERVAL_MS))
                .then(acquireLock(lockKey, expireSeconds))));
    }

    /**
     * 通过 Lua 脚本校验锁持有者一致后才释放分布式锁
     */
    public Mono<Boolean> unlock(String lockKey, String lockValue) {
        return redisTemplate.execute(UNLOCK_SCRIPT, List.of(lockKey), List.of(lockValue))
            .next()
            .map(result -> result == 1L)
            .defaultIfEmpty(false);
    }
}
