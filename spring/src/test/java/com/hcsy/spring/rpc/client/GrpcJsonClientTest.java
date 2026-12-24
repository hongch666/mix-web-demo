package com.hcsy.spring.rpc.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.atLeastOnce;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Supplier;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.cloud.client.ServiceInstance;
import org.springframework.cloud.client.discovery.DiscoveryClient;

import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.config.properties.GrpcProperties;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.google.protobuf.Descriptors;
import com.google.protobuf.DynamicMessage;
import io.grpc.Channel;
import io.grpc.ClientInterceptors;
import io.grpc.ManagedChannel;
import io.grpc.Metadata;
import io.grpc.Server;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.ServerInterceptor;
import io.grpc.ServerServiceDefinition;
import io.grpc.Status;
import io.grpc.inprocess.InProcessChannelBuilder;
import io.grpc.inprocess.InProcessServerBuilder;
import io.grpc.stub.ServerCalls;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.api.trace.propagation.W3CTraceContextPropagator;
import io.opentelemetry.context.propagation.ContextPropagators;
import io.opentelemetry.sdk.OpenTelemetrySdk;
import io.opentelemetry.sdk.testing.exporter.InMemorySpanExporter;
import io.opentelemetry.sdk.trace.SdkTracerProvider;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.export.SimpleSpanProcessor;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class GrpcJsonClientTest {

    private static final String READ_RPC = "/fastapi.ai.AiInternalService/GetConfiguredUserIds";
    private static final String WRITE_RPC = "/nestjs.message.MessageInternalService/SendSmsCode";

    private final GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();
    private final DiscoveryClient discoveryClient = mock(DiscoveryClient.class);
    private final InternalTokenUtil tokenUtil = mock(InternalTokenUtil.class);
    private final GrpcChannelFactory channelFactory = mock(GrpcChannelFactory.class);
    private final SimpleLogger logger = mock(SimpleLogger.class);

    private InMemorySpanExporter exporter;
    private SdkTracerProvider tracerProvider;
    private Server server;
    private ManagedChannel rawChannel;

    private final AtomicReference<Status> forcedStatus = new AtomicReference<>();
    private final AtomicReference<String> responseJson = new AtomicReference<>("[1,2,3]");
    private final AtomicReference<DynamicMessage> lastRequest = new AtomicReference<>();
    private final ObjectMapper mapper = new ObjectMapper();
    private final List<Metadata> receivedHeaders = new CopyOnWriteArrayList<>();
    private final Map<String, Integer> callCounts = new ConcurrentHashMap<>();

    @BeforeEach
    void setUp() throws Exception {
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

        when(tokenUtil.generateInternalToken(anyLong(), eq("spring")))
            .thenAnswer(inv -> "test-internal-jwt-" + inv.getArgument(0));

        String serverName = InProcessServerBuilder.generateName();
        InProcessServerBuilder builder = InProcessServerBuilder.forName(serverName).directExecutor();
        builder.addService(buildFakeService("fastapi.ai.AiInternalService", "GetConfiguredUserIds"));
        builder.addService(buildFakeService("nestjs.message.MessageInternalService", "SendSmsCode"));
        builder.intercept(new ServerInterceptor() {
            @Override
            public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
                ServerCall<ReqT, RespT> call, Metadata headers, ServerCallHandler<ReqT, RespT> next) {
                receivedHeaders.add(headers);
                return next.startCall(call, headers);
            }
        });
        server = builder.build().start();
        rawChannel = InProcessChannelBuilder.forName(serverName).directExecutor().build();
        Channel wrappedChannel = ClientInterceptors.intercept(rawChannel, new GrpcOtelClientInterceptor());
        when(channelFactory.getChannel(anyString())).thenReturn(wrappedChannel);

        List<ServiceInstance> fastapiInstances = List.of(instance("10.0.0.9", "18084"));
        List<ServiceInstance> nestjsInstances = List.of(instance("10.0.0.10", "18083"));
        lenient().when(discoveryClient.getInstances("fastapi")).thenReturn(fastapiInstances);
        lenient().when(discoveryClient.getInstances("nestjs")).thenReturn(nestjsInstances);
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
    void resolveTargetsFiltersInvalidPortsDeduplicatesAndSupportsIpv6() {
        List<ServiceInstance> instances = List.of(
            instanceWithMetadata("10.0.0.1", Map.of()),
            instanceWithMetadata("10.0.0.1", Map.of("grpc_port", "0")),
            instanceWithMetadata("10.0.0.1", Map.of("grpc_port", "70000")),
            instanceWithMetadata("10.0.0.1", Map.of("grpc_port", "abc")),
            instanceWithMetadata("10.0.0.2", Map.of("grpc_port", "19081")),
            instanceWithMetadata("10.0.0.2", Map.of("grpc_port", "19081")),
            instanceWithMetadata("2001:db8::1", Map.of("grpc_port", "19082")));
        when(discoveryClient.getInstances("spring")).thenReturn(instances);

        GrpcJsonClient client = client(true, true, true);
        assertThat(client.resolveTargets("spring"))
            .containsExactly("10.0.0.2:19081", "[2001:db8::1]:19082");
    }

    @Test
    void happyPathUsesGrpcPortTargetInjectsMetadataAndTraceparentAndLogsL5() {
        forcedStatus.set(null);
        responseJson.set("[10,20]");
        lastRequest.set(null);
        receivedHeaders.clear();

        GrpcJsonClient client = client(true, true, true);
        Mono<String> mono = client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")).contextWrite(
                ctx -> UserContext.writeContext(ctx, 42L, "alice", "sess-1", "user-access", null));

        StepVerifier.create(mono).expectNext("[10,20]").verifyComplete();

        verify(channelFactory).getChannel("10.0.0.9:18084");
        assertThat(receivedHeaders).hasSize(1);
        Metadata headers = receivedHeaders.get(0);
        String internalToken = headers.get(Metadata.Key.of("internal-token", Metadata.ASCII_STRING_MARSHALLER));
        String traceParent = headers.get(Metadata.Key.of("traceparent", Metadata.ASCII_STRING_MARSHALLER));
        assertThat(internalToken).isEqualTo("Bearer test-internal-jwt-42");
        assertThat(headers.get(Metadata.Key.of("x-user-id", Metadata.ASCII_STRING_MARSHALLER))).isEqualTo("42");
        assertThat(headers.get(Metadata.Key.of("x-username", Metadata.ASCII_STRING_MARSHALLER))).isEqualTo("alice");
        assertThat(traceParent).matches("^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$");

        List<SpanData> clientSpans = exporter.getFinishedSpanItems()
            .stream().filter(span -> span.getKind() == SpanKind.CLIENT).toList();
        assertThat(clientSpans).hasSize(1);
        assertThat(clientSpans.get(0).getSpanContext().getTraceId())
            .isEqualTo(traceParent.substring(3, 35));

        verify(logger).info(argThat(message -> message.contains("[gRPC] client path=" + READ_RPC)
            && message.contains("status=OK")));
        verify(logger, never()).warning(anyString());
    }

    @Test
    void unavailableOnReadFallsBackToHttpEvenWhenAccessLogOffAndEmitsL7L8() {
        forcedStatus.set(Status.UNAVAILABLE);
        GrpcJsonClient client = client(true, true, false);
        Supplier<Mono<String>> fallback = mock(Supplier.class);
        when(fallback.get()).thenReturn(Mono.just("http-ok"));

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, fallback))
            .expectNext("http-ok")
            .verifyComplete();

        verify(fallback).get();
        verify(logger, never()).info(anyString());
        verify(logger).warning(argThat(message -> message.contains("code=UNAVAILABLE")
            && message.contains("willFallback=true")));
        verify(logger, atLeastOnce()).warning(argThat(message -> message.contains("fallback")
            && message.contains("fallbackPath")));
        verify(channelFactory).getChannel("10.0.0.9:18084");
    }

    @Test
    void deadlineExceededOnReadFallsBackWhenFallbackEnabled() {
        forcedStatus.set(Status.DEADLINE_EXCEEDED);
        GrpcJsonClient client = client(true, true, true);

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("deadline-http")))
            .expectNext("deadline-http")
            .verifyComplete();
    }

    @Test
    void missingGrpcPortLogsL6AndEitherFallsBackOrThrows503() {
        List<ServiceInstance> emptyGrpcPortInstances = List.of(instanceWithMetadata("10.0.0.9", Map.of()));
        when(discoveryClient.getInstances("fastapi")).thenReturn(emptyGrpcPortInstances);
        GrpcJsonClient client = client(true, true, true);

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("no-grpc-http")))
            .expectNext("no-grpc-http")
            .verifyComplete();
        verify(logger).warning(argThat(message -> message.contains("discovery failed")
            && message.contains("target=none") && message.contains(READ_RPC)));

        Supplier<Mono<String>> httpSupplier = mock(Supplier.class);
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, false,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpSupplier))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(503))
            .verify();
        verify(httpSupplier, never()).get();

        GrpcJsonClient noFallbackClient = client(true, false, true);
        StepVerifier.create(noFallbackClient.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpSupplier))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(503))
            .verify();
        verify(httpSupplier, never()).get();
    }

    @Test
    void businessErrorsNeverFallbackEvenForReadOnlyCalls() {
        GrpcJsonClient client = client(true, true, true);
        Supplier<Mono<String>> httpSupplier = mock(Supplier.class);

        forcedStatus.set(Status.NOT_FOUND.withDescription("[404] 找不到用户"));
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpSupplier))
            .expectErrorSatisfies(error -> {
                assertThat(error).isInstanceOf(BusinessException.class);
                assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(404);
                assertThat(((BusinessException) error).getErrorMessage()).isEqualTo("找不到用户");
            })
            .verify();

        forcedStatus.set(Status.ALREADY_EXISTS.withDescription("[409] 已绑定"));
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpSupplier))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(409))
            .verify();

        verify(httpSupplier, never()).get();
        verify(logger, atLeastOnce()).error(argThat(message -> message.contains("willFallback=false")));
    }

    @Test
    void nonIdempotentWriteNeverRetriesNorFallsBackOnAnyFailure() {
        GrpcJsonClient client = client(true, true, true);
        Supplier<Mono<String>> httpSupplier = mock(Supplier.class);

        for (Status status : List.of(Status.UNAVAILABLE, Status.DEADLINE_EXCEEDED,
            Status.INTERNAL.withDescription("[500] smtp failed"))) {
            forcedStatus.set(status);
            int before = callCountOf("SendSmsCode");
            StepVerifier.create(client.call("nestjs", WRITE_RPC, Map.of(), Map.of("phone", "13800000000"),
                false, "POST /sms/internal/send-code", JsonNode::toString, httpSupplier))
                .expectErrorSatisfies(error -> assertThat(error).isInstanceOf(BusinessException.class))
                .verify();
            assertThat(callCountOf("SendSmsCode")).isEqualTo(before + 1);
        }
        verify(httpSupplier, never()).get();
    }

    @Test
    void disabledClientUsesHttpDirectlyWithoutOpeningGrpcCall() {
        GrpcJsonClient client = client(false, true, true);
        StepVerifier.create(client.call("nestjs", WRITE_RPC, Map.of(), Map.of(), false,
            "POST /sms/internal/send-code", JsonNode::toString, () -> Mono.just("direct-http")))
            .expectNext("direct-http")
            .verifyComplete();
        verify(channelFactory, never()).getChannel(anyString());
    }

    @Test
    void encodesTypedRequestBodyAndExtractsTypedResponseData() {
        forcedStatus.set(null);
        responseJson.set("{\"code\":\"654321\"}");
        lastRequest.set(null);
        GrpcJsonClient client = client(true, true, true);

        StepVerifier.create(client.call("nestjs", WRITE_RPC, Map.of(),
            Map.of("phone", "13800000000", "type", "login"), false,
            "POST /sms/internal/send-code", node -> node.path("code").asText(), () -> Mono.just("http")))
            .expectNext("654321")
            .verifyComplete();

        JsonNode received = GrpcMessageConverter.toJsonNode(lastRequest.get());
        assertThat(received.path("body").path("phone").asText()).isEqualTo("13800000000");
        assertThat(received.path("body").path("type").asText()).isEqualTo("login");
    }

    private int callCountOf(String method) {
        return callCounts.getOrDefault(method, 0);
    }

    private ServerServiceDefinition buildFakeService(String fullService, String rpcName) {
        String rpcPath = "/" + fullService + "/" + rpcName;
        return ServerServiceDefinition.builder(fullService)
            .addMethod(registry.grpcMethod(rpcPath), ServerCalls.asyncUnaryCall((request, observer) -> {
                lastRequest.set(request);
                callCounts.merge(rpcName, 1, Integer::sum);
                Status status = forcedStatus.get();
                if (status != null && !status.isOk()) {
                    observer.onError(status.asRuntimeException());
                    return;
                }
                try {
                    Descriptors.Descriptor outType = registry.methodDescriptor(rpcPath).getOutputType();
                    DynamicMessage response;
                    if (outType.findFieldByName("data") == null) {
                        response = DynamicMessage.getDefaultInstance(outType);
                    } else {
                        ObjectNode node = mapper.createObjectNode();
                        node.set("data", mapper.readTree(responseJson.get()));
                        response = GrpcMessageConverter.toDynamicMessage(outType, node);
                    }
                    observer.onNext(response);
                    observer.onCompleted();
                } catch (Exception error) {
                    observer.onError(error);
                }
            }))
            .build();
    }

    private GrpcJsonClient client(boolean enabled, boolean fallbackHttp, boolean accessLog) {
        GrpcProperties properties = new GrpcProperties(true, 18081, true,
            new GrpcProperties.GrpcClient(enabled, fallbackHttp, 2000L, accessLog));
        return new GrpcJsonClient(properties, registry, tokenUtil, channelFactory, new ObjectMapper(),
            logger, discoveryProvider());
    }

    @SuppressWarnings("unchecked")
    private ObjectProvider<DiscoveryClient> discoveryProvider() {
        ObjectProvider<DiscoveryClient> provider = mock(ObjectProvider.class);
        lenient().when(provider.getIfAvailable()).thenReturn(discoveryClient);
        return provider;
    }

    private ServiceInstance instance(String host, String grpcPort) {
        return instanceWithMetadata(host, Map.of("grpc_port", grpcPort));
    }

    private ServiceInstance instanceWithMetadata(String host, Map<String, String> metadata) {
        ServiceInstance instance = mock(ServiceInstance.class);
        when(instance.getHost()).thenReturn(host);
        when(instance.getMetadata()).thenReturn(new HashMap<>(metadata));
        return instance;
    }

}
