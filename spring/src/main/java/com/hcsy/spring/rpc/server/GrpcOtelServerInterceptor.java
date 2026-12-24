package com.hcsy.spring.rpc.server;

import java.net.InetSocketAddress;
import java.net.SocketAddress;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;

import org.springframework.stereotype.Component;

import com.hcsy.spring.rpc.GrpcPaths;

import io.grpc.ForwardingServerCall;
import io.grpc.ForwardingServerCallListener.SimpleForwardingServerCallListener;
import io.grpc.Grpc;
import io.grpc.Metadata;
import io.grpc.MethodDescriptor;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.ServerInterceptor;
import io.grpc.Status;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.api.trace.StatusCode;
import io.opentelemetry.api.trace.Tracer;
import io.opentelemetry.context.Context;
import io.opentelemetry.context.Scope;
import io.opentelemetry.context.propagation.TextMapGetter;

/**
 * 服务端 OTel 拦截器：从入站 metadata 恢复父链路 SpanContext，开启 SERVER Span 并保证只 end 一次
 */
@Component
public class GrpcOtelServerInterceptor implements ServerInterceptor {

    private static final String TRACER_NAME = "spring-grpc";
    private static final TextMapGetter<Metadata> METADATA_GETTER = new TextMapGetter<>() {
        @Override
        public Iterable<String> keys(Metadata carrier) {
            return carrier == null ? List.of() : carrier.keys();
        }

        @Override
        public String get(Metadata carrier, String key) {
            if (carrier == null || key == null) {
                return null;
            }
            try {
                return carrier.get(Metadata.Key.of(key.toLowerCase(Locale.ROOT),
                    Metadata.ASCII_STRING_MARSHALLER));
            } catch (RuntimeException error) {
                return null;
            }
        }
    };

    /** 包装服务端调用链并维护 Span 生命周期与 rpc.grpc.status_code 属性 */
    @Override
    public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
        ServerCall<ReqT, RespT> serverCall,
        Metadata headers,
        ServerCallHandler<ReqT, RespT> next) {
        MethodDescriptor<ReqT, RespT> method = serverCall.getMethodDescriptor();
        String rpcPath = GrpcPaths.normalize(method.getFullMethodName());
        Tracer tracer = GlobalOpenTelemetry.get().getTracer(TRACER_NAME);
        Context parentContext = GlobalOpenTelemetry.getPropagators().getTextMapPropagator()
            .extract(Context.root(), headers, METADATA_GETTER);
        Span span = tracer.spanBuilder(GrpcPaths.wireName(rpcPath))
            .setSpanKind(SpanKind.SERVER)
            .setParent(parentContext)
            .setAttribute("rpc.system", "grpc")
            .setAttribute("rpc.service", GrpcPaths.serviceFullName(rpcPath))
            .setAttribute("rpc.method", GrpcPaths.methodName(rpcPath))
            .startSpan();
        applyPeerAttributes(span, serverCall.getAttributes().get(Grpc.TRANSPORT_ATTR_REMOTE_ADDR));

        AtomicBoolean ended = new AtomicBoolean(false);
        Consumer<Status> endSpan = status -> {
            if (ended.compareAndSet(false, true)) {
                span.setAttribute("rpc.grpc.status_code", status.getCode().value());
                if (status.isOk()) {
                    span.setStatus(StatusCode.OK);
                } else {
                    String description = status.getDescription();
                    span.setStatus(StatusCode.ERROR,
                        description == null ? status.getCode().name() : description);
                }
                span.end();
            }
        };

        ServerCall<ReqT, RespT> wrappedCall = new ForwardingServerCall<>() {
            @Override
            protected ServerCall<ReqT, RespT> delegate() {
                return serverCall;
            }

            @Override
            public void close(Status status, Metadata trailers) {
                endSpan.accept(status);
                super.close(status, trailers);
            }
        };

        try {
            ServerCall.Listener<ReqT> listener = GrpcCallContexts.interceptWithSpan(span, wrappedCall, headers, next);
            return new SimpleForwardingServerCallListener<>(listener) {
                @Override
                public void onCancel() {
                    endSpan.accept(Status.CANCELLED);
                    super.onCancel();
                }

                @Override
                public void onComplete() {
                    try (Scope ignored = span.makeCurrent()) {
                        super.onComplete();
                    }
                    endSpan.accept(Status.OK);
                }
            };
        } catch (RuntimeException error) {
            endSpan.accept(Status.INTERNAL.withDescription(error.getMessage()));
            span.recordException(error);
            throw error;
        }
    }

    /** 将远端 IP 与端口写入 Span 网络属性 */
    private void applyPeerAttributes(Span span, SocketAddress remoteAddress) {
        if (remoteAddress instanceof InetSocketAddress inetAddress) {
            span.setAttribute("net.peer.name", inetAddress.getHostString());
            span.setAttribute("net.peer.port", inetAddress.getPort());
        }
    }
}
