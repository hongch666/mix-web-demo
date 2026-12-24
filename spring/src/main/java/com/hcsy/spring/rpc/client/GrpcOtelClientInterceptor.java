package com.hcsy.spring.rpc.client;

import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;

import org.springframework.stereotype.Component;

import com.hcsy.spring.rpc.GrpcPaths;

import io.grpc.CallOptions;
import io.grpc.Channel;
import io.grpc.ClientCall;
import io.grpc.ClientInterceptor;
import io.grpc.ForwardingClientCall;
import io.grpc.ForwardingClientCallListener.SimpleForwardingClientCallListener;
import io.grpc.Metadata;
import io.grpc.MethodDescriptor;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanBuilder;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.api.trace.StatusCode;
import io.opentelemetry.api.trace.Tracer;
import io.opentelemetry.context.Context;
import io.opentelemetry.context.Scope;
import io.opentelemetry.context.propagation.TextMapSetter;

/**
 * 客户端 OTel 拦截器：为每次 gRPC 调用开启 CLIENT Span，注入 W3C traceparent 并在响应结束时收尾 Span
 */
@Component
public class GrpcOtelClientInterceptor implements ClientInterceptor {

    private static final String TRACER_NAME = "spring-grpc";
    private static final TextMapSetter<Metadata> METADATA_SETTER = (carrier, key, value) -> {
        if (carrier != null && key != null && value != null) {
            Metadata.Key<String> metadataKey = Metadata.Key.of(key.toLowerCase(Locale.ROOT),
                Metadata.ASCII_STRING_MARSHALLER);
            carrier.discardAll(metadataKey);
            carrier.put(metadataKey, value);
        }
    };

    /** 拦截出站调用并创建携带 rpc 属性与 W3C 传播字段的 Span */
    @Override
    public <ReqT, RespT> ClientCall<ReqT, RespT> interceptCall(
        MethodDescriptor<ReqT, RespT> method, CallOptions callOptions, Channel next) {
        String rpcPath = GrpcPaths.normalize(method.getFullMethodName());
        String authority = next.authority();
        ClientCall<ReqT, RespT> delegateCall = next.newCall(method, callOptions);

        return new ForwardingClientCall<>() {
            private Span span;
            private final AtomicBoolean ended = new AtomicBoolean(false);
            private Consumer<Status> endSpan = status -> {
                if (span != null && ended.compareAndSet(false, true)) {
                    span.setAttribute("rpc.grpc.status_code", status.getCode().value());
                    if (status.isOk()) {
                        span.setStatus(StatusCode.OK);
                    } else {
                        span.setStatus(StatusCode.ERROR, status.getDescription() == null
                            ? status.getCode().name()
                            : status.getDescription());
                        span.recordException(new StatusRuntimeException(status));
                    }
                    span.end();
                }
            };

            @Override
            protected ClientCall<ReqT, RespT> delegate() {
                return delegateCall;
            }

            @Override
            public void start(Listener<RespT> responseListener, Metadata headers) {
                Tracer tracer = GlobalOpenTelemetry.get().getTracer(TRACER_NAME);
                Context parentContext = Context.current();
                SpanBuilder builder = tracer.spanBuilder(GrpcPaths.wireName(rpcPath))
                    .setSpanKind(SpanKind.CLIENT)
                    .setParent(parentContext)
                    .setAttribute("rpc.system", "grpc")
                    .setAttribute("rpc.service", GrpcPaths.serviceFullName(rpcPath))
                    .setAttribute("rpc.method", GrpcPaths.methodName(rpcPath));
                if (authority != null) {
                    builder.setAttribute("server.address", authority);
                }
                span = builder.startSpan();
                Context spanContext = parentContext.with(span);
                GlobalOpenTelemetry.getPropagators().getTextMapPropagator()
                    .inject(spanContext, headers, METADATA_SETTER);

                Listener<RespT> wrappedListener = new SimpleForwardingClientCallListener<>(responseListener) {
                    @Override
                    public void onClose(Status status, Metadata trailers) {
                        endSpan.accept(status);
                        super.onClose(status, trailers);
                    }
                };
                try (Scope ignored = spanContext.makeCurrent()) {
                    delegate().start(wrappedListener, headers);
                } catch (RuntimeException error) {
                    span.recordException(error);
                    endSpan.accept(Status.INTERNAL.withDescription(error.getMessage()));
                    throw error;
                }
            }

            @Override
            public void cancel(String message, Throwable cause) {
                endSpan.accept(Status.CANCELLED.withDescription(message));
                super.cancel(message, cause);
            }
        };
    }
}
