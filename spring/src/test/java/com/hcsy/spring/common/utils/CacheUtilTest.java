package com.hcsy.spring.common.utils;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.lang.reflect.Field;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentMatchers;
import org.springframework.data.redis.connection.ReactiveSubscription;
import org.springframework.data.redis.listener.ChannelTopic;
import org.springframework.data.redis.listener.ReactiveRedisMessageListenerContainer;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import reactor.core.Disposable;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.core.publisher.Sinks;
import reactor.test.StepVerifier;

class CacheUtilTest {
    private static final CacheUtil.CacheOptions<String> OPTIONS = CacheUtil.CacheOptions.fixed("test", "channel", 10,
        60, 10);

    // 验证该场景的预期行为
    @Test
    @DisplayName("缓存选项拒绝无效参数")
    void rejectsInvalidOptions() {
        assertThrows(IllegalArgumentException.class, () -> new CacheUtil.CacheOptions<>("", "channel", 1, 1, 1));
        assertThrows(IllegalArgumentException.class, () -> new CacheUtil.CacheOptions<>("name", "channel", 0, 1, 1));
    }

    // 验证该场景的预期行为

    @Test
    @DisplayName("缓存未命中时加载源数据并写入本地缓存")
    void loadsSourceOnMiss() {
        RedisUtil redis = mock(RedisUtil.class);
        ReactiveRedisMessageListenerContainer listener = mock(ReactiveRedisMessageListenerContainer.class);
        when(listener.receive(ArgumentMatchers.any(ChannelTopic[].class)))
            .thenReturn(Flux.empty());
        when(redis.get("k")).thenReturn(Mono.empty());
        when(redis.set("k", "\"v\"", 10)).thenReturn(Mono.just(true));
        CacheUtil util = new CacheUtil(redis, new ObjectMapper(), listener,
            mock(SimpleLogger.class));
        var options = CacheUtil.CacheOptions.<String>fixed("test", "channel", 10, 60, 10);
        StepVerifier.create(util.get(options, "local", "k", String.class, () -> Mono.just("v")))
            .expectNext("v").verifyComplete();
        assertEquals("test", options.name());
    }

    @Test
    @DisplayName("evict 先删除 L2 再清本机 L1 并广播，key 不存在返回 false 时仍正常失效")
    void evictDeletesL2BeforeLocalClearAndBroadcastEvenWhenKeyAbsent() {
        RedisUtil redis = mock(RedisUtil.class);
        ReactiveRedisMessageListenerContainer listener = mock(ReactiveRedisMessageListenerContainer.class);
        when(listener.receive(ArgumentMatchers.any(ChannelTopic[].class))).thenReturn(Flux.empty());
        List<String> order = new ArrayList<>();
        when(redis.get("k")).thenReturn(Mono.empty(), Mono.just("\"fresh\""));
        when(redis.set(eq("k"), anyString(), anyLong())).thenReturn(Mono.just(true));
        when(redis.delete("k")).thenAnswer(invocation -> {
            order.add("deleteL2");
            return Mono.just(false);
        });
        when(redis.publish(eq("channel"), anyString())).thenAnswer(invocation -> {
            order.add("publish");
            return Mono.just(1L);
        });
        CacheUtil util = new CacheUtil(redis, new ObjectMapper(), listener, mock(SimpleLogger.class));

        StepVerifier.create(util.get(OPTIONS, "local", "k", String.class, () -> Mono.just("v")))
            .expectNext("v").verifyComplete();
        StepVerifier.create(util.evict("k", OPTIONS)).verifyComplete();
        AtomicInteger loaderCalls = new AtomicInteger();
        StepVerifier.create(util.get(OPTIONS, "local", "k", String.class, () -> {
            loaderCalls.incrementAndGet();
            return Mono.just("source-fresh");
        })).expectNext("fresh").verifyComplete();

        assertEquals(List.of("deleteL2", "publish"), order);
        assertThat(loaderCalls.get()).isZero();
        verify(redis).publish(eq("channel"), anyString());
    }

