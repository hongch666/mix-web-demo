package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.net.InetSocketAddress;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

import com.google.protobuf.DynamicMessage;
import io.grpc.Attributes;
import io.grpc.Context;
import io.grpc.Context.CancellableContext;
import io.grpc.Grpc;
import io.grpc.Metadata;
import io.grpc.MethodDescriptor;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.context.Scope;
import io.opentelemetry.sdk.trace.SdkTracerProvider;

class GrpcCallContextsTest {

    private final SdkTracerProvider provider = SdkTracerProvider.builder().build();

    @AfterEach
    void tearDown() {
        provider.close();
    }

    @Test
    void defaultsAndFallbacksWorkWithoutGrpcContextAttachment() {
        assertThat(GrpcCallContexts.identity()).isNull();
        assertThat(GrpcCallContexts.peer()).isEqualTo("unknown");
        assertThat(GrpcCallContexts.span()).isEqualTo(Span.getInvalid());

        Span current = provider.get("test").spanBuilder("fallback").startSpan();
        try (Scope ignored = current.makeCurrent()) {
            assertThat(GrpcCallContexts.span()).isSameAs(current);
        } finally {
            current.end();
        }
    }

    @Test
    @SuppressWarnings("unchecked")
    void interceptWithSpanExposesPeerFromRemoteAddressAuthorityAndScopesCallbacks() {
        MethodDescriptor<DynamicMessage, DynamicMessage> method = mock(MethodDescriptor.class);
        ServerCall<DynamicMessage, DynamicMessage> remoteCall = mock(ServerCall.class);
        when(remoteCall.getAttributes()).thenReturn(Attributes.newBuilder()
            .set(Grpc.TRANSPORT_ATTR_REMOTE_ADDR, new InetSocketAddress("127.0.0.1", 12345)).build());
        when(remoteCall.getMethodDescriptor()).thenReturn(method);

        Span span = provider.get("test").spanBuilder("server").startSpan();
        AtomicReference<String> peerSeen = new AtomicReference<>();
        AtomicReference<Span> spanSeen = new AtomicReference<>();
        ServerCallHandler<DynamicMessage, DynamicMessage> handler = (call, headers) -> new ServerCall.Listener<>() {
            @Override
            public void onHalfClose() {
                peerSeen.set(GrpcCallContexts.peer());
                spanSeen.set(GrpcCallContexts.span());
            }

            @Override
            public void onCancel() {
                spanSeen.set(GrpcCallContexts.span());
            }
        };

        ServerCall.Listener<DynamicMessage> listener = GrpcCallContexts.interceptWithSpan(
            span, remoteCall, new Metadata(), handler);
        listener.onHalfClose();
        assertThat(peerSeen.get()).isEqualTo(remoteCall.getAttributes()
            .get(Grpc.TRANSPORT_ATTR_REMOTE_ADDR).toString());
        assertThat(spanSeen.get()).isSameAs(span);

        listener.onCancel();
        assertThat(spanSeen.get()).isSameAs(span);

        ServerCall<DynamicMessage, DynamicMessage> authorityCall = mock(ServerCall.class);
        when(authorityCall.getAttributes()).thenReturn(Attributes.EMPTY);
        when(authorityCall.getAuthority()).thenReturn("svc:18081");
        ServerCall.Listener<DynamicMessage> authorityListener = GrpcCallContexts.interceptWithSpan(
            span, authorityCall, new Metadata(), handler);
        authorityListener.onHalfClose();
        assertThat(peerSeen.get()).isEqualTo("svc:18081");

        when(authorityCall.getAuthority()).thenReturn(null);
        ServerCall.Listener<DynamicMessage> unknownListener = GrpcCallContexts.interceptWithSpan(
            span, authorityCall, new Metadata(), handler);
        unknownListener.onHalfClose();
        assertThat(peerSeen.get()).isEqualTo("unknown");
        span.end();
    }

    @Test
    void onCancelRunsImmediatelyWhenContextAlreadyCancelledOrOnCancellation() {
        CancellableContext cancellable = Context.current().withCancellation();
        AtomicBoolean ran = new AtomicBoolean(false);
        cancellable.run(() -> GrpcCallContexts.onCancel(() -> ran.set(true)));
        assertThat(ran.get()).isFalse();
        cancellable.cancel(new IllegalStateException("cancel"));
        assertThat(ran.get()).isTrue();
        cancellable.close();

        CancellableContext preCancelled = Context.current().withCancellation();
        preCancelled.cancel(new IllegalStateException("cancel-early"));
        AtomicBoolean ranEarly = new AtomicBoolean(false);
        Context previous = preCancelled.attach();
        try {
            GrpcCallContexts.onCancel(() -> ranEarly.set(true));
        } finally {
            preCancelled.detach(previous);
            preCancelled.close();
        }
        assertThat(ranEarly.get()).isTrue();
    }
}
