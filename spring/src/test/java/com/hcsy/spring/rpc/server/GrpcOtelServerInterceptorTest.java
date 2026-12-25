package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.net.InetSocketAddress;
import java.net.SocketAddress;
import java.util.concurrent.atomic.AtomicReference;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.rpc.GrpcDescriptorRegistry;

import com.google.protobuf.DynamicMessage;
import io.grpc.Attributes;
import io.grpc.Grpc;
import io.grpc.Metadata;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.Status;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.common.AttributeKey;
import io.opentelemetry.api.trace.StatusCode;
import io.opentelemetry.api.trace.propagation.W3CTraceContextPropagator;
import io.opentelemetry.context.propagation.ContextPropagators;
import io.opentelemetry.sdk.OpenTelemetrySdk;
import io.opentelemetry.sdk.testing.exporter.InMemorySpanExporter;
import io.opentelemetry.sdk.trace.SdkTracerProvider;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.export.SimpleSpanProcessor;

class GrpcOtelServerInterceptorTest {

    private static final String RPC = "/spring.user.UserInternalService/GetUserById";
    private static final String TRACE_ID = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private static final String SPAN_ID = "bbbbbbbbbbbbbbbb";

    private InMemorySpanExporter exporter;
    private SdkTracerProvider tracerProvider;
    private GrpcOtelServerInterceptor interceptor;
    private final GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();

    @BeforeEach
    void setUp() {
        GlobalOpenTelemetry.resetForTest();
        exporter = InMemorySpanExporter.create();
        tracerProvider = SdkTracerProvider.builder()
            .addSpanProcessor(SimpleSpanProcessor.create(exporter)).build();
        GlobalOpenTelemetry.set(OpenTelemetrySdk.builder()
            .setTracerProvider(tracerProvider)
            .setPropagators(ContextPropagators.create(W3CTraceContextPropagator.getInstance()))
            .build());
        interceptor = new GrpcOtelServerInterceptor();
    }

    @AfterEach
    void tearDown() {
        tracerProvider.close();
        GlobalOpenTelemetry.resetForTest();
    }

    @Test
    @SuppressWarnings("unchecked")
    void closesSpanOnceOnEarlyErrorCloseAndIgnoresLaterCompletion() {
        ServerCall<DynamicMessage, DynamicMessage> call = mockCall(
            new InetSocketAddress("10.1.2.3", 4567));
        AtomicReference<ServerCall<DynamicMessage, DynamicMessage>> forwarded = new AtomicReference<>();
        ServerCallHandler<DynamicMessage, DynamicMessage> handler = (wrapped, headers) -> {
            forwarded.set(wrapped);
            return new ServerCall.Listener<>() {
            };
        };
        Metadata headers = new Metadata();
        headers.put(Metadata.Key.of("traceparent", Metadata.ASCII_STRING_MARSHALLER),
            "00-" + TRACE_ID + "-" + SPAN_ID + "-01");

        ServerCall.Listener<DynamicMessage> listener = interceptor.interceptCall(call, headers, handler);
        forwarded.get().close(Status.INTERNAL, new Metadata());
        forwarded.get().close(Status.OK, new Metadata());
        listener.onComplete();

        assertThat(exporter.getFinishedSpanItems()).hasSize(1);
        SpanData span = exporter.getFinishedSpanItems().get(0);
        assertThat(span.getTraceId()).isEqualTo(TRACE_ID);
        assertThat(span.getStatus().getStatusCode()).isEqualTo(StatusCode.ERROR);
        assertThat(span.getAttributes().get(AttributeKey.stringKey("net.peer.name")))
            .isEqualTo("10.1.2.3");
        assertThat(span.getAttributes().get(AttributeKey.longKey("rpc.grpc.status_code")))
            .isEqualTo(13L);
        verify(call, times(2)).close(any(Status.class), any(Metadata.class));
    }

    @Test
    void completesWithOkStatusAndCancelEndsCancelledSpanOnce() {
        ServerCall<DynamicMessage, DynamicMessage> call = mockCall(null);
        ServerCall.Listener<DynamicMessage> delegate = new ServerCall.Listener<>() {
        };
        ServerCall.Listener<DynamicMessage> listener = interceptor.interceptCall(call,
            new Metadata(), (wrapped, headers) -> delegate);
        listener.onComplete();
        listener.onComplete();
        assertThat(exporter.getFinishedSpanItems()).hasSize(1);
        assertThat(exporter.getFinishedSpanItems().get(0).getStatus().getStatusCode())
            .isEqualTo(StatusCode.OK);

        ServerCall<DynamicMessage, DynamicMessage> cancelCall = mockCall(mock(SocketAddress.class));
        ServerCall.Listener<DynamicMessage> cancelListener = interceptor.interceptCall(cancelCall,
            new Metadata(), (wrapped, headers) -> delegate);
        cancelListener.onCancel();
        assertThat(exporter.getFinishedSpanItems()).hasSize(2);
        SpanData cancelSpan = exporter.getFinishedSpanItems().get(1);
        assertThat(cancelSpan.getAttributes().get(AttributeKey.stringKey("net.peer.name"))).isNull();
        assertThat(cancelSpan.getAttributes().get(AttributeKey.longKey("rpc.grpc.status_code")))
            .isEqualTo(1L);
    }

    @Test
    void startCallExceptionEndsSpanWithInternalStatusAndRecordsException() {
        ServerCall<DynamicMessage, DynamicMessage> call = mockCall(null);
        ServerCallHandler<DynamicMessage, DynamicMessage> failing = (wrapped, headers) -> {
            throw new IllegalStateException("start fail");
        };
        assertThatThrownBy(() -> interceptor.interceptCall(call, new Metadata(), failing))
            .isInstanceOf(IllegalStateException.class);
        assertThat(exporter.getFinishedSpanItems()).hasSize(1);
        SpanData span = exporter.getFinishedSpanItems().get(0);
        assertThat(span.getStatus().getStatusCode()).isEqualTo(StatusCode.ERROR);
        assertThat(span.getAttributes().get(AttributeKey.longKey("rpc.grpc.status_code")))
            .isEqualTo(13L);
    }

    @SuppressWarnings("unchecked")
    private ServerCall<DynamicMessage, DynamicMessage> mockCall(SocketAddress remote) {
        ServerCall<DynamicMessage, DynamicMessage> call = mock(ServerCall.class);
        when(call.getMethodDescriptor()).thenReturn(registry.grpcMethod(RPC));
        when(call.getAttributes()).thenReturn(remote == null
            ? Attributes.EMPTY
            : Attributes.newBuilder().set(Grpc.TRANSPORT_ATTR_REMOTE_ADDR, remote).build());
        return call;
    }
}