    @Test
    @DisplayName("L2 删除抛异常时传播错误、不清本机 L1 且不广播失效")
    void evictPropagatesErrorAndSkipsLocalClearAndBroadcastWhenL2Fails() {
        RedisUtil redis = mock(RedisUtil.class);
        ReactiveRedisMessageListenerContainer listener = mock(ReactiveRedisMessageListenerContainer.class);
        when(listener.receive(ArgumentMatchers.any(ChannelTopic[].class))).thenReturn(Flux.empty());
        when(redis.get("k")).thenReturn(Mono.empty());
        when(redis.set(eq("k"), anyString(), anyLong())).thenReturn(Mono.just(true));
        when(redis.delete("k")).thenReturn(Mono.error(new IllegalStateException("redis down")));
        CacheUtil util = new CacheUtil(redis, new ObjectMapper(), listener, mock(SimpleLogger.class));

        StepVerifier.create(util.get(OPTIONS, "local", "k", String.class, () -> Mono.just("cached")))
            .expectNext("cached").verifyComplete();
        StepVerifier.create(util.evict("k", OPTIONS))
            .expectErrorMatches(error -> "redis down".equals(error.getMessage()))
            .verify();

        verify(redis, never()).publish(anyString(), anyString());
        AtomicInteger loaderCalls = new AtomicInteger();
        StepVerifier.create(util.get(OPTIONS, "local", "k", String.class, () -> {
            loaderCalls.incrementAndGet();
            return Mono.just("should-not-load");
        })).expectNext("cached").verifyComplete();
        assertThat(loaderCalls.get()).isZero();
    }

    @Test
    @DisplayName("evictAll 批量 L2 删除失败时不广播并向上传播异常，keys 为空时正常广播")
    void evictAllPropagatesBatchDeleteFailureAndSkipsBroadcast() {
        RedisUtil redis = mock(RedisUtil.class);
        ReactiveRedisMessageListenerContainer listener = mock(ReactiveRedisMessageListenerContainer.class);
        when(listener.receive(ArgumentMatchers.any(ChannelTopic[].class))).thenReturn(Flux.empty());
        when(redis.getKeys("k*")).thenReturn(Flux.just("k1", "k2"));
        when(redis.delete(ArgumentMatchers.<Iterable<String>>any()))
            .thenReturn(Mono.error(new IllegalStateException("batch delete failed")));
        CacheUtil util = new CacheUtil(redis, new ObjectMapper(), listener, mock(SimpleLogger.class));

        StepVerifier.create(util.evictAll("k*", OPTIONS))
            .expectErrorMatches(error -> "batch delete failed".equals(error.getMessage()))
            .verify();
        verify(redis, never()).publish(anyString(), anyString());

        when(redis.getKeys("empty*")).thenReturn(Flux.empty());
        when(redis.publish(eq("channel"), anyString())).thenReturn(Mono.just(1L));
        StepVerifier.create(util.evictAll("empty*", OPTIONS)).verifyComplete();
        verify(redis).publish(eq("channel"), anyString());
    }

