package com.hcsy.spring.config.properties;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/**
 * gRPC 服务端与客户端配置属性
 *
 * @param enabled 是否启动 gRPC 服务端
 * @param port gRPC 服务端监听端口
 * @param accessLog 是否打印 gRPC 服务端成功访问日志
 * @param client gRPC 客户端配置
 */
@ConfigurationProperties("grpc")
public record GrpcProperties(
    @DefaultValue("true") boolean enabled,
    @DefaultValue("18081") int port,
    @DefaultValue("true") boolean accessLog,
    @DefaultValue GrpcClient client) {

    /**
     * gRPC 客户端开关、超时与回退配置
     *
     * @param enabled 是否优先使用 gRPC 调用下游内部接口
     * @param fallbackHttp 只读幂等接口瞬时失败时是否回退 HTTP
     * @param timeout 单次 gRPC 调用超时时间（毫秒）
     * @param accessLog 是否打印 gRPC 客户端成功访问日志
     */
    public record GrpcClient(
        @DefaultValue("true") boolean enabled,
        @DefaultValue("true") boolean fallbackHttp,
        @DefaultValue("3000") long timeout,
        @DefaultValue("true") boolean accessLog) {
    }
}
