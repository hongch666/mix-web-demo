package com.hcsy.spring.common.utils;

import java.time.Duration;
import java.util.List;
import java.util.UUID;
import java.util.function.Supplier;

import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.exceptions.BusinessException;

import lombok.RequiredArgsConstructor;
import reactor.core.Disposable;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * Redis 响应式分布式锁，支持持有者校验解锁、心跳续期与 usingWhen 自动释放
 */
@Component
@RequiredArgsConstructor
public class RedisDistributedLock {

    private static final RedisScript<Long> UNLOCK_SCRIPT = RedisScript.of(
        Scripts.REDIS_UNLOCK, Long.class);
    private static final RedisScript<Long> RENEW_SCRIPT = RedisScript.of(
        Scripts.REDIS_RENEW_LOCK, Long.class);

    private final ReactiveStringRedisTemplate redisTemplate;
    private final SimpleLogger logger;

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
     * 阻塞式获取分布式锁，按固定间隔重试但受默认最大等待时长限制，兼容旧的两参调用
     */
    public Mono<String> acquireLock(String lockKey, long expireSeconds) {
        return acquireLock(lockKey, expireSeconds, Duration.ofMillis(Defaults.LOCK_ACQUIRE_MAX_WAIT_MS));
    }

    /**
     * 在指定最大等待时长内按固定间隔重试获取分布式锁，超时返回 429 繁忙错误
     */
    public Mono<String> acquireLock(String lockKey, long expireSeconds, Duration maxWait) {
        long maxWaitNanos = maxWait == null ? 0L : maxWait.toNanos();
        return Mono.defer(() -> attemptLock(lockKey, expireSeconds, maxWaitNanos, System.nanoTime()));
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

    /**
     * 通过 Lua 脚本校验锁持有者一致后延长锁过期时间，返回是否续期成功
     */
    public Mono<Boolean> renewLock(String lockKey, String lockValue, long expireSeconds) {
        return redisTemplate.execute(RENEW_SCRIPT, List.of(lockKey),
            List.of(lockValue, Long.toString(expireSeconds)))
            .next()
            .map(result -> result == 1L)
            .defaultIfEmpty(false);
    }

    /**
     * 在有限等待内获取锁并在持有期间周期续期，任务完成、异常或取消时通过 usingWhen 释放锁
     */
    public <T> Mono<T> usingLock(String lockKey, long expireSeconds, long maxWaitMs,
        Supplier<Mono<T>> taskSupplier) {
        return Mono.usingWhen(
            acquireLock(lockKey, expireSeconds, Duration.ofMillis(maxWaitMs)),
            lockValue -> withHeartbeat(lockKey, lockValue, expireSeconds, Mono.defer(taskSupplier::get)),
            lockValue -> releaseQuietly(lockKey, lockValue),
            (lockValue, error) -> releaseQuietly(lockKey, lockValue),
            lockValue -> releaseQuietly(lockKey, lockValue));
    }

    /**
     * 在已持有锁的任务执行期间按心跳周期续期，任务终止时停止续期，续期失败只记录告警
     */
    public <T> Mono<T> withHeartbeat(String lockKey, String lockValue, long expireSeconds, Mono<T> task) {
        Duration interval = Duration.ofSeconds(Math.max(1L, (long) (expireSeconds * Defaults.LOCK_HEARTBEAT_RATIO)));
        return Mono.using(
            () -> Flux.interval(interval, interval)
                .concatMap(tick -> Mono.defer(() -> renewLock(lockKey, lockValue, expireSeconds))
                    .onErrorResume(error -> {
                        logger.warning(String.format(Messages.LOCK_RENEW_FAIL, lockKey));
                        return Mono.just(false);
                    }))
                .subscribe(renewed -> {
                    if (!Boolean.TRUE.equals(renewed)) {
                        logger.warning(String.format(Messages.LOCK_RENEW_FAIL, lockKey));
                    }
                }, error -> logger.warning(String.format(Messages.LOCK_RENEW_FAIL, lockKey))),
            disposable -> task,
            Disposable::dispose);
    }

    /**
     * 单次抢锁，失败时按剩余等待时长退避重试或直接返回繁忙错误
     */
    private Mono<String> attemptLock(String lockKey, long expireSeconds, long maxWaitNanos, long startedAt) {
        return tryLock(lockKey, expireSeconds)
            .switchIfEmpty(Mono.defer(() -> {
                long remainingNanos = maxWaitNanos - (System.nanoTime() - startedAt);
                if (remainingNanos <= 0L) {
                    return Mono.error(BusinessException.builder()
                        .httpStatus(HttpCode.TOO_MANY_REQUESTS)
                        .errorMessage(Messages.LOCK_BUSY)
                        .build());
                }
                long delayNanos = Math.min(Defaults.LOCK_WAIT_INTERVAL_MS * 1_000_000L, remainingNanos);
                return Mono.delay(Duration.ofNanos(delayNanos))
                    .then(Mono.defer(() -> attemptLock(lockKey, expireSeconds, maxWaitNanos, startedAt)));
            }));
    }

    /**
     * 释放锁并吞掉释放异常与 false 结果，避免覆盖业务任务结果或在取消清理时产生二次错误
     */
    private Mono<Void> releaseQuietly(String lockKey, String lockValue) {
        return Mono.defer(() -> unlock(lockKey, lockValue))
            .doOnNext(released -> {
                if (!Boolean.TRUE.equals(released)) {
                    logger.warning(String.format(Messages.LOCK_RELEASE_FAIL, lockKey));
                }
            })
            .onErrorResume(error -> {
                logger.error(String.format(Messages.LOCK_RELEASE_FAIL, lockKey) + ": " + error.getMessage(), error);
                return Mono.just(false);
            })
            .then();
    }
}
