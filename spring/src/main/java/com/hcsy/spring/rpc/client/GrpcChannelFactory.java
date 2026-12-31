package com.hcsy.spring.rpc.client;

import java.time.Duration;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.function.LongSupplier;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.config.properties.GrpcProperties;

import io.grpc.Channel;
import io.grpc.ClientInterceptors;
import io.grpc.ManagedChannel;
import io.grpc.netty.shaded.io.grpc.netty.NettyChannelBuilder;
import jakarta.annotation.PreDestroy;

/**
 * 按 target（ip:grpcPort）缓存复用明文 gRPC ManagedChannel，惰性淘汰空闲连接并统一挂接 OTel 拦截器
 */
@Component
public class GrpcChannelFactory {

    private static final long DEFAULT_IDLE_TIMEOUT_MILLIS = Duration.ofMinutes(10).toMillis();

    private final GrpcOtelClientInterceptor otelInterceptor;
    private final int maxInboundMessageSize;
    private final long idleTimeoutMillis;
    private final LongSupplier clockMillis;
    private final Map<String, CachedChannel> channels = new ConcurrentHashMap<>();

    /** 注入客户端 OTel 拦截器与 gRPC 客户端配置 */
    @Autowired
    public GrpcChannelFactory(GrpcOtelClientInterceptor otelInterceptor, GrpcProperties grpcProperties) {
        this(otelInterceptor,
            grpcProperties.client() != null ? grpcProperties.client().maxInboundMessageSize() : 33554432,
            Duration.ofMillis(DEFAULT_IDLE_TIMEOUT_MILLIS), System::currentTimeMillis);
    }

    /** 使用默认 32 MiB 入站上限与 10 分钟空闲超时构造 Channel 工厂 */
    public GrpcChannelFactory(GrpcOtelClientInterceptor otelInterceptor) {
        this(otelInterceptor, 33554432, Duration.ofMillis(DEFAULT_IDLE_TIMEOUT_MILLIS),
            System::currentTimeMillis);
    }

    /** 使用自定义入站上限、空闲超时与时钟构造 Channel 工厂，便于离线测试淘汰逻辑 */
    public GrpcChannelFactory(GrpcOtelClientInterceptor otelInterceptor, long maxInboundMessageSize,
        Duration idleTimeout, LongSupplier clockMillis) {
        this.otelInterceptor = otelInterceptor;
        this.maxInboundMessageSize = (int) Math.min(Integer.MAX_VALUE, Math.max(1L, maxInboundMessageSize));
        this.idleTimeoutMillis = Math.max(1L, idleTimeout.toMillis());
        this.clockMillis = clockMillis != null ? clockMillis : System::currentTimeMillis;
    }

    /** 获取指定 target 的缓存长连接 Channel，惰性清理过期空闲 Channel 后复用或创建 */
    public Channel getChannel(String target) {
        long now = clockMillis.getAsLong();
        evictExpired(now);
        CachedChannel entry = channels.compute(target, (key, existing) -> {
            if (existing == null) {
                ManagedChannel managed = createChannel(target);
                Channel intercepted = ClientInterceptors.intercept(managed, otelInterceptor);
                return new CachedChannel(managed, intercepted, now);
            }
            existing.lastUsedAt = now;
            return existing;
        });
        return entry.intercepted;
    }

    /** 服务停机时关闭全部缓存 Channel 并短暂等待终止 */
    @PreDestroy
    public void close() {
        for (CachedChannel entry : channels.values()) {
            entry.managed.shutdown();
        }
        for (CachedChannel entry : channels.values()) {
            try {
                if (!entry.managed.awaitTermination(5, TimeUnit.SECONDS)) {
                    entry.managed.shutdownNow();
                }
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                entry.managed.shutdownNow();
            }
        }
        channels.clear();
    }

    /** 按 ip:port 创建明文 Netty ManagedChannel（提取为 protected 便于离线单测替换） */
    protected ManagedChannel createChannel(String target) {
        int separator = target.lastIndexOf(':');
        if (separator <= 0 || separator == target.length() - 1) {
            throw new IllegalArgumentException(Messages.GRPC_TARGET_INVALID_PREFIX + target);
        }
        String host = target.substring(0, separator);
        if (host.startsWith("[") && host.endsWith("]")) {
            host = host.substring(1, host.length() - 1);
        }
        int port = Integer.parseInt(target.substring(separator + 1));
        return NettyChannelBuilder.forAddress(host, port)
            .maxInboundMessageSize(maxInboundMessageSize)
            .usePlaintext()
            .build();
    }

    /** 惰性淘汰所有超过空闲时长未被使用的缓存 Channel */
    private void evictExpired(long now) {
        for (Map.Entry<String, CachedChannel> entry : channels.entrySet()) {
            if (now - entry.getValue().lastUsedAt >= idleTimeoutMillis
                && channels.remove(entry.getKey(), entry.getValue())) {
                entry.getValue().managed.shutdown();
            }
        }
    }

    /** 缓存的底层 ManagedChannel、带拦截器 Channel 与最近使用时间 */
    private static final class CachedChannel {
        private final ManagedChannel managed;
        private final Channel intercepted;
        private volatile long lastUsedAt;

        private CachedChannel(ManagedChannel managed, Channel intercepted, long lastUsedAt) {
            this.managed = managed;
            this.intercepted = intercepted;
            this.lastUsedAt = lastUsedAt;
        }
    }
}
