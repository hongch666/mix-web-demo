package com.hcsy.spring.rpc.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.util.concurrent.atomic.AtomicReference;
import java.util.regex.Pattern;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.google.protobuf.Descriptors;
import com.google.protobuf.DynamicMessage;
import io.grpc.CallOptions;
import io.grpc.Channel;
import io.grpc.ClientCall;
import io.grpc.ClientInterceptors;
import io.grpc.ManagedChannel;
import io.grpc.Metadata;
import io.grpc.MethodDescriptor;
import io.grpc.Server;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.ServerInterceptor;
import io.grpc.ServerInterceptors;
import io.grpc.ServerServiceDefinition;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.grpc.inprocess.InProcessChannelBuilder;
import io.grpc.inprocess.InProcessServerBuilder;
import io.grpc.stub.ClientCalls;
import io.grpc.stub.ServerCalls;
import io.grpc.stub.StreamObserver;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.common.AttributeKey;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.api.trace.StatusCode;
import io.opentelemetry.api.trace.propagation.W3CTraceContextPropagator;
import io.opentelemetry.context.propagation.ContextPropagators;
import io.opentelemetry.sdk.OpenTelemetrySdk;
import io.opentelemetry.sdk.testing.exporter.InMemorySpanExporter;
import io.opentelemetry.sdk.trace.SdkTracerProvider;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.export.SimpleSpanProcessor;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class GrpcOtelClientInterceptorTest {

    private static final Pattern TRACE_PARENT_PATTERN = Pattern.compile("^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$");
    private static final String SERVICE = "nestjs.message.MessageInternalService";
    private static final String RPC = "/nestjs.message.MessageInternalService/SendEmailCode";

    private InMemorySpanExporter exporter;
    private SdkTracerProvider tracerProvider;
    private ManagedChannel rawChannel;
    private Server server;

    @BeforeEach
    void setUp() {
        GlobalOpenTelemetry.resetForTest();
        exporter = InMemorySpanExporter.create();
        tracerProvider = SdkTracerProvider.builder()
            .addSpanProcessor(SimpleSpanProcessor.create(exporter))
            .build();
        OpenTelemetrySdk sdk = OpenTelemetrySdk.builder()
            .setTracerProvider(tracerProvider)
            .setPropagators(ContextPropagators.create(W3CTraceContextPropagator.getInstance()))
            .build();
        GlobalOpenTelemetry.set(sdk);
    }

    @AfterEach
    void tearDown() {
        if (rawChannel != null) {
            rawChannel.shutdownNow();
        }
        if (server != null) {
            server.shutdownNow();
        }
        tracerProvider.close();
        GlobalOpenTelemetry.resetForTest();
    }

    @Test
    void injectsW3CTraceparentAndEndsClientSpanOnceForOkAndError() throws Exception {
        GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();
        AtomicReference<String> receivedTraceParent = new AtomicReference<>();
        Metadata.Key<String> traceKey = Metadata.Key.of("traceparent", Metadata.ASCII_STRING_MARSHALLER);

        ServerServiceDefinition definition = ServerServiceDefinition.builder(SERVICE)
            .addMethod(registry.grpcMethod(RPC), ServerCalls.asyncUnaryCall((req, observer) -> {
                String email = GrpcMessageConverter.toJsonNode(req).path("body").path("email").asText();
                if ("fail".equals(email)) {
                    observer.onError(Status.INTERNAL.withDescription("[500] fail").asRuntimeException());
                    return;
                }
                Descriptors.Descriptor outType = registry.methodDescriptor(RPC).getOutputType();
                observer.onNext(DynamicMessage.getDefaultInstance(outType));
                observer.onCompleted();
            }))
            .build();
        ServerInterceptor captureInterceptor = new ServerInterceptor() {
            @Override
            public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
                ServerCall<ReqT, RespT> call, Metadata headers, ServerCallHandler<ReqT, RespT> next) {
                receivedTraceParent.set(headers.get(traceKey));
                return next.startCall(call, headers);
            }
        };
        String name = InProcessServerBuilder.generateName();
        server = InProcessServerBuilder.forName(name)
            .addService(ServerInterceptors.intercept(definition, captureInterceptor))
            .build()
            .start();
        rawChannel = InProcessChannelBuilder.forName(name).directExecutor().build();
        Channel channel = ClientInterceptors.intercept(rawChannel, new GrpcOtelClientInterceptor());

        StepVerifier.create(unary(registry, channel, "{\"body\":{\"email\":\"ok@a.com\"}}"))
            .expectNextCount(1)
            .verifyComplete();

        assertThat(receivedTraceParent.get()).isNotNull();
        assertThat(TRACE_PARENT_PATTERN.matcher(receivedTraceParent.get()).matches()).isTrue();
        assertThat(exporter.getFinishedSpanItems()).hasSize(1);
        SpanData okSpan = exporter.getFinishedSpanItems().get(0);
        assertThat(okSpan.getKind()).isEqualTo(SpanKind.CLIENT);
        assertThat(okSpan.getSpanContext().getTraceId())
            .isEqualTo(receivedTraceParent.get().substring(3, 35));
        assertThat(okSpan.getStatus().getStatusCode()).isEqualTo(StatusCode.OK);
        assertThat(okSpan.getAttributes().get(AttributeKey.longKey("rpc.grpc.status_code"))).isEqualTo(0L);

        StepVerifier.create(unary(registry, channel, "{\"body\":{\"email\":\"fail\"}}"))
            .expectErrorSatisfies(error -> assertThat(((StatusRuntimeException) error).getStatus().getCode())
                .isEqualTo(Status.Code.INTERNAL))
            .verify();
        assertThat(exporter.getFinishedSpanItems()).hasSize(2);
        SpanData errorSpan = exporter.getFinishedSpanItems().get(1);
        assertThat(errorSpan.getStatus().getStatusCode()).isEqualTo(StatusCode.ERROR);
        assertThat(errorSpan.getAttributes().get(AttributeKey.longKey("rpc.grpc.status_code")))
            .isEqualTo(13L);
    }

    private Mono<DynamicMessage> unary(GrpcDescriptorRegistry registry, Channel channel, String requestJson) {
        DynamicMessage request;
        try {
            request = GrpcMessageConverter.toDynamicMessage(registry.methodDescriptor(RPC).getInputType(),
                new ObjectMapper().readTree(requestJson));
        } catch (Exception error) {
            throw new IllegalArgumentException(error);
        }
        return Mono.create(sink -> {
            AtomicReference<DynamicMessage> valueRef = new AtomicReference<>();
            ClientCalls.asyncUnaryCall(channel.newCall(registry.grpcMethod(RPC), CallOptions.DEFAULT),
                request, new StreamObserver<>() {
                    @Override
                    public void onNext(DynamicMessage value) {
                        valueRef.set(value);
                    }

                    @Override
                    public void onError(Throwable error) {
                        sink.error(error);
                    }

                    @Override
                    public void onCompleted() {
                        sink.success(valueRef.get());
                    }
                });
        });
    }

    @Test
    @SuppressWarnings("unchecked")
    void handlesNullAuthorityCancelAndSynchronousStartFailure() {
        GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();
        MethodDescriptor<DynamicMessage, DynamicMessage> method = registry.grpcMethod(RPC);
        Channel next = mock(Channel.class);
        when(next.authority()).thenReturn(null);
        ClientCall<DynamicMessage, DynamicMessage> delegate = mock(ClientCall.class);
        when(next.newCall(method, CallOptions.DEFAULT)).thenReturn(delegate);

        GrpcOtelClientInterceptor interceptor = new GrpcOtelClientInterceptor();
        ClientCall<DynamicMessage, DynamicMessage> call = interceptor.interceptCall(method,
            CallOptions.DEFAULT, next);

        // 未 start 直接 cancel 不创建 Span 也不抛异常，仅透传取消
        ClientCall.Listener<DynamicMessage> listener = mock(ClientCall.Listener.class);
        call.start(listener, new Metadata());
        call.cancel("client cancelled", null);
        assertThat(exporter.getFinishedSpanItems()).hasSize(1);
        assertThat(exporter.getFinishedSpanItems().get(0).getStatus().getStatusCode())
            .isEqualTo(StatusCode.ERROR);

        ClientCall<DynamicMessage, DynamicMessage> freshDelegate = mock(ClientCall.class);
        when(next.newCall(method, CallOptions.DEFAULT)).thenReturn(freshDelegate);
        doThrow(new IllegalStateException("sync start failure")).when(freshDelegate).start(any(), any());
        ClientCall<DynamicMessage, DynamicMessage> failingCall = interceptor.interceptCall(method,
            CallOptions.DEFAULT, next);
        assertThatThrownBy(() -> failingCall.start(mock(ClientCall.Listener.class), new Metadata()))
            .isInstanceOf(IllegalStateException.class);
        assertThat(exporter.getFinishedSpanItems()).hasSize(2);

        ClientCall<DynamicMessage, DynamicMessage> idleCall = interceptor.interceptCall(method,
            CallOptions.DEFAULT, next);
        idleCall.cancel("before start", null);
        assertThat(exporter.getFinishedSpanItems()).hasSize(2);
    }
}
