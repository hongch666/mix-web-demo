package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;

import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.mockito.Mockito;

import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.config.properties.GrpcProperties;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;
import com.hcsy.spring.rpc.GrpcReactorContexts;
import com.hcsy.spring.web.controller.ArticleCollectController;
import com.hcsy.spring.web.controller.ArticleController;
import com.hcsy.spring.web.controller.ArticleLikeController;
import com.hcsy.spring.web.controller.CategoryController;
import com.hcsy.spring.web.controller.CommentsController;
import com.hcsy.spring.web.controller.FocusController;
import com.hcsy.spring.web.controller.OssReferenceController;
import com.hcsy.spring.web.controller.SqlToolsController;
import com.hcsy.spring.web.controller.UserController;
import com.hcsy.spring.web.controller.WarehouseSyncController;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.node.NullNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.google.protobuf.Descriptors;
import com.google.protobuf.DynamicMessage;
import io.grpc.CallOptions;
import io.grpc.Channel;
import io.grpc.ClientInterceptors;
import io.grpc.ManagedChannel;
import io.grpc.Metadata;
import io.grpc.Server;
import io.grpc.ServerServiceDefinition;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.grpc.inprocess.InProcessChannelBuilder;
import io.grpc.inprocess.InProcessServerBuilder;
import io.grpc.stub.ClientCalls;
import io.grpc.stub.MetadataUtils;
import io.grpc.stub.StreamObserver;
import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.common.AttributeKey;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanKind;
import io.opentelemetry.api.trace.StatusCode;
import io.opentelemetry.api.trace.propagation.W3CTraceContextPropagator;
import io.opentelemetry.context.Context;
import io.opentelemetry.context.propagation.ContextPropagators;
import io.opentelemetry.sdk.OpenTelemetrySdk;
import io.opentelemetry.sdk.testing.exporter.InMemorySpanExporter;
import io.opentelemetry.sdk.trace.SdkTracerProvider;
import io.opentelemetry.sdk.trace.data.SpanData;
import io.opentelemetry.sdk.trace.export.SimpleSpanProcessor;
import jakarta.validation.Validation;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;
import reactor.test.StepVerifier;
import reactor.util.context.ContextView;

class SpringGrpcServerFactoryTest {

    private static final String TRACE_ID = "11111111111111111111111111111111";
    private static final String SPAN_ID = "2222222222222222";
    private static final String GET_USER_RPC = "/spring.user.UserInternalService/GetUserById";

