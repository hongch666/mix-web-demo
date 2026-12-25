package com.hcsy.spring.rpc;

import io.opentelemetry.api.trace.Span;
import io.opentelemetry.context.Context;
import reactor.util.context.ContextView;

/**
 * 定义 gRPC 在 Reactor Context 中传递 OTel 父上下文与 RPC 调用标记的键名和读取工具
 */
public final class GrpcReactorContexts {

    /** Reactor Context 中 OTel Context 的键名 */
    public static final String OTEL_CONTEXT_KEY = "grpcOtelContext";
    /** Reactor Context 中标记当前由 gRPC 调用触发的键名 */
    public static final String GRPC_CALL_KEY = "grpcRpcCall";

    /** 禁止实例化工具类 */
    private GrpcReactorContexts() {
    }

    /** 返回携带指定服务端 Span 的 OTel Context，供写入 Reactor Context */
    public static Context contextWithSpan(Span span) {
        return span == null ? Context.root() : Context.root().with(span);
    }

    /** 从 Reactor Context 读取上游 OTel Context，缺失时回退当前线程 OTel Context */
    public static Context otelContext(ContextView reactorContext) {
        if (reactorContext == null) {
            return Context.current();
        }
        return reactorContext.getOrDefault(OTEL_CONTEXT_KEY, Context.current());
    }

    /** 判断 Reactor Context 是否标记了 gRPC RPC 调用 */
    public static boolean isGrpcCall(ContextView reactorContext) {
        return reactorContext != null
            && Boolean.TRUE.equals(reactorContext.getOrDefault(GRPC_CALL_KEY, Boolean.FALSE));
    }
}
