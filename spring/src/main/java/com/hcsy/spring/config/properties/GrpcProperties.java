package com.hcsy.spring.config.properties;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * gRPC 服务端与客户端配置属性，对应 yaml 的 grpc.server 与 grpc.client 子段
 *
 * @param server gRPC 服务端配置
 * @param client gRPC 客户端配置
 */
@ConfigurationProperties("grpc")
public record GrpcProperties(
    @DefaultValue GrpcServer server,
    @DefaultValue GrpcClient client) {

    public GrpcProperties {
        if (server == null) {
            server = new GrpcServer(true, 18081, true, 33554432);
        }
        if (client == null) {
            client = new GrpcClient(true, true, 30000L, true, 33554432);
        }
    }

    /**
     * gRPC 服务端配置
     *
     * @param enabled 是否启动 gRPC 服务端
     * @param port gRPC 监听端口
     * @param accessLog 是否打印 gRPC 服务端成功访问日志
     * @param maxInboundMessageSize 服务端入站消息最大字节数
     */
    public record GrpcServer(
        @DefaultValue("true") boolean enabled,
        @DefaultValue("18081") int port,
        @DefaultValue("true") boolean accessLog,
        @DefaultValue("33554432") int maxInboundMessageSize) {
    }

    /**
     * gRPC 客户端配置
     *
     * @param enabled 是否优先使用 gRPC 调用下游内部接口
     * @param fallbackHttp 失败时是否回退 HTTP
     * @param timeout 单次 gRPC 调用超时时间（毫秒）
     * @param accessLog 是否打印 gRPC 客户端成功访问日志
     * @param maxInboundMessageSize 客户端入站消息最大字节数
     */
    public record GrpcClient(
        @DefaultValue("true") boolean enabled,
        @DefaultValue("true") boolean fallbackHttp,
        @DefaultValue("30000") long timeout,
        @DefaultValue("true") boolean accessLog,
        @DefaultValue("33554432") int maxInboundMessageSize) {
    }
}