    private final GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();
    private final ObjectMapper objectMapper = new ObjectMapper()
        .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
        .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false)
        .registerModule(new JavaTimeModule());
    private final SimpleLogger logger = mock(SimpleLogger.class);
    private final AtomicReference<Object> nextControllerData = new AtomicReference<>();
    private final InternalTokenUtil tokenUtil = mock(InternalTokenUtil.class);

    private InMemorySpanExporter exporter;
    private SdkTracerProvider tracerProvider;
    private OpenTelemetrySdk openTelemetry;
    private final List<ManagedChannel> managedToClose = new ArrayList<>();

    @BeforeEach
    void setUpOtel() {
        GlobalOpenTelemetry.resetForTest();
        exporter = InMemorySpanExporter.create();
        tracerProvider = SdkTracerProvider.builder()
            .addSpanProcessor(SimpleSpanProcessor.create(exporter))
            .build();
        openTelemetry = OpenTelemetrySdk.builder()
            .setTracerProvider(tracerProvider)
            .setPropagators(ContextPropagators.create(W3CTraceContextPropagator.getInstance()))
            .build();
        GlobalOpenTelemetry.set(openTelemetry);
    }

    @AfterEach
    void tearDownOtel() {
        for (ManagedChannel channel : managedToClose) {
            channel.shutdownNow();
        }
        managedToClose.clear();
        tracerProvider.close();
        GlobalOpenTelemetry.resetForTest();
    }

    @Test
    void realEndpointProvidersCoverExactSixtyNineProtoRpcs() {
        List<GrpcEndpointProvider> providers = realProviders();
        SpringGrpcServerFactory factory = newFactory(providers, true);

        assertThat(factory.getRegisteredRpcPaths()).hasSize(69);
        List<ServerServiceDefinition> definitions = factory.buildServiceDefinitions();
        assertThat(definitions).hasSize(10);
        assertThat(definitions.stream().mapToInt(definition -> definition.getMethods().size()).sum())
            .isEqualTo(69);

        assertThatThrownBy(() -> newFactory(List.of(() -> Map.of()), true))
            .isInstanceOf(IllegalStateException.class)
            .hasMessageContaining("不一致");
    }

    @Test
    void inProcessEndToEndPropagatesSpanAndUserContextAndClosesAuthFailureSpan() {
        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> handlers = defaultHandlers();
        AtomicReference<String> observedTraceId = new AtomicReference<>();
        AtomicLong observedUserId = new AtomicLong();
        handlers.put(GET_USER_RPC, ctx -> Mono.deferContextual(reactorCtx -> Mono.fromSupplier(() -> {
            SpanSnapshot snapshot = snapshot(reactorCtx);
            observedTraceId.set(snapshot.traceId());
            observedUserId.set(UserContext.getUserId(reactorCtx));
            return objectMapper.valueToTree(Map.of("id", 7));
        })));

        SpringGrpcServerFactory factory = newFactory(List.of(() -> handlers), true);
        Server server = null;
        ManagedChannel channel = null;
        try {
            String serverName = "grpc-test-" + System.nanoTime();
            InProcessServerBuilder serverBuilder = InProcessServerBuilder.forName(serverName).directExecutor();
            for (ServerServiceDefinition definition : factory.buildServiceDefinitions()) {
                serverBuilder.addService(definition);
            }
            server = serverBuilder.build().start();
            channel = InProcessChannelBuilder.forName(serverName).directExecutor().build();
            managedToClose.add(channel);

            when(tokenUtil.validateInternalToken("good-token")).thenReturn(true);
            when(tokenUtil.extractUserId("good-token")).thenReturn(55L);

            Metadata headers = new Metadata();
            headers.put(Metadata.Key.of("internal-token", Metadata.ASCII_STRING_MARSHALLER),
                "Bearer good-token");
            headers.put(Metadata.Key.of("traceparent", Metadata.ASCII_STRING_MARSHALLER),
                "00-" + TRACE_ID + "-" + SPAN_ID + "-01");

            String happyRpc = "/spring.user.UserInternalService/GetUserById";
            StepVerifier.create(callUnary(channel, happyRpc, headers, "{\"id\":7}"))
                .assertNext(message -> assertThat(GrpcMessageConverter.toJsonNode(message)
                    .path("data").path("id").asLong()).isEqualTo(7L))
                .verifyComplete();
            assertThat(observedTraceId.get()).isEqualTo(TRACE_ID);
            assertThat(observedUserId.get()).isEqualTo(55L);

            SpanData happySpan = exporter.getFinishedSpanItems().stream()
                .filter(span -> span.getKind() == SpanKind.SERVER && span.getName().endsWith("GetUserById"))
                .findFirst().orElseThrow();
            assertThat(happySpan.getTraceId()).isEqualTo(TRACE_ID);
            assertThat(happySpan.getParentSpanContext().getSpanId()).isEqualTo(SPAN_ID);
            assertThat(happySpan.getStatus().getStatusCode()).isEqualTo(StatusCode.OK);
            assertThat(happySpan.getAttributes().get(AttributeKey.stringKey("rpc.system")))
                .isEqualTo("grpc");

            // 缺少 token 时鉴权拦截器直接 abort，最外层 OTel Span 也必须关闭且标记错误
            exporter.reset();
            StepVerifier.create(callUnary(channel, happyRpc, new Metadata(), "{}"))
                .expectErrorSatisfies(error -> {
                    StatusRuntimeException sre = (StatusRuntimeException) error;
                    assertThat(sre.getStatus().getCode()).isEqualTo(Status.Code.UNAUTHENTICATED);
                    assertThat(sre.getStatus().getDescription()).isEqualTo("内部令牌缺失或无效");
                })
                .verify();
            List<SpanData> serverSpans = exporter.getFinishedSpanItems()
                .stream().filter(span -> span.getKind() == SpanKind.SERVER).toList();
            assertThat(serverSpans).hasSize(1);
            assertThat(serverSpans.get(0).getStatus().getStatusCode()).isEqualTo(StatusCode.ERROR);
            assertThat(serverSpans.get(0).getAttributes()
                .get(AttributeKey.longKey("rpc.grpc.status_code"))).isEqualTo(16L);
        } catch (Exception error) {
            throw new AssertionError("InProcess 测试执行失败", error);
        } finally {
            if (server != null) {
                server.shutdownNow();
            }
        }
    }

    @Test
    void inProcessMapsBusinessStatusCodesAndWritesL10AndL11() {
        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> handlers = defaultHandlers();
        handlers.put("/spring.article.ArticleInternalService/GetTotalViews",
            ctx -> Mono.error(new BusinessException(400, "参数错误")));
        handlers.put("/spring.article.ArticleInternalService/GetTotalArticles",
            ctx -> Mono.error(new BusinessException(404, "不存在")));
        handlers.put("/spring.article.ArticleInternalService/GetActiveAuthors",
            ctx -> Mono.error(new BusinessException(409, "冲突")));
        handlers.put("/spring.article.ArticleInternalService/GetAverageViews",
            ctx -> Mono.error(new BusinessException(503, "模型不可用")));
        handlers.put("/spring.article.ArticleInternalService/GetPublishedArticles",
            ctx -> Mono.error(new IllegalStateException("数据库异常")));

        SpringGrpcServerFactory factory = newFactory(List.of(() -> handlers), false);
        Server server = null;
        ManagedChannel channel = null;
        try {
            String serverName = "grpc-map-test-" + System.nanoTime();
            InProcessServerBuilder serverBuilder = InProcessServerBuilder.forName(serverName).directExecutor();
            for (ServerServiceDefinition definition : factory.buildServiceDefinitions()) {
                serverBuilder.addService(definition);
            }
            server = serverBuilder.build().start();
            channel = InProcessChannelBuilder.forName(serverName).directExecutor().build();
            managedToClose.add(channel);
            when(tokenUtil.validateInternalToken("good-token")).thenReturn(true);
            when(tokenUtil.extractUserId("good-token")).thenReturn(-1L);

            Metadata headers = new Metadata();
            headers.put(Metadata.Key.of("internal-token", Metadata.ASCII_STRING_MARSHALLER),
                "Bearer good-token");

            assertRpcError(channel, "/spring.article.ArticleInternalService/GetTotalViews", headers,
                Status.Code.INVALID_ARGUMENT, "[400] 参数错误");
            assertRpcError(channel, "/spring.article.ArticleInternalService/GetTotalArticles", headers,
                Status.Code.NOT_FOUND, "[404] 不存在");
            assertRpcError(channel, "/spring.article.ArticleInternalService/GetActiveAuthors", headers,
                Status.Code.ALREADY_EXISTS, "[409] 冲突");
            assertRpcError(channel, "/spring.article.ArticleInternalService/GetAverageViews", headers,
                Status.Code.UNAVAILABLE, "[503] 模型不可用");
            assertRpcError(channel, "/spring.article.ArticleInternalService/GetPublishedArticles", headers,
                Status.Code.INTERNAL, "[500] 数据库异常");
        } catch (Exception error) {
            throw new AssertionError("InProcess 映射测试失败", error);
        } finally {
            if (server != null) {
                server.shutdownNow();
            }
        }
    }

    private void assertRpcError(Channel channel, String rpcPath, Metadata headers,
        Status.Code code, String description) {
        StepVerifier.create(callUnary(channel, rpcPath, headers, "{}"))
            .expectErrorSatisfies(error -> {
                StatusRuntimeException sre = (StatusRuntimeException) error;
                assertThat(sre.getStatus().getCode()).isEqualTo(code);
                assertThat(sre.getStatus().getDescription()).isEqualTo(description);
            })
            .verify();
    }

    @Test
    void allSeventyTwoRealEndpointLambdasParseUnionPayloadAndInvokeControllers() {
        List<GrpcEndpointProvider> providers = realProvidersWithMonoAnswers();
        GrpcRpcInvoker invoker = new GrpcRpcInvoker(objectMapper,
            Validation.buildDefaultValidatorFactory().getValidator(),
            new GrpcProperties(new GrpcProperties.GrpcServer(true, 18081, false, 33554432),
                new GrpcProperties.GrpcClient(true, true, 3000L, true, 33554432)),
            registry, logger);

        ObjectNode unionRequest = unionJsonRequest();

        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> all = new LinkedHashMap<>();
        for (GrpcEndpointProvider provider : providers) {
            all.putAll(provider.endpoints());
        }
        assertThat(all).hasSize(69);

        try {
            for (Map.Entry<String, Function<GrpcRequestContext, Mono<JsonNode>>> entry : all.entrySet()) {
                String path = entry.getKey();
                DynamicMessage specificRequest = GrpcMessageConverter.toDynamicMessage(
                    registry.methodDescriptor(path).getInputType(), unionRequest);
                StepVerifier.create(invoker.invoke(path, specificRequest, entry.getValue(), null, "test", null))
                    .assertNext(response -> assertThat(response.getDescriptorForType())
                        .isEqualTo(registry.methodDescriptor(path).getOutputType()))
                    .verifyComplete();
            }
        } catch (Exception error) {
            throw new AssertionError("批量适配器验证失败", error);
        }
    }

    @Test
    void allSeventyTwoRealEndpointLambdasEncodeTypedResponseDataAndEmptyResponses() throws Exception {
        List<GrpcEndpointProvider> providers = realProvidersWithMonoAnswers();
        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> all = new LinkedHashMap<>();
        for (GrpcEndpointProvider provider : providers) {
            all.putAll(provider.endpoints());
        }
        GrpcRpcInvoker invoker = new GrpcRpcInvoker(objectMapper,
            Validation.buildDefaultValidatorFactory().getValidator(),
            new GrpcProperties(new GrpcProperties.GrpcServer(true, 18081, false, 33554432),
                new GrpcProperties.GrpcClient(true, true, 3000L, true, 33554432)),
            registry, logger);

        for (Map.Entry<String, Function<GrpcRequestContext, Mono<JsonNode>>> entry : all.entrySet()) {
            String path = entry.getKey();
            Descriptors.Descriptor outType = registry.methodDescriptor(path).getOutputType();
            Descriptors.FieldDescriptor dataField = outType.findFieldByName("data");
            DynamicMessage request = GrpcMessageConverter.toDynamicMessage(
                registry.methodDescriptor(path).getInputType(), unionJsonRequest());
            if (dataField == null) {
                StepVerifier.create(invoker.invoke(path, request, ctx -> ctx.data(
                    Mono.just(Result.success(Map.of("unused", 1)))), null, "test", null))
                    .assertNext(response -> assertThat(GrpcMessageConverter.toJsonNode(response).size()).isZero())
                    .verifyComplete();
                continue;
            }
            nextControllerData.set(sampleJavaValue(dataField, 0));
            StepVerifier.create(invoker.invoke(path, request, entry.getValue(), null, "test", null))
                .assertNext(response -> {
                    try {
                        DynamicMessage parsed = DynamicMessage.parseFrom(outType, response.toByteArray());
                        assertThat(parsed.getDescriptorForType()).isEqualTo(outType);
                        assertThat(GrpcMessageConverter.toJsonNode(parsed)).isNotNull();
                    } catch (Exception error) {
                        throw new AssertionError("响应解析失败", error);
                    }
                })
                .verifyComplete();
            nextControllerData.set(null);
        }
    }

    private ObjectNode unionJsonRequest() {
        Map<String, Object> params = new LinkedHashMap<>();
        params.put("id", 1L);
        params.put("user_id", 1L);
        params.put("userId", 1L);
        params.put("article_id", 2L);
        params.put("sub_category_id", 3L);
        params.put("after_id", 0L);
        params.put("limit", 10L);
        params.put("page", 1L);
        params.put("size", 10L);
        params.put("name", "alice");
        params.put("title", "t");
        params.put("resource", "user");
        params.put("updated_after", "2025-01-01 00:00:00");
        params.put("start_date", "2025-01-01T00:00:00");
        params.put("end_date", "2025-01-31T00:00:00");
        params.put("as_of", "2025-01-15");
        params.put("table", "user");

        String unionBody = "{"
            + "\"ids\":[1,2],\"author_ids\":[1],"
            + "\"name\":\"ai-user\",\"email\":\"a@b.com\",\"img\":\"x\",\"signature\":\"s\","
            + "\"github_id\":\"g1\",\"github_login\":\"octo\","
            + "\"user_id\":1,\"username\":\"alice\",\"ticket\":\"t1\","
            + "\"provider_user_id\":\"p1\","
            + "\"identity\":{\"provider_user_id\":\"p1\",\"provider_login\":\"octo\"},"
            + "\"comments\":[{\"user_id\":1,\"content\":\"hi\",\"star\":5}],"
            + "\"query\":\"SELECT 1\",\"params\":{},\"content\":\"c\",\"star\":5,\"article_id\":1}";
        try {
            ObjectNode root = (ObjectNode) objectMapper.valueToTree(params);
            root.set("body", objectMapper.readTree(unionBody));
            return root;
        } catch (Exception error) {
            throw new IllegalArgumentException("构造联合请求失败", error);
        }
    }

    private Object sampleJavaValue(Descriptors.FieldDescriptor field, int depth) {
        if (field.isMapField()) {
            Descriptors.FieldDescriptor valueField = field.getMessageType().findFieldByName("value");
            Map<String, Object> map = new LinkedHashMap<>();
            map.put("k1", sampleSingleValue(valueField, depth + 1));
            return map;
        }
        if (field.isRepeated()) {
            return Arrays.asList(sampleSingleValue(field, depth + 1), sampleSingleValue(field, depth + 1));
        }
        return sampleSingleValue(field, depth);
    }

    private Object sampleSingleValue(Descriptors.FieldDescriptor field, int depth) {
        if (field.getJavaType() == Descriptors.FieldDescriptor.JavaType.MESSAGE) {
            String fullName = field.getMessageType().getFullName();
            if ("google.protobuf.Value".equals(fullName)) {
                return Map.of("k", List.of(1L, "a", true));
            }
            if ("google.protobuf.ListValue".equals(fullName)) {
                return List.of(1L, "a", true, false);
            }
            if ("google.protobuf.Struct".equals(fullName)) {
                return Map.of("a", 1L, "b", List.of("x"));
            }
            if (depth >= 4) {
                return null;
            }
            Map<String, Object> obj = new LinkedHashMap<>();
            for (Descriptors.FieldDescriptor sub : field.getMessageType().getFields()) {
                Object sample = sampleJavaValue(sub, depth + 1);
                obj.put(sub.getJsonName(), sample == null ? "placeholder" : sample);
            }
            return obj;
        }
        return switch (field.getJavaType()) {
            case INT, LONG -> 42L;
            case FLOAT, DOUBLE -> 1.5d;
            case BOOLEAN -> true;
            case STRING -> "sample";
            default -> 1L;
        };
    }

    private List<GrpcEndpointProvider> realProviders() {
        return realProvidersWithMonoAnswers();
    }

    private <T> T mockMonoController(Class<T> type) {
        return mock(type, invocation -> {
            if (Mono.class.isAssignableFrom(invocation.getMethod().getReturnType())) {
                return Mono.just(Result.success(nextControllerData.get()));
            }
            return null;
        });
    }

    private List<GrpcEndpointProvider> realProvidersWithMonoAnswers() {
        return List.of(
            new UserRpcEndpointProvider(mockMonoController(UserController.class)),
            new ArticleRpcEndpointProvider(mockMonoController(ArticleController.class)),
            new CategoryRpcEndpointProvider(mockMonoController(CategoryController.class)),
            new CommunityRpcEndpointProvider(mockMonoController(CommentsController.class),
                mockMonoController(ArticleLikeController.class), mockMonoController(ArticleCollectController.class)),
            new SyncTaskRpcEndpointProvider(mockMonoController(FocusController.class),
                mockMonoController(OssReferenceController.class), mockMonoController(SqlToolsController.class),
                mockMonoController(WarehouseSyncController.class)));
    }

    private SpringGrpcServerFactory newFactory(List<GrpcEndpointProvider> providers, boolean accessLog) {
        GrpcProperties properties = new GrpcProperties(
            new GrpcProperties.GrpcServer(true, 18081, accessLog, 33554432),
            new GrpcProperties.GrpcClient(true, true, 3000L, true, 33554432));
        GrpcRpcInvoker invoker = new GrpcRpcInvoker(objectMapper,
            Validation.buildDefaultValidatorFactory().getValidator(), properties, registry, logger);
        return new SpringGrpcServerFactory(providers, registry, invoker,
            new GrpcOtelServerInterceptor(), new GrpcAuthServerInterceptor(tokenUtil, logger));
    }

    private Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> defaultHandlers() {
        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> map = new LinkedHashMap<>();
        for (String service : registry.springServiceNames()) {
            registry.serviceMethods(service)
                .forEach(method -> map.put("/" + service + "/" + method.getName(),
                    ctx -> Mono.just(NullNode.getInstance())));
        }
        return map;
    }

    private Mono<DynamicMessage> callUnary(Channel channel, String rpcPath, Metadata headers,
        String requestJson) {
        try {
            DynamicMessage request = GrpcMessageConverter.toDynamicMessage(
                registry.methodDescriptor(rpcPath).getInputType(), objectMapper.readTree(requestJson));
            Channel attached = ClientInterceptors.intercept(channel,
                MetadataUtils.newAttachHeadersInterceptor(headers));
            return Mono.create(sink -> {
                ClientCalls.asyncUnaryCall(
                    attached.newCall(registry.grpcMethod(rpcPath), CallOptions.DEFAULT), request,
                    new StreamObserver<>() {
                        @Override
                        public void onNext(DynamicMessage value) {
                            sink.success(value);
                        }

                        @Override
                        public void onError(Throwable error) {
                            sink.error(error);
                        }

                        @Override
                        public void onCompleted() {
                            // 成功响应在 onNext 已交付
                        }
                    });
            });
        } catch (Exception error) {
            throw new IllegalArgumentException("构造测试请求失败", error);
        }
    }

    private SpanSnapshot snapshot(ContextView context) {
        String traceId = Span.current().getSpanContext().getTraceId();
        Long userId = UserContext.getUserId(context);
        return new SpanSnapshot(traceId, userId);
    }

    private record SpanSnapshot(String traceId, Long userId) {
    }

    @Test
    void rejectsDuplicateEndpointRegistrationsAndBuildsServerWithCustomMaxSize() {
        GrpcEndpointProvider dup = () -> Map.of(GET_USER_RPC, ctx -> Mono.just(NullNode.getInstance()));
        GrpcProperties props = new GrpcProperties(
            new GrpcProperties.GrpcServer(true, 18081, true, 64 * 1024),
            new GrpcProperties.GrpcClient(true, true, 3000L, true, 64 * 1024));
        GrpcRpcInvoker invoker = new GrpcRpcInvoker(objectMapper,
            Validation.buildDefaultValidatorFactory().getValidator(), props, registry, logger);
        List<GrpcEndpointProvider> providers = new ArrayList<>(realProviders());
        providers.add(dup);
        assertThatThrownBy(() -> new SpringGrpcServerFactory(providers, registry, invoker,
            new GrpcOtelServerInterceptor(), new GrpcAuthServerInterceptor(tokenUtil, logger), props))
            .isInstanceOf(IllegalStateException.class)
            .hasMessageContaining("重复");

        SpringGrpcServerFactory factory = newFactory(providers.subList(0, providers.size() - 1), false);
        assertThat(factory.buildServer(0)).isNotNull();

        SpringGrpcServerFactory customFactory = new SpringGrpcServerFactory(realProviders(), registry,
            invoker, new GrpcOtelServerInterceptor(), new GrpcAuthServerInterceptor(tokenUtil, logger), props);
        Server built = customFactory.buildServer(0);
        assertThat(built).isNotNull();
        built.shutdownNow();
    }

    @Test
    void createCommentUsesValidatedBodyAndMissingProtoIdZeroRejectedBeforeController() throws Exception {
        CommentsController commentsController = mockMonoController(CommentsController.class);
        CommunityRpcEndpointProvider community = new CommunityRpcEndpointProvider(commentsController,
            mockMonoController(ArticleLikeController.class), mockMonoController(ArticleCollectController.class));
        GrpcRequestContext realCtx = new GrpcRequestContext(Map.of(),
            objectMapper.readTree("{\"content\":\"hi\",\"star\":5,\"article_id\":1}"), null,
            objectMapper, Validation.buildDefaultValidatorFactory().getValidator());
        GrpcRequestContext spyCtx = Mockito.spy(realCtx);
        Function<GrpcRequestContext, Mono<JsonNode>> createComment = community.endpoints()
            .get("/spring.comment.CommentInternalService/CreateComment");
        StepVerifier.create(createComment.apply(spyCtx)).expectNextCount(1).verifyComplete();
        verify(spyCtx).validatedBody(Comments.class);

        ArticleController articleController = mockMonoController(ArticleController.class);
        ArticleRpcEndpointProvider articleProvider = new ArticleRpcEndpointProvider(articleController);
        Function<GrpcRequestContext, Mono<JsonNode>> getById = articleProvider.endpoints()
            .get("/spring.article.ArticleInternalService/GetArticleById");
        GrpcRpcInvoker invoker = new GrpcRpcInvoker(objectMapper,
            Validation.buildDefaultValidatorFactory().getValidator(),
            new GrpcProperties(new GrpcProperties.GrpcServer(true, 18081, false, 33554432),
                new GrpcProperties.GrpcClient(true, true, 3000L, true, 33554432)),
            registry, logger);
        Descriptors.Descriptor inType = registry.methodDescriptor(
            "/spring.article.ArticleInternalService/GetArticleById").getInputType();
        DynamicMessage missingIdReq = GrpcMessageConverter.toDynamicMessage(inType,
            objectMapper.createObjectNode());

        StepVerifier.create(invoker.invoke(
            "/spring.article.ArticleInternalService/GetArticleById", missingIdReq, getById, null, "test", null))
            .expectErrorSatisfies(error -> {
                StatusRuntimeException sre = (StatusRuntimeException) error;
                assertThat(sre.getStatus().getCode()).isEqualTo(Status.Code.INVALID_ARGUMENT);
                assertThat(sre.getStatus().getDescription()).startsWith("[400] ");
            }).verify();
        verify(articleController, never()).getInternalArticleById(anyLong());

        DynamicMessage validReq = GrpcMessageConverter.toDynamicMessage(inType,
            objectMapper.createObjectNode().put("id", 42));
        StepVerifier.create(invoker.invoke(
            "/spring.article.ArticleInternalService/GetArticleById", validReq, getById, null, "test", null))
            .expectNextCount(1).verifyComplete();
        verify(articleController).getInternalArticleById(42L);

        // 分类 sub_category_id 缺省 0 同样返回 400，游标 after_id=0 不误伤
        CategoryController categoryController = mockMonoController(CategoryController.class);
        Function<GrpcRequestContext, Mono<JsonNode>> ref = new CategoryRpcEndpointProvider(categoryController)
            .endpoints().get("/spring.category.CategoryInternalService/GetCategoryReferenceBySubCategoryId");
        DynamicMessage refZero = GrpcMessageConverter.toDynamicMessage(registry.methodDescriptor(
            "/spring.category.CategoryInternalService/GetCategoryReferenceBySubCategoryId").getInputType(),
            objectMapper.createObjectNode());
        StepVerifier.create(invoker.invoke(
            "/spring.category.CategoryInternalService/GetCategoryReferenceBySubCategoryId", refZero,
            ref, null, "test", null)).expectError(StatusRuntimeException.class).verify();
        verify(categoryController, never()).getCategoryReferenceInternal(anyLong());
    }

    @Test
    void concurrentServerCallsOnElasticSchedulerDoNotCrossContaminateOtelContexts() throws Exception {
        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> handlers = defaultHandlers();
        List<String> observed = new CopyOnWriteArrayList<>();
        // 简化：直接在 map 阶段用 deferContextual 读取 OTel Context，验证跨线程后 Reactor Context 链路稳定
        handlers.put(GET_USER_RPC, ctx -> Mono.deferContextual(reactorCtx -> Mono
            .fromCallable(() -> {
                Context otel = reactorCtx.getOrDefault(
                    GrpcReactorContexts.OTEL_CONTEXT_KEY,
                    Context.root());
                String otelTrace = Span.fromContext(otel).getSpanContext().getTraceId();
                return otelTrace;
            })
            .publishOn(Schedulers.boundedElastic())
            .map(t -> {
                observed.add(t);
                return objectMapper.valueToTree(Map.of("id", 7));
            })));

        SpringGrpcServerFactory factory = newFactory(List.of(() -> handlers), false);
        String serverName = "grpc-concurrent-" + System.nanoTime();
        InProcessServerBuilder sb = InProcessServerBuilder.forName(serverName).directExecutor();
        for (ServerServiceDefinition definition : factory.buildServiceDefinitions()) {
            sb.addService(definition);
        }
        Server server = sb.build().start();
        ManagedChannel channel = InProcessChannelBuilder.forName(serverName).directExecutor().build();
        managedToClose.add(channel);
        try {
            when(tokenUtil.validateInternalToken("good-token")).thenReturn(true);
            Metadata h1 = new Metadata();
            h1.put(Metadata.Key.of("internal-token", Metadata.ASCII_STRING_MARSHALLER), "good-token");
            h1.put(Metadata.Key.of("traceparent", Metadata.ASCII_STRING_MARSHALLER),
                "00-11111111111111111111111111111111-2222222222222222-01");
            String otherTrace = "33333333333333333333333333333333";
            Metadata h2 = new Metadata();
            h2.put(Metadata.Key.of("internal-token", Metadata.ASCII_STRING_MARSHALLER), "good-token");
            h2.put(Metadata.Key.of("traceparent", Metadata.ASCII_STRING_MARSHALLER),
                "00-" + otherTrace + "-4444444444444444-01");

            StepVerifier.create(Flux.merge(
                callUnary(channel, GET_USER_RPC, h1, "{\"id\":7}"),
                callUnary(channel, GET_USER_RPC, h2, "{\"id\":7}"))).expectNextCount(2).verifyComplete();

            assertThat(observed).containsExactlyInAnyOrder("11111111111111111111111111111111",
                otherTrace);
            assertThat(Context.current()).isEqualTo(Context.root());
        } finally {
            server.shutdownNow();
        }
    }
}
