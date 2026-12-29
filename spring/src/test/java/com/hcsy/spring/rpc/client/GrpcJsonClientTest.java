package com.hcsy.spring.rpc.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.atLeastOnce;
import static org.mockito.Mockito.clearInvocations;
import static org.mockito.Mockito.doThrow;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;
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
import com.hcsy.spring.observability.MetricsRecorder;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;
import com.hcsy.spring.rpc.GrpcReactorContexts;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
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
import io.grpc.ServerServiceDefinition;
import io.grpc.Status;
import io.grpc.inprocess.InProcessChannelBuilder;
import io.grpc.inprocess.InProcessServerBuilder;
import io.grpc.stub.ServerCalls;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import io.micrometer.prometheusmetrics.PrometheusConfig;
import io.micrometer.prometheusmetrics.PrometheusMeterRegistry;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.api.trace.propagation.W3CTraceContextPropagator;
import io.opentelemetry.context.Context;
import io.opentelemetry.context.propagation.ContextPropagators;
import io.opentelemetry.sdk.OpenTelemetrySdk;
import io.opentelemetry.sdk.testing.exporter.InMemorySpanExporter;
import io.opentelemetry.sdk.trace.SdkTracerProvider;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.export.SimpleSpanProcessor;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;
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
    private final AtomicBoolean hangResponse = new AtomicBoolean(false);
    private final AtomicBoolean completeWithoutMessage = new AtomicBoolean(false);
    private final CountDownLatch hangLatch = new CountDownLatch(1);
    private final AtomicReference<DynamicMessage> lastRequest = new AtomicReference<>();
    private final ObjectMapper mapper = new ObjectMapper();
    private final List<Metadata> receivedHeaders = new CopyOnWriteArrayList<>();
    private final Map<String, Integer> callCounts = new ConcurrentHashMap<>();
    private final Map<String, AtomicInteger> targetCallCounters = new ConcurrentHashMap<>();
    private final List<Server> extraServers = new ArrayList<>();
    private final List<ManagedChannel> extraChannels = new ArrayList<>();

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
        builder.addService(buildFakeService("spring.user.UserInternalService", "GetUserById"));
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
        for (ManagedChannel channel : extraChannels) {
            channel.shutdownNow();
        }
        for (Server targetServer : extraServers) {
            targetServer.shutdownNow();
        }
        extraChannels.clear();
        extraServers.clear();
        targetCallCounters.clear();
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
    void missingGrpcPortFallsBackForReadsAndNonIdempotentWritesWhenEnabledOrThrows503Otherwise() {
        List<ServiceInstance> emptyGrpcPortInstances = List.of(instanceWithMetadata("10.0.0.9", Map.of()));
        when(discoveryClient.getInstances("fastapi")).thenReturn(emptyGrpcPortInstances);
        GrpcJsonClient client = client(true, true, true);

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("no-grpc-http")))
            .expectNext("no-grpc-http")
            .verifyComplete();
        verify(logger).warning(argThat(message -> message.contains("discovery failed")
            && message.contains("reason=discovery_not_found")
            && message.contains("target=none") && message.contains(READ_RPC)));
        verify(logger).warning(argThat(message -> message.contains("trigger=discovery_not_found")));

        List<ServiceInstance> noGrpcPortNacos = List.of(instanceWithMetadata("10.0.0.10", Map.of()));
        when(discoveryClient.getInstances("nestjs")).thenReturn(noGrpcPortNacos);
        Supplier<Mono<String>> writeHttpSupplier = mock(Supplier.class);
        when(writeHttpSupplier.get()).thenReturn(Mono.just("write-http-ok"));
        GrpcJsonClient writeFallbackClient = client(true, true, true);
        StepVerifier.create(writeFallbackClient.call("nestjs", WRITE_RPC, Map.of(), Map.of(), false,
            "POST /sms/internal/send-code", JsonNode::toString, writeHttpSupplier))
            .expectNext("write-http-ok").verifyComplete();
        verify(writeHttpSupplier, times(1)).get();

        Supplier<Mono<String>> httpSupplier = mock(Supplier.class);
        GrpcJsonClient noFallbackClient = client(true, false, true);
        StepVerifier.create(noFallbackClient.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpSupplier))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(503))
            .verify();
        StepVerifier.create(noFallbackClient.call("nestjs", WRITE_RPC, Map.of(), Map.of(), false,
            "POST /sms/internal/send-code", JsonNode::toString, httpSupplier))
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

        for (Status status : List.of(Status.UNAVAILABLE, Status.DEADLINE_EXCEEDED, Status.RESOURCE_EXHAUSTED,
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

    @Test
    void resourceExhaustedFallsBackOnlyForIdempotentReadsAndNacosErrorFallsBackForWrite() {
        forcedStatus.set(Status.RESOURCE_EXHAUSTED.withDescription("message too large"));
        GrpcJsonClient readClient = client(true, true, true);
        StepVerifier.create(readClient.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("re-http")))
            .expectNext("re-http").verifyComplete();
        verify(logger).warning(argThat(message -> message.contains("trigger=resource_exhausted")));

        Supplier<Mono<String>> writeSupplier = mock(Supplier.class);
        when(writeSupplier.get()).thenReturn(Mono.just("never-http"));
        GrpcJsonClient writeClient = client(true, true, true);
        StepVerifier.create(writeClient.call("nestjs", WRITE_RPC, Map.of(), Map.of(), false,
            "POST /sms/internal/send-code", JsonNode::toString, writeSupplier))
            .expectError(BusinessException.class).verify();
        verify(writeSupplier, never()).get();

        // Nacos 查询异常导致拿不到实例也归入未发出请求的寻址失败，非幂等写可安全回退
        when(discoveryClient.getInstances("nestjs")).thenThrow(new IllegalStateException("nacos down"));
        Supplier<Mono<String>> discoveryFallback = mock(Supplier.class);
        when(discoveryFallback.get()).thenReturn(Mono.just("write-discovery-http"));
        GrpcJsonClient nacosErrorClient = client(true, true, true);
        StepVerifier.create(nacosErrorClient.call("nestjs", WRITE_RPC, Map.of(), Map.of(), false,
            "POST /sms/internal/send-code", JsonNode::toString, discoveryFallback))
            .expectNext("write-discovery-http").verifyComplete();
        verify(discoveryFallback, times(1)).get();
        verify(logger).warning(argThat(message -> message.contains("trigger=discovery_not_found")));
    }

    @Test
    void resolveTargetsCachesForFiveSecondsAndQueriesDiscoveryOffCallerThread() throws Exception {
        AtomicLong now = new AtomicLong(10_000L);
        GrpcJsonClient cachedClient = new GrpcJsonClient(
            new GrpcProperties(new GrpcProperties.GrpcServer(true, 18081, true, 33554432),
                new GrpcProperties.GrpcClient(true, true, 2000L, true, 33554432)),
            registry, tokenUtil, channelFactory, new ObjectMapper(), logger, discoveryProvider(),
            new MetricsRecorder(new SimpleMeterRegistry()), now::get);

        assertThat(cachedClient.resolveTargets("fastapi")).hasSize(1);
        assertThat(cachedClient.resolveTargets("fastapi")).hasSize(1);
        verify(discoveryClient, times(1)).getInstances("fastapi");
        now.addAndGet(5_100L);
        assertThat(cachedClient.resolveTargets("fastapi")).hasSize(1);
        verify(discoveryClient, times(2)).getInstances("fastapi");

        AtomicReference<String> queryThread = new AtomicReference<>();
        when(discoveryClient.getInstances("nestjs")).thenAnswer(inv -> {
            queryThread.set(Thread.currentThread().getName());
            return List.of(instance("10.0.0.10", "18083"));
        });
        GrpcJsonClient asyncClient = client(true, true, true);
        responseJson.set("[1,2,3]");
        forcedStatus.set(null);
        StepVerifier.create(asyncClient.call("nestjs", WRITE_RPC, Map.of(), Map.of(), false,
            "POST /sms/internal/send-code", JsonNode::toString, () -> Mono.just("http")))
            .expectNextCount(1).verifyComplete();
        assertThat(queryThread.get()).isNotNull().isNotEqualTo(Thread.currentThread().getName());
        assertThat(queryThread.get()).contains("boundedElastic");
    }

    @Test
    void resolveTargetsCollapsesConcurrentCacheMissIntoSingleDiscoveryQuery() throws Exception {
        AtomicLong now = new AtomicLong(10_000L);
        GrpcJsonClient cachedClient = new GrpcJsonClient(
            new GrpcProperties(new GrpcProperties.GrpcServer(true, 18081, true, 33554432),
                new GrpcProperties.GrpcClient(true, true, 2000L, true, 33554432)),
            registry, tokenUtil, channelFactory, new ObjectMapper(), logger, discoveryProvider(),
            new MetricsRecorder(new SimpleMeterRegistry()), now::get);
        assertThat(cachedClient.resolveTargets("fastapi")).containsExactly("10.0.0.9:18084");
        verify(discoveryClient, times(1)).getInstances("fastapi");
        now.addAndGet(5_100L);

        AtomicInteger queries = new AtomicInteger();
        CountDownLatch enteredDiscovery = new CountDownLatch(1);
        CountDownLatch releaseDiscovery = new CountDownLatch(1);
        when(discoveryClient.getInstances("fastapi")).thenAnswer(inv -> {
            queries.incrementAndGet();
            enteredDiscovery.countDown();
            assertThat(releaseDiscovery.await(5, TimeUnit.SECONDS)).isTrue();
            return List.of(instance("10.0.0.9", "18084"));
        });

        int threadCount = 6;
        ExecutorService pool = Executors.newFixedThreadPool(threadCount);
        CountDownLatch launched = new CountDownLatch(threadCount);
        try {
            List<Future<List<String>>> futures = new ArrayList<>();
            for (int index = 0; index < threadCount; index++) {
                futures.add(pool.submit(() -> {
                    launched.countDown();
                    return cachedClient.resolveTargets("fastapi");
                }));
            }
            assertThat(enteredDiscovery.await(5, TimeUnit.SECONDS)).isTrue();
            assertThat(launched.await(5, TimeUnit.SECONDS)).isTrue();
            releaseDiscovery.countDown();
            for (Future<List<String>> future : futures) {
                assertThat(future.get(5, TimeUnit.SECONDS)).containsExactly("10.0.0.9:18084");
            }
            assertThat(queries.get()).isEqualTo(1);
        } finally {
            releaseDiscovery.countDown();
            pool.shutdownNow();
        }
    }

    @Test
    void resolveTargetsFiltersUnhealthyBlankHostsNullMetadataAndHandlesMissingProvider() {
        ServiceInstance nullHost = mock(ServiceInstance.class);
        when(nullHost.getHost()).thenReturn(null);
        ServiceInstance blankHost = instanceWithMetadata("  ", Map.of("grpc_port", "18084"));
        ServiceInstance nullMetadata = mock(ServiceInstance.class);
        when(nullMetadata.getHost()).thenReturn("10.0.0.3");
        when(nullMetadata.getMetadata()).thenReturn(null);
        ServiceInstance unhealthy = instanceWithMetadata("10.0.0.4", Map.of("grpc_port", "18084", "healthy", "false"));
        ServiceInstance disabled = instanceWithMetadata("10.0.0.5", Map.of("grpc_port", "18084", "enabled", "FALSE"));
        ServiceInstance bracketIpv6 = instanceWithMetadata("[2001:db8::9]", Map.of("grpc_port", "18084"));
        ServiceInstance valid = instance("10.0.0.6", "18085");
        when(discoveryClient.getInstances("spring")).thenReturn(Arrays.asList(
            null, nullHost, blankHost, nullMetadata, unhealthy, disabled, bracketIpv6, valid));

        GrpcJsonClient client = client(true, true, true);
        assertThat(client.resolveTargets("spring"))
            .containsExactly("[2001:db8::9]:18084", "10.0.0.6:18085");

        ObjectProvider<DiscoveryClient> emptyProvider = mock(ObjectProvider.class);
        GrpcJsonClient noProviderClient = new GrpcJsonClient(
            new GrpcProperties(new GrpcProperties.GrpcServer(true, 18081, true, 33554432),
                new GrpcProperties.GrpcClient(true, true, 1000L, true, 33554432)),
            registry, tokenUtil, channelFactory, new ObjectMapper(), logger, emptyProvider);
        assertThat(noProviderClient.resolveTargets("spring")).isEmpty();

        when(discoveryClient.getInstances("spring")).thenReturn(null);
        assertThat(client(true, true, true).resolveTargets("spring")).isEmpty();
    }

    @Test
    void nonAsciiIdentityMetadataIsDroppedAndTokenSanitizedWithoutQuestionMarksOrErrors() {
        GrpcJsonClient client = client(true, true, true);
        receivedHeaders.clear();

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http"))
            .contextWrite(ctx -> UserContext.writeContext(ctx, 42L, "张三", "会话-1", "tok中文abc", null)))
            .expectNext("[1,2,3]").verifyComplete();
        Metadata first = receivedHeaders.get(receivedHeaders.size() - 1);
        assertThat(first.get(Metadata.Key.of("x-username", Metadata.ASCII_STRING_MARSHALLER))).isNull();
        assertThat(first.get(Metadata.Key.of("x-session-id", Metadata.ASCII_STRING_MARSHALLER))).isNull();
        assertThat(first.get(Metadata.Key.of("authorization", Metadata.ASCII_STRING_MARSHALLER)))
            .isEqualTo("Bearer tokabc");

        String bellSession = "s" + ((char) 7) + "s";
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http"))
            .contextWrite(ctx -> UserContext.writeContext(ctx, 42L, "al\n冰", bellSession, "纯中文", null)))
            .expectNext("[1,2,3]").verifyComplete();
        Metadata second = receivedHeaders.get(receivedHeaders.size() - 1);
        assertThat(second.get(Metadata.Key.of("x-username", Metadata.ASCII_STRING_MARSHALLER))).isNull();
        assertThat(second.get(Metadata.Key.of("x-session-id", Metadata.ASCII_STRING_MARSHALLER))).isNull();
        assertThat(second.get(Metadata.Key.of("authorization", Metadata.ASCII_STRING_MARSHALLER))).isNull();

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http"))
            .contextWrite(ctx -> UserContext.writeContext(ctx, null, "alice", null, "Bearer plain-jwt", null)))
            .expectNext("[1,2,3]").verifyComplete();
        Metadata third = receivedHeaders.get(receivedHeaders.size() - 1);
        assertThat(third.get(Metadata.Key.of("authorization", Metadata.ASCII_STRING_MARSHALLER)))
            .isEqualTo("Bearer plain-jwt");
        verify(logger, atLeastOnce()).debug(anyString());
    }

    @Test
    void mapperFailureLogsNoOkLineAndDoesNotFallbackOrRecordSuccessMetric() {
        clearInvocations(logger);
        forcedStatus.set(null);
        responseJson.set("[1,2,3]");
        PrometheusMeterRegistry prometheus = new PrometheusMeterRegistry(PrometheusConfig.DEFAULT);
        GrpcJsonClient client = clientWithMetrics(prometheus, true, true, true);
        Supplier<Mono<String>> fallback = mock(Supplier.class);

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", node -> {
                throw new IllegalArgumentException("bad payload");
            }, fallback))
            .expectErrorSatisfies(error -> {
                assertThat(error).isInstanceOf(BusinessException.class);
                assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(503);
            }).verify();

        verify(fallback, never()).get();
        verify(logger, never()).info(argThat(message -> message != null && message.contains("status=OK")));
        assertThat(prometheus.get("mix_client_requests_total")
            .tags("target_service", "fastapi", "method", "gRPC", "outcome", "failure")
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.find("mix_grpc_fallback_total").counter()).isNull();
    }

    @Test
    void clientMetricsCountGrpcAttemptsIndependentlyOfHttpFallbackResultAndScrapeExactNames() {
        PrometheusMeterRegistry prometheus = new PrometheusMeterRegistry(PrometheusConfig.DEFAULT);
        forcedStatus.set(null);
        GrpcJsonClient client = clientWithMetrics(prometheus, true, true, true);

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")))
            .expectNext("[1,2,3]").verifyComplete();

        forcedStatus.set(Status.UNAVAILABLE);
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http-ok")))
            .expectNext("http-ok").verifyComplete();

        String scrape = prometheus.scrape();
        assertThat(scrape).contains("mix_grpc_client_requests_total")
            .contains("mix_grpc_client_request_duration_seconds_bucket")
            .contains("mix_grpc_fallback_total")
            .contains("method=\"gRPC\"")
            .doesNotContain("_total_total", "_seconds_seconds");
        assertThat(prometheus.get("mix_client_requests_total")
            .tags("target_service", "fastapi", "method", "gRPC", "outcome", "success")
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_client_requests_total")
            .tags("target_service", "fastapi", "method", "gRPC", "outcome", "failure")
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_grpc_fallback_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC)
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_grpc_client_requests_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC, "grpc_code", "ok")
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_grpc_client_requests_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC, "grpc_code", "unavailable")
            .counter().count()).isEqualTo(1.0);
    }

    @Test
    void otelParentFromReactorContextSurvivesPublishOnAndLeavesNoThreadLocalScope() {
        Span upstream = tracerProvider.get("http-test").spanBuilder("http-GET").startSpan();
        Context otelParent = Context.root().with(upstream);
        try {
            GrpcJsonClient client = client(true, true, true);
            Mono<String> chained = client.call("fastapi", READ_RPC, Map.of(), null, true,
                "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http"))
                .publishOn(Schedulers.boundedElastic())
                .contextWrite(ctx -> ctx.put(GrpcReactorContexts.OTEL_CONTEXT_KEY, otelParent));
            StepVerifier.create(chained).expectNext("[1,2,3]").verifyComplete();

            List<SpanData> clientSpans = exporter.getFinishedSpanItems().stream()
                .filter(s -> s.getKind() == SpanKind.CLIENT).toList();
            assertThat(clientSpans).hasSize(1);
            assertThat(clientSpans.get(0).getTraceId()).isEqualTo(upstream.getSpanContext().getTraceId());
            assertThat(clientSpans.get(0).getParentSpanId()).isEqualTo(upstream.getSpanContext().getSpanId());
            assertThat(Context.current()).isEqualTo(Context.root());
            assertThat(Span.current().getSpanContext().isValid()).isFalse();

            StepVerifier.create(Mono.fromCallable(() -> Context.current().equals(Context.root()))
                .subscribeOn(Schedulers.boundedElastic()))
                .expectNext(true).verifyComplete();
        } finally {
            upstream.end();
        }
    }

    @Test
    void cancellationAndEmptyResponseAndLongErrorReasonCoverEdgeBranches() throws Exception {
        GrpcJsonClient client = client(true, true, true);
        hangResponse.set(true);
        try {
            StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
                "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")))
                .then(() -> awaitUninterruptibly(hangLatch))
                .thenCancel()
                .verify();
        } finally {
            hangResponse.set(false);
        }

        completeWithoutMessage.set(true);
        try {
            StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, false,
                "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")))
                .expectErrorSatisfies(error -> assertThat(error).isInstanceOf(BusinessException.class))
                .verify();
        } finally {
            completeWithoutMessage.set(false);
        }

        // 消息类型 data 未设置时 root 无 data 键，extractDataNode 返回 NullNode 且 countItems 计 0
        String userRpc = "/spring.user.UserInternalService/GetUserById";
        List<ServiceInstance> springInstances = List.of(instance("10.0.0.9", "18081"));
        when(discoveryClient.getInstances("spring")).thenReturn(springInstances);
        responseJson.set("null");
        forcedStatus.set(null);
        StepVerifier.create(client.call("spring", userRpc, Map.of("id", 1), null, true,
            "GET /users/internal", JsonNode::toString, () -> Mono.just("http")))
            .expectNext("null").verifyComplete();
        responseJson.set("[1,2,3]");

        forcedStatus.set(Status.INTERNAL.withDescription("x".repeat(300)));
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, false,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")))
            .expectError(BusinessException.class).verify();

        // 本地构建请求异常（未知 RPC 路径）走 Mono 错误且不抛未包装运行时异常到订阅者外
        StepVerifier.create(client.call("fastapi", "/missing.Service/NoSuch", Map.of(), null, true,
            "GET /missing", JsonNode::toString, () -> Mono.just("http")))
            .expectError(IllegalArgumentException.class).verify();
    }

    @Test
    void channelNewCallStartThrowingRuntimeExceptionIsDeliveredAsReactiveError() {
        Channel brokenChannel = new Channel() {
            @Override
            public String authority() {
                return "broken";
            }

            @Override
            public <ReqT, RespT> ClientCall<ReqT, RespT> newCall(
                MethodDescriptor<ReqT, RespT> method, CallOptions callOptions) {
                ClientCall<ReqT, RespT> call = mock(ClientCall.class);
                doThrow(new IllegalStateException("channel closed")).when(call)
                    .start(any(), any());
                return call;
            }
        };
        when(channelFactory.getChannel(anyString())).thenReturn(brokenChannel);
        GrpcJsonClient client = client(true, true, true);
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, false,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")))
            .expectError(IllegalStateException.class).verify();
    }

    @Test
    void idempotentReadUnavailableOnFirstTargetRetriesNextTargetWithoutHttpFallback() throws Exception {
        String target1 = "10.0.0.21:18084";
        String target2 = "10.0.0.22:18084";
        List<ServiceInstance> instances = List.of(
            instance("10.0.0.21", "18084"), instance("10.0.0.22", "18084"));
        when(discoveryClient.getInstances("fastapi")).thenReturn(instances);
        registerTargetBackend(target1, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(Status.UNAVAILABLE), new AtomicReference<>("[1]"));
        registerTargetBackend(target2, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(null), new AtomicReference<>("[7,8]"));

        Span upstream = tracerProvider.get("upstream-test").spanBuilder("upstream-read").startSpan();
        Context otelParent = Context.root().with(upstream);
        PrometheusMeterRegistry prometheus = new PrometheusMeterRegistry(PrometheusConfig.DEFAULT);
        GrpcJsonClient client = clientWithMetrics(prometheus, true, true, true);
        Supplier<Mono<String>> httpFallback = mock(Supplier.class);
        try {
            StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
                "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpFallback)
                .contextWrite(ctx -> ctx.put(GrpcReactorContexts.OTEL_CONTEXT_KEY, otelParent)))
                .expectNext("[7,8]").verifyComplete();
        } finally {
            upstream.end();
        }

        assertThat(targetCalls(target1)).isEqualTo(1);
        assertThat(targetCalls(target2)).isEqualTo(1);
        verify(httpFallback, never()).get();
        assertThat(prometheus.find("mix_grpc_fallback_total").counter()).isNull();
        assertThat(prometheus.get("mix_grpc_client_requests_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC, "grpc_code", "unavailable")
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_grpc_client_requests_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC, "grpc_code", "ok")
            .counter().count()).isEqualTo(1.0);
        List<SpanData> clientSpans = exporter.getFinishedSpanItems().stream()
            .filter(span -> span.getKind() == SpanKind.CLIENT).toList();
        assertThat(clientSpans).hasSize(2).allMatch(span -> span.getSpanContext().getTraceId()
            .equals(upstream.getSpanContext().getTraceId()));
    }

    @Test
    void idempotentCrossTargetRetryDoesNotDependOnFallbackHttpSwitch() throws Exception {
        String target1 = "10.0.0.23:18084";
        String target2 = "10.0.0.24:18084";
        List<ServiceInstance> instances = List.of(
            instance("10.0.0.23", "18084"), instance("10.0.0.24", "18084"));
        when(discoveryClient.getInstances("fastapi")).thenReturn(instances);
        registerTargetBackend(target1, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(Status.DEADLINE_EXCEEDED), new AtomicReference<>("[1]"));
        registerTargetBackend(target2, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(null), new AtomicReference<>("[9]"));

        GrpcJsonClient client = client(true, false, false);
        Supplier<Mono<String>> httpFallback = mock(Supplier.class);
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpFallback))
            .expectNext("[9]").verifyComplete();

        assertThat(targetCalls(target1)).isEqualTo(1);
        assertThat(targetCalls(target2)).isEqualTo(1);
        verify(httpFallback, never()).get();
    }

    @Test
    void nonIdempotentWriteUnavailableDoesNotSwitchSecondTarget() throws Exception {
        String target1 = "10.0.0.31:18083";
        String target2 = "10.0.0.32:18083";
        List<ServiceInstance> instances = List.of(
            instance("10.0.0.31", "18083"), instance("10.0.0.32", "18083"));
        when(discoveryClient.getInstances("nestjs")).thenReturn(instances);
        registerTargetBackend(target1, "nestjs.message.MessageInternalService", "SendSmsCode",
            new AtomicReference<>(Status.UNAVAILABLE), new AtomicReference<>("null"));
        registerTargetBackend(target2, "nestjs.message.MessageInternalService", "SendSmsCode",
            new AtomicReference<>(null), new AtomicReference<>("null"));

        PrometheusMeterRegistry prometheus = new PrometheusMeterRegistry(PrometheusConfig.DEFAULT);
        GrpcJsonClient client = clientWithMetrics(prometheus, true, true, true);
        Supplier<Mono<String>> httpFallback = mock(Supplier.class);
        StepVerifier.create(client.call("nestjs", WRITE_RPC, Map.of(), Map.of("phone", "13800000000"),
            false, "POST /sms/internal/send-code", JsonNode::toString, httpFallback))
            .expectErrorSatisfies(error -> {
                assertThat(error).isInstanceOf(BusinessException.class);
                assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(503);
            })
            .verify();

        assertThat(targetCalls(target1)).isEqualTo(1);
        assertThat(targetCalls(target2)).isZero();
        verify(httpFallback, never()).get();
        assertThat(prometheus.find("mix_grpc_fallback_total").counter()).isNull();
    }

    @Test
    void allTargetsFailIdempotentExhaustsEachTargetOnceAndFallsBackToHttpOnce() throws Exception {
        String target1 = "10.0.0.41:18084";
        String target2 = "10.0.0.42:18084";
        String target3 = "10.0.0.43:18084";
        List<ServiceInstance> instances = List.of(
            instance("10.0.0.41", "18084"), instance("10.0.0.42", "18084"),
            instance("10.0.0.43", "18084"));
        when(discoveryClient.getInstances("fastapi")).thenReturn(instances);
        registerTargetBackend(target1, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(Status.UNAVAILABLE), new AtomicReference<>("null"));
        registerTargetBackend(target2, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(Status.DEADLINE_EXCEEDED), new AtomicReference<>("null"));
        registerTargetBackend(target3, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(Status.RESOURCE_EXHAUSTED), new AtomicReference<>("null"));

        PrometheusMeterRegistry prometheus = new PrometheusMeterRegistry(PrometheusConfig.DEFAULT);
        GrpcJsonClient client = clientWithMetrics(prometheus, true, true, true);
        Supplier<Mono<String>> httpFallback = mock(Supplier.class);
        when(httpFallback.get()).thenReturn(Mono.just("http-after-all-failed"));

        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpFallback))
            .expectNext("http-after-all-failed").verifyComplete();

        assertThat(targetCalls(target1)).isEqualTo(1);
        assertThat(targetCalls(target2)).isEqualTo(1);
        assertThat(targetCalls(target3)).isEqualTo(1);
        verify(httpFallback, times(1)).get();
        assertThat(prometheus.get("mix_grpc_fallback_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC)
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_client_requests_total")
            .tags("target_service", "fastapi", "method", "gRPC", "outcome", "failure")
            .counter().count()).isEqualTo(3.0);
        assertThat(prometheus.get("mix_grpc_client_requests_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC, "grpc_code", "unavailable")
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_grpc_client_requests_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC, "grpc_code", "deadline_exceeded")
            .counter().count()).isEqualTo(1.0);
        assertThat(prometheus.get("mix_grpc_client_requests_total")
            .tags("target_service", "fastapi", "rpc_method", READ_RPC, "grpc_code", "resource_exhausted")
            .counter().count()).isEqualTo(1.0);
        verify(logger, times(2)).warning(argThat(message -> message.contains("willRetryTarget=true")
            && message.contains("action=retry_next_target")));
        verify(logger).warning(argThat(message -> message.contains("willRetryTarget=false")
            && message.contains("willFallback=true")));
    }

    @Test
    void businessErrorCodeDoesNotSwitchTargetOrFallbackHttp() throws Exception {
        String target1 = "10.0.0.51:18084";
        String target2 = "10.0.0.52:18084";
        List<ServiceInstance> instances = List.of(
            instance("10.0.0.51", "18084"), instance("10.0.0.52", "18084"));
        when(discoveryClient.getInstances("fastapi")).thenReturn(instances);
        AtomicReference<Status> firstStatus = new AtomicReference<>();
        registerTargetBackend(target1, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            firstStatus, new AtomicReference<>("null"));
        registerTargetBackend(target2, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(null), new AtomicReference<>("[2]"));

        Supplier<Mono<String>> httpFallback = mock(Supplier.class);
        Map<Status.Code, Integer> expectedHttpStatus = Map.of(
            Status.Code.INVALID_ARGUMENT, 400,
            Status.Code.UNAUTHENTICATED, 401,
            Status.Code.PERMISSION_DENIED, 403,
            Status.Code.NOT_FOUND, 404);
        int expectedFirstCalls = 0;
        for (Map.Entry<Status.Code, Integer> entry : expectedHttpStatus.entrySet()) {
            firstStatus.set(Status.fromCode(entry.getKey()).withDescription("business rejected"));
            GrpcJsonClient client = client(true, true, true);
            expectedFirstCalls++;
            StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
                "GET /ai-users/internal/configured-user-ids", JsonNode::toString, httpFallback))
                .expectErrorSatisfies(error -> {
                    assertThat(error).isInstanceOf(BusinessException.class);
                    assertThat(((BusinessException) error).getHttpStatus())
                        .isEqualTo(entry.getValue());
                })
                .verify();
            assertThat(targetCalls(target1)).isEqualTo(expectedFirstCalls);
            assertThat(targetCalls(target2)).isZero();
        }
        verify(httpFallback, never()).get();
    }

    @Test
    void roundRobinStartRotatesCandidatesAcrossLogicalCalls() throws Exception {
        String target1 = "10.0.0.61:18084";
        String target2 = "10.0.0.62:18084";
        List<ServiceInstance> instances = List.of(
            instance("10.0.0.61", "18084"), instance("10.0.0.62", "18084"));
        when(discoveryClient.getInstances("fastapi")).thenReturn(instances);
        registerTargetBackend(target1, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(null), new AtomicReference<>("[1]"));
        registerTargetBackend(target2, "fastapi.ai.AiInternalService", "GetConfiguredUserIds",
            new AtomicReference<>(null), new AtomicReference<>("[2]"));

        GrpcJsonClient client = client(true, true, false);
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")))
            .expectNext("[1]").verifyComplete();
        StepVerifier.create(client.call("fastapi", READ_RPC, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", JsonNode::toString, () -> Mono.just("http")))
            .expectNext("[2]").verifyComplete();

        assertThat(targetCalls(target1)).isEqualTo(1);
        assertThat(targetCalls(target2)).isEqualTo(1);
    }

    private int targetCalls(String target) {
        AtomicInteger counter = targetCallCounters.get(target);
        return counter != null ? counter.get() : 0;
    }

    /** 为指定 target 注册独立的内存 gRPC 服务端与通道，不监听端口也不访问外部网络 */
    private void registerTargetBackend(String target, String fullService, String rpcName,
        AtomicReference<Status> statusRef, AtomicReference<String> responseRef) throws IOException {
        String serverName = InProcessServerBuilder.generateName();
        String rpcPath = "/" + fullService + "/" + rpcName;
        AtomicInteger calls = new AtomicInteger();
        ServerServiceDefinition service = ServerServiceDefinition.builder(fullService)
            .addMethod(registry.grpcMethod(rpcPath), ServerCalls.asyncUnaryCall((request, observer) -> {
                calls.incrementAndGet();
                Status status = statusRef.get();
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
                        node.set("data", mapper.readTree(responseRef.get()));
                        response = GrpcMessageConverter.toDynamicMessage(outType, node);
                    }
                    observer.onNext(response);
                    observer.onCompleted();
                } catch (Exception error) {
                    observer.onError(error);
                }
            }))
            .build();
        Server targetServer = InProcessServerBuilder.forName(serverName)
            .directExecutor().addService(service).build().start();
        ManagedChannel targetChannel = InProcessChannelBuilder.forName(serverName)
            .directExecutor().build();
        extraServers.add(targetServer);
        extraChannels.add(targetChannel);
        targetCallCounters.put(target, calls);
        when(channelFactory.getChannel(target)).thenReturn(
            ClientInterceptors.intercept(targetChannel, new GrpcOtelClientInterceptor()));
    }

    private void awaitUninterruptibly(CountDownLatch latch) {
        boolean interrupted = false;
        try {
            while (true) {
                try {
                    latch.await(5, TimeUnit.SECONDS);
                    return;
                } catch (InterruptedException error) {
                    interrupted = true;
                }
            }
        } finally {
            if (interrupted) {
                Thread.currentThread().interrupt();
            }
        }
    }

    private GrpcJsonClient clientWithMetrics(PrometheusMeterRegistry prometheus, boolean enabled,
        boolean fallbackHttp, boolean accessLog) {
        GrpcProperties properties = new GrpcProperties(
            new GrpcProperties.GrpcServer(true, 18081, true, 33554432),
            new GrpcProperties.GrpcClient(enabled, fallbackHttp, 2000L, accessLog, 33554432));
        return new GrpcJsonClient(properties, registry, tokenUtil, channelFactory, new ObjectMapper(),
            logger, discoveryProvider(), new MetricsRecorder(prometheus));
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
                if (hangResponse.get()) {
                    hangLatch.countDown();
                    return;
                }
                if (completeWithoutMessage.get()) {
                    observer.onCompleted();
                    return;
                }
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
        GrpcProperties properties = new GrpcProperties(
            new GrpcProperties.GrpcServer(true, 18081, true, 33554432),
            new GrpcProperties.GrpcClient(enabled, fallbackHttp, 2000L, accessLog, 33554432));
        return new GrpcJsonClient(properties, registry, tokenUtil, channelFactory, new ObjectMapper(),
            logger, discoveryProvider());
    }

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
