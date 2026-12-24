package com.hcsy.spring.rpc.server;

import io.grpc.Context;
import io.grpc.Contexts;
import io.grpc.ForwardingServerCallListener.SimpleForwardingServerCallListener;
import io.grpc.Grpc;
import io.grpc.Metadata;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.context.Scope;

/**
 * 基于 io.grpc.Context 传播单次 gRPC 调用的 Span 与鉴权身份，并提供取消监听与 OTel Scope 包装
 */
public final class GrpcCallContexts {

    private static final Context.Key<Span> SPAN_KEY = Context.key("grpc-otel-span");
    private static final Context.Key<GrpcIdentity> IDENTITY_KEY = Context.key("grpc-identity");
    private static final Context.Key<String> PEER_KEY = Context.key("grpc-peer");

    /** 禁止实例化工具类 */
    private GrpcCallContexts() {
    }

    /**
     * 将服务端 Span 与对端地址挂入 gRPC Context，并在后续 listener 回调中打开 OTel Scope
     */
    public static <ReqT, RespT> ServerCall.Listener<ReqT> interceptWithSpan(Span span,
        ServerCall<ReqT, RespT> call, Metadata headers, ServerCallHandler<ReqT, RespT> next) {
        Object remote = call.getAttributes().get(Grpc.TRANSPORT_ATTR_REMOTE_ADDR);
        String peer = remote != null
            ? remote.toString()
            : (call.getAuthority() != null ? call.getAuthority() : "unknown");
        Context base = Context.current().withValue(SPAN_KEY, span).withValue(PEER_KEY, peer);
        ServerCall.Listener<ReqT> listener = Contexts.interceptCall(base, call, headers, next);
        return new SimpleForwardingServerCallListener<>(listener) {
            @Override
            public void onHalfClose() {
                try (Scope ignored = span.makeCurrent()) {
                    super.onHalfClose();
                }
            }

            @Override
            public void onCancel() {
                try (Scope ignored = span.makeCurrent()) {
                    super.onCancel();
                }
            }
        };
    }

    /**
     * 将鉴权后的身份信息挂入 gRPC Context 供业务 UnaryMethod 读取
     */
    public static <ReqT, RespT> ServerCall.Listener<ReqT> interceptWithIdentity(GrpcIdentity identity,
        ServerCall<ReqT, RespT> call, Metadata headers, ServerCallHandler<ReqT, RespT> next) {
        return Contexts.interceptCall(Context.current().withValue(IDENTITY_KEY, identity), call, headers, next);
    }

    /**
     * 读取当前 gRPC 调用携带的服务端 Span
     */
    public static Span span() {
        Span span = SPAN_KEY.get();
        return span != null ? span : Span.current();
    }

    /**
     * 读取当前 gRPC 调用携带的鉴权身份
     */
    public static GrpcIdentity identity() {
        return IDENTITY_KEY.get();
    }

    /**
     * 读取当前 gRPC 调用的对端地址摘要
     */
    public static String peer() {
        String peer = PEER_KEY.get();
        return peer == null ? "unknown" : peer;
    }

    /**
     * 在当前 gRPC Context 取消时执行回调，用于将客户端断连传播为 Mono 取消
     */
    public static void onCancel(Runnable action) {
        Context current = Context.current();
        if (current.isCancelled()) {
            action.run();
        } else {
            current.addListener(context -> action.run(), Runnable::run);
        }
    }
}