    @Test
    @DisplayName("慢 loader 跨越 evict 后仍返回旧结果给当前调用方，但不回填 L1 或 L2")
    void slowLoaderAcrossEvictDoesNotWriteBackL1OrL2() throws Exception {
        RedisUtil redis = mock(RedisUtil.class);
        ReactiveRedisMessageListenerContainer listener = mock(ReactiveRedisMessageListenerContainer.class);
        when(listener.receive(ArgumentMatchers.any(ChannelTopic[].class))).thenReturn(Flux.empty());
        when(redis.get("k")).thenReturn(Mono.empty());
        when(redis.set(eq("k"), anyString(), anyLong())).thenReturn(Mono.just(true));
        when(redis.delete("k")).thenReturn(Mono.just(true));
        when(redis.publish(eq("channel"), anyString())).thenReturn(Mono.just(1L));
        CacheUtil util = new CacheUtil(redis, new ObjectMapper(), listener, mock(SimpleLogger.class));

        CountDownLatch loaderStarted = new CountDownLatch(1);
        Sinks.One<String> slowSource = Sinks.one();
        CountDownLatch firstDone = new CountDownLatch(1);
        AtomicReference<String> firstResult = new AtomicReference<>();
        AtomicReference<Throwable> firstError = new AtomicReference<>();

        Disposable firstSubscription = util.get(OPTIONS, "local", "k", String.class, () -> Mono.<String>defer(() -> {
            loaderStarted.countDown();
            return slowSource.asMono();
        }))
            .subscribe(value -> {
                firstResult.set(value);
                firstDone.countDown();
            }, error -> {
                firstError.set(error);
                firstDone.countDown();
            });

        try {
            assertTrue(loaderStarted.await(2, TimeUnit.SECONDS));
            StepVerifier.create(util.evict("k", OPTIONS)).verifyComplete();
            slowSource.tryEmitValue("stale-value");
            assertTrue(firstDone.await(2, TimeUnit.SECONDS));

            assertThat(firstError.get()).isNull();
            assertThat(firstResult.get()).isEqualTo("stale-value");
            verify(redis, never()).set(eq("k"), anyString(), anyLong());

            StepVerifier.create(util.get(OPTIONS, "local", "k", String.class, () -> Mono.just("fresh-value")))
                .expectNext("fresh-value").verifyComplete();
            verify(redis, times(1)).set(eq("k"), eq("\"fresh-value\""), eq(10L));
        } finally {
            firstSubscription.dispose();
            util.dispose();
        }
    }

    @Test
    @DisplayName("TypeReference 慢 loader 跨越广播失效后只返回结果不回填缓存")
    void typeReferenceLoaderAcrossChannelBroadcastDoesNotWriteBack() throws Exception {
        RedisUtil redis = mock(RedisUtil.class);
        ReactiveRedisMessageListenerContainer listener = mock(ReactiveRedisMessageListenerContainer.class);
        Sinks.Many<ReactiveSubscription.Message<String, String>> messages = Sinks.many().replay().all();
        when(listener.receive(ArgumentMatchers.any(ChannelTopic[].class))).thenReturn(messages.asFlux());
        when(redis.get("list-key")).thenReturn(Mono.empty());
        when(redis.set(eq("list-key"), anyString(), anyLong())).thenReturn(Mono.just(true));
        CacheUtil util = new CacheUtil(redis, new ObjectMapper(), listener, mock(SimpleLogger.class));
        TypeReference<List<String>> typeRef = new TypeReference<>() {
        };

        CacheUtil.CacheOptions<List<String>> listOptions = CacheUtil.CacheOptions.fixed("list-cache", "channel", 10, 60,
            10);
        StepVerifier.create(util.get(listOptions, "local", "list-key", typeRef, () -> Mono.just(List.of("initial"))))
            .expectNext(List.of("initial")).verifyComplete();

        Map<String, AtomicLong> generations = readGenerations(util);
        long beforeGeneration = generations.getOrDefault("list-cache", new AtomicLong()).get();
        ReactiveSubscription.Message<String, String> message = mock(ReactiveSubscription.Message.class);
        messages.tryEmitNext(message);
        await().atMost(Duration.ofSeconds(2))
            .until(
                () -> generations.get("list-cache") != null && generations.get("list-cache").get() > beforeGeneration);

        StepVerifier.create(util.get(listOptions, "local", "list-key", typeRef, () -> Mono.just(List.of("reloaded"))))
            .expectNext(List.of("reloaded")).verifyComplete();
        verify(redis, times(2)).set(eq("list-key"), anyString(), eq(10L));
        util.dispose();
    }

    @SuppressWarnings("unchecked")
    private Map<String, AtomicLong> readGenerations(CacheUtil util) throws Exception {
        Field field = CacheUtil.class.getDeclaredField("generations");
        field.setAccessible(true);
        return (Map<String, AtomicLong>) field.get(util);
    }
}
