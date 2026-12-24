package com.hcsy.spring.rpc.client;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;

import org.springframework.stereotype.Component;

import io.grpc.Channel;
import io.grpc.ClientInterceptors;
import io.grpc.ManagedChannel;
import io.grpc.netty.shaded.io.grpc.netty.NettyChannelBuilder;
import jakarta.annotation.PreDestroy;

/**
 * 按 target（ip:grpcPort）缓存复用明文 gRPC ManagedChannel，并统一挂接客户端 OTel 拦截器
 */
@Component
public class GrpcChannelFactory {

    private final GrpcOtelClientInterceptor otelInterceptor;
    private final Map<String, ManagedChannel> channels = new ConcurrentHashMap<>();
    private final Map<String, Channel> callChannels = new ConcurrentHashMap<>();

    /** 注入客户端 OTel 拦截器 */
    public GrpcChannelFactory(GrpcOtelClientInterceptor otelInterceptor) {
        this.otelInterceptor = otelInterceptor;
    }

    /** 获取指定 target 的缓存长连接 Channel（首次访问时创建并复用） */
    public Channel getChannel(String target) {
        ManagedChannel managed = channels.computeIfAbsent(target, this::createChannel);
        return callChannels.computeIfAbsent(target,
            key -> ClientInterceptors.intercept(managed, otelInterceptor));
    }

    /** 服务停机时关闭全部缓存 Channel 并短暂等待终止 */
    @PreDestroy
    public void close() {
        for (ManagedChannel channel : channels.values()) {
            channel.shutdown();
        }
        for (ManagedChannel channel : channels.values()) {
            try {
                if (!channel.awaitTermination(5, TimeUnit.SECONDS)) {
                    channel.shutdownNow();
                }
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                channel.shutdownNow();
            }
        }
        callChannels.clear();
        channels.clear();
    }

    /** 按 ip:port 创建明文 Netty ManagedChannel（提取为 protected 便于离线单测替换） */
    protected ManagedChannel createChannel(String target) {
        int separator = target.lastIndexOf(':');
        if (separator <= 0 || separator == target.length() - 1) {
            throw new IllegalArgumentException("非法 gRPC target: " + target);
        }
        String host = target.substring(0, separator);
        if (host.startsWith("[") && host.endsWith("]")) {
            host = host.substring(1, host.length() - 1);
        }
        int port = Integer.parseInt(target.substring(separator + 1));
        return NettyChannelBuilder.forAddress(host, port).usePlaintext().build();
    }
}
