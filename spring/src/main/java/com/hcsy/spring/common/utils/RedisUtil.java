package com.hcsy.spring.common.utils;

import java.time.Duration;
import java.util.List;

import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.ScanOptions;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Scripts;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * Redis 响应式工具类
 */
@Component
@RequiredArgsConstructor
public class RedisUtil {

    private static final RedisScript<Long> COMPARE_DELETE_SCRIPT = RedisScript.of(Scripts.REDIS_UNLOCK, Long.class);

    private static final RedisScript<String> GET_AND_DELETE_SCRIPT = RedisScript.of(Scripts.REDIS_GET_AND_DELETE,
        String.class);

    private final ReactiveStringRedisTemplate redisTemplate;

    /**
     * 写入带过期时间的字符串键值
     */
    public Mono<Boolean> set(String key, String value, long timeoutSeconds) {
        return redisTemplate.opsForValue().set(key, value, Duration.ofSeconds(timeoutSeconds));
    }

    /**
     * 写入不过期的字符串键值
     */
    public Mono<Boolean> set(String key, String value) {
        return redisTemplate.opsForValue().set(key, value);
    }

    /**
     * 读取字符串键值
     */
    public Mono<String> get(String key) {
        return redisTemplate.opsForValue().get(key);
    }

    /**
     * 原子读取并删除一次性凭证，键不存在时返回空 Mono；走 Lua 脚本而不是 GETDEL 命令以兼容 Redis 6.0
     */
    public Mono<String> getAndDelete(String key) {
        return redisTemplate.execute(GET_AND_DELETE_SCRIPT, List.of(key))
            .filter(value -> !Scripts.REDIS_GET_AND_DELETE_MISSING.equals(value))
            .next();
    }

    /**
     * 批量读取多个字符串键值
     */
    public Mono<List<String>> batchGet(List<String> keys) {
        if (keys == null || keys.isEmpty()) {
            return Mono.just(List.of());
        }
        return redisTemplate.opsForValue().multiGet(keys);
    }

    /**
     * 删除单个 key 并返回是否删除成功
     */
    public Mono<Boolean> delete(String key) {
        return redisTemplate.delete(key).map(count -> count > 0);
    }

    /** 原子比较并删除匹配的键 */
    public Mono<Boolean> compareAndDelete(String key, String value) {
        return redisTemplate.execute(COMPARE_DELETE_SCRIPT, List.of(key), List.of(value))
            .next().map(result -> result == 1L).defaultIfEmpty(false);
    }

    /**
     * 执行 Lua 脚本并原样返回结果流，KEYS 与 ARGV 由调用方按脚本约定组装
     */
    public <T> Flux<T> executeScript(RedisScript<T> script, List<String> keys, List<String> args) {
        return redisTemplate.execute(script, keys, args);
    }

    /**
     * 向 Redis 频道发布消息
     */
    public Mono<Long> publish(String channel, String message) {
        return redisTemplate.convertAndSend(channel, message);
    }

    /**
     * 批量删除多个 key 并返回删除数量
     */
    public Mono<Long> delete(Iterable<String> keys) {
        return redisTemplate.delete(Flux.fromIterable(keys));
    }

    /**
     * 设置 key 的过期时间
     */
    public Mono<Boolean> expire(String key, long timeoutSeconds) {
        return redisTemplate.expire(key, Duration.ofSeconds(timeoutSeconds));
    }

    /**
     * 读取列表全部元素
     */
    public Mono<List<String>> getList(String key) {
        return redisTemplate.opsForList().range(key, 0, -1).collectList();
    }

    /**
     * 按 pattern SCAN 返回匹配的 key
     */
    public Flux<String> getKeys(String pattern) {
        return redisTemplate.scan(ScanOptions.scanOptions().match(pattern).count(200).build());
    }

    /**
     * 读取哈希字段的值
     */
    public Mono<String> getHash(String key, String hashKey) {
        return redisTemplate.<String, String>opsForHash().get(key, hashKey);
    }

    /**
     * 判断 key 是否存在
     */
    public Mono<Boolean> exists(String key) {
        return redisTemplate.hasKey(key);
    }

    /**
     * 读取集合全部成员
     */
    public Mono<List<String>> getSet(String key) {
        return redisTemplate.opsForSet().members(key).collectList();
    }

    /**
     * 返回集合大小
     */
    public Mono<Long> getSetSize(String key) {
        return redisTemplate.opsForSet().size(key).defaultIfEmpty(0L);
    }
}
