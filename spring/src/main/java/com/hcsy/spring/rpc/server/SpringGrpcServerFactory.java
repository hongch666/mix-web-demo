package com.hcsy.spring.rpc.server;

import java.net.InetSocketAddress;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.Function;

import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.config.properties.GrpcProperties;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcPaths;
import com.hcsy.spring.rpc.GrpcStatusMapper;

import com.fasterxml.jackson.databind.JsonNode;
import com.google.protobuf.DynamicMessage;
import io.grpc.MethodDescriptor;
import io.grpc.Server;
import io.grpc.ServerInterceptors;
import io.grpc.ServerServiceDefinition;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import io.grpc.stub.ServerCalls;
import io.grpc.stub.StreamObserver;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.context.Scope;
import reactor.core.Disposable;
import reactor.core.publisher.Mono;

/**
 * 汇总全部 Spring 内部 RPC 适配器并构建带 OTel 与鉴权拦截器的 gRPC 服务定义和 Netty Server
 */
@Component
public class SpringGrpcServerFactory {

    private final Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> handlers = new LinkedHashMap<>();
    private final GrpcDescriptorRegistry registry;
    private final GrpcRpcInvoker invoker;
    private final GrpcOtelServerInterceptor otelInterceptor;
    private final GrpcAuthServerInterceptor authInterceptor;
    private final GrpcProperties grpcProperties;

    /** 汇总各域适配器并使用 gRPC 配置构建服务端工厂，校验与描述符集中 spring 包全部 69 个 RPC 精确一一对应 */
    @Autowired
    public SpringGrpcServerFactory(List<GrpcEndpointProvider> providers, GrpcDescriptorRegistry registry,
        GrpcRpcInvoker invoker, GrpcOtelServerInterceptor otelInterceptor,
        GrpcAuthServerInterceptor authInterceptor, GrpcProperties grpcProperties) {
        this.registry = registry;
        this.invoker = invoker;
        this.otelInterceptor = otelInterceptor;
        this.authInterceptor = authInterceptor;
        this.grpcProperties = grpcProperties;
        for (GrpcEndpointProvider provider : providers) {
            provider.endpoints().forEach((key, value) -> {
                if (handlers.putIfAbsent(key, value) != null) {
                    throw new IllegalStateException(Messages.GRPC_RPC_REGISTRATION_DUPLICATE_PREFIX + key);
                }
            });
        }
        validateCoverage();
    }

    /** 使用默认监听地址与消息上限汇总适配器，兼容旧测试构造方式 */
    public SpringGrpcServerFactory(List<GrpcEndpointProvider> providers, GrpcDescriptorRegistry registry,
        GrpcRpcInvoker invoker, GrpcOtelServerInterceptor otelInterceptor,
        GrpcAuthServerInterceptor authInterceptor) {
        this(providers, registry, invoker, otelInterceptor, authInterceptor,
            new GrpcProperties(new GrpcProperties.GrpcServer(true, 18081, true, 33554432),
                new GrpcProperties.GrpcClient(true, true, 3000L, true, 33554432)));
    }

    /** 返回已注册的 69 个 Spring 内部 RPC 全路径集合 */
    public Set<String> getRegisteredRpcPaths() {
        return Collections.unmodifiableSet(new TreeSet<>(handlers.keySet()));
    }

    /** 构建全部 10 个 spring 域服务定义，OTel 拦截器在最外层、鉴权拦截器其次 */
    public List<ServerServiceDefinition> buildServiceDefinitions() {
        List<ServerServiceDefinition> definitions = new ArrayList<>();
        for (String serviceFullName : registry.springServiceNames()) {
            ServerServiceDefinition.Builder builder = ServerServiceDefinition.builder(serviceFullName);
            registry.serviceMethods(serviceFullName).forEach(method -> {
                String rpcPath = GrpcPaths.path(serviceFullName, method.getName());
                MethodDescriptor<DynamicMessage, DynamicMessage> grpcMethod = registry.grpcMethod(rpcPath);
                Function<GrpcRequestContext, Mono<JsonNode>> handler = handlers.get(rpcPath);
                builder.addMethod(grpcMethod, ServerCalls.asyncUnaryCall(
                    (request, responseObserver) -> handleUnary(rpcPath, handler, request, responseObserver)));
            });
            // ServerInterceptors.intercept 从前往后循环包裹，后一个在最外层，因此传入 [auth, otel] 使 OTel 最外层
            definitions.add(ServerInterceptors.intercept(builder.build(),
                List.of(authInterceptor, otelInterceptor)));
        }
        return definitions;
    }

    /** 创建绑定到配置监听地址与指定端口的 Netty gRPC Server（尚未 start），并设置入站消息上限 */
    public Server buildServer(int port) {
        NettyServerBuilder builder = NettyServerBuilder
            .forAddress(new InetSocketAddress("0.0.0.0", port))
            .maxInboundMessageSize(grpcProperties.server().maxInboundMessageSize());
        for (ServerServiceDefinition definition : buildServiceDefinitions()) {
            builder.addService(definition);
        }
        return builder.build();
    }

    private void handleUnary(String rpcPath, Function<GrpcRequestContext, Mono<JsonNode>> handler,
        DynamicMessage request, StreamObserver<DynamicMessage> responseObserver) {
        Span span = GrpcCallContexts.span();
        GrpcIdentity identity = GrpcCallContexts.identity();
        String peer = GrpcCallContexts.peer();
        Mono<DynamicMessage> mono = invoker.invoke(rpcPath, request, handler, identity, peer, span);

        Disposable disposable = mono.subscribe(
            value -> {
                try {
                    runInScope(() -> responseObserver.onNext(value), span);
                } catch (RuntimeException ignoredError) {
                    // 客户端已断开或流已关闭时忽略迟到写入
                }
            },
            error -> {
                try {
                    runInScope(() -> responseObserver.onError(GrpcStatusMapper.fromThrowable(error)), span);
                } catch (RuntimeException ignoredError) {
                    // 客户端已断开时忽略重复关闭异常
                }
            },
            () -> {
                try {
                    runInScope(responseObserver::onCompleted, span);
                } catch (RuntimeException ignoredError) {
                    // 客户端已断开时忽略重复完成异常
                }
            });
        GrpcCallContexts.onCancel(disposable::dispose);
    }

    /** 在指定 Span 的 OTel Scope 中执行回调 */
    private void runInScope(Runnable action, Span span) {
        if (span == null) {
            action.run();
            return;
        }
        try (Scope ignored = span.makeCurrent()) {
            action.run();
        }
    }

    /** 启动期校验注册的 RPC 集合与描述符集中 spring 包全部方法完全一致 */
    private void validateCoverage() {
        Set<String> expected = new TreeSet<>();
        for (String serviceName : registry.springServiceNames()) {
            registry.serviceMethods(serviceName)
                .forEach(method -> expected.add(GrpcPaths.path(serviceName, method.getName())));
        }
        Set<String> actual = new TreeSet<>(handlers.keySet());
        if (!expected.equals(actual)) {
            Set<String> missing = new TreeSet<>(expected);
            missing.removeAll(actual);
            Set<String> extra = new TreeSet<>(actual);
            extra.removeAll(expected);
            throw new IllegalStateException(Messages.GRPC_RPC_CONTRACT_MISMATCH_PREFIX + missing
                + Messages.GRPC_RPC_CONTRACT_MISMATCH_EXTRA + extra);
        }
    }
}
