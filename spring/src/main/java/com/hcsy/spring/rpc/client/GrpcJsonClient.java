package com.hcsy.spring.rpc.client;

import java.time.Duration;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;
import java.util.function.LongSupplier;
import java.util.function.Supplier;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.cloud.client.ServiceInstance;
import org.springframework.cloud.client.discovery.DiscoveryClient;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.config.properties.GrpcProperties;
import com.hcsy.spring.observability.MetricsRecorder;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;
import com.hcsy.spring.rpc.GrpcPaths;
import com.hcsy.spring.rpc.GrpcReactorContexts;
import com.hcsy.spring.rpc.GrpcStatusMapper;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.NullNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.google.protobuf.DynamicMessage;
import io.grpc.CallOptions;
import io.grpc.Channel;
import io.grpc.ClientCall;
import io.grpc.Metadata;
import io.grpc.MethodDescriptor;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import io.opentelemetry.context.Context;
import io.opentelemetry.context.Scope;
import jakarta.annotation.PostConstruct;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;
import reactor.util.context.ContextView;

/**
 * 通用 gRPC JSON 客户端：Nacos grpc_port 寻址轮询与缓存、出站身份与 trace 透传、分级 HTTP 回退与指标日志
 */
@Component
public class GrpcJsonClient {

    private static final String GRPC_PORT_METADATA_KEY = "grpc_port";
    private static final long TARGET_CACHE_TTL_MILLIS = 5000L;
    private static final Metadata.Key<String> INTERNAL_TOKEN_KEY = Metadata.Key.of("internal-token",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> USER_ID_KEY = Metadata.Key.of("x-user-id",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> USERNAME_KEY = Metadata.Key.of("x-username",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> SESSION_ID_KEY = Metadata.Key.of("x-session-id",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> AUTHORIZATION_KEY = Metadata.Key.of("authorization",
        Metadata.ASCII_STRING_MARSHALLER);

    private final GrpcProperties grpcProperties;
    private final GrpcDescriptorRegistry registry;
    private final InternalTokenUtil internalTokenUtil;
    private final GrpcChannelFactory channelFactory;
    private final ObjectMapper objectMapper;
    private final SimpleLogger logger;
    private final ObjectProvider<DiscoveryClient> discoveryClientProvider;
    private final MetricsRecorder metricsRecorder;
    private final LongSupplier clockMillis;
    private final ConcurrentMap<String, AtomicInteger> roundRobinCounters = new ConcurrentHashMap<>();
    private final ConcurrentMap<String, CachedTargets> targetCache = new ConcurrentHashMap<>();
    private final ConcurrentMap<String, Object> targetLoadLocks = new ConcurrentHashMap<>();

    /** 初始化通用 gRPC JSON 客户端依赖与指标记录器 */
    @Autowired
    public GrpcJsonClient(GrpcProperties grpcProperties, GrpcDescriptorRegistry registry,
        InternalTokenUtil internalTokenUtil, GrpcChannelFactory channelFactory, ObjectMapper objectMapper,
        SimpleLogger logger, ObjectProvider<DiscoveryClient> discoveryClientProvider,
        MetricsRecorder metricsRecorder) {
        this(grpcProperties, registry, internalTokenUtil, channelFactory, objectMapper, logger,
            discoveryClientProvider, metricsRecorder, System::currentTimeMillis);
    }

    /** 使用独立默认指标注册表构造客户端，兼容不关注指标的旧测试调用方式 */
    public GrpcJsonClient(GrpcProperties grpcProperties, GrpcDescriptorRegistry registry,
        InternalTokenUtil internalTokenUtil, GrpcChannelFactory channelFactory, ObjectMapper objectMapper,
        SimpleLogger logger, ObjectProvider<DiscoveryClient> discoveryClientProvider) {
        this(grpcProperties, registry, internalTokenUtil, channelFactory, objectMapper, logger,
            discoveryClientProvider, new MetricsRecorder(new SimpleMeterRegistry()));
    }

    /** 使用可注入时钟构造客户端，便于验证目标缓存 TTL 行为 */
    public GrpcJsonClient(GrpcProperties grpcProperties, GrpcDescriptorRegistry registry,
        InternalTokenUtil internalTokenUtil, GrpcChannelFactory channelFactory, ObjectMapper objectMapper,
        SimpleLogger logger, ObjectProvider<DiscoveryClient> discoveryClientProvider,
        MetricsRecorder metricsRecorder, LongSupplier clockMillis) {
        this.grpcProperties = grpcProperties;
        this.registry = registry;
        this.internalTokenUtil = internalTokenUtil;
        this.channelFactory = channelFactory;
        this.objectMapper = objectMapper;
        this.logger = logger;
        this.discoveryClientProvider = discoveryClientProvider;
        this.metricsRecorder = metricsRecorder;
        this.clockMillis = clockMillis != null ? clockMillis : System::currentTimeMillis;
    }

    /** 启动装配时打印一次 L4 客户端协议开关配置日志 */
    @PostConstruct
    public void logConfiguration() {
        GrpcProperties.GrpcClient client = grpcProperties.client();
        logger.info("[gRPC] client config downstream=fastapi,nestjs enabled=" + client.enabled()
            + " fallbackHttp=" + client.fallbackHttp() + " accessLog=" + client.accessLog()
            + " timeoutMs=" + client.timeout());
    }

    /**
     * 优先通过强类型 gRPC 调用并将响应 data 字段转为 JsonNode，按幂等与寻址安全规则决定是否回退 HTTP
     */
    public <T> Mono<T> call(String serviceName, String fullMethodPath, Object params, Object body,
        boolean idempotent, String fallbackHttpPath, Function<JsonNode, T> resultMapper,
        Supplier<Mono<T>> httpFallbackSupplier) {
        return Mono.deferContextual(context -> {
            GrpcProperties.GrpcClient client = grpcProperties.client();
            if (!client.enabled()) {
                return httpFallbackSupplier.get();
            }
            String rpcPath = GrpcPaths.normalize(fullMethodPath);
            long discoveryStartedAt = System.nanoTime();
            return Mono.fromCallable(() -> resolveTargets(serviceName))
                .subscribeOn(Schedulers.boundedElastic())
                .flatMap(targets -> executeAttemptWithDiscovery(serviceName, rpcPath, targets,
                    params, body, idempotent, fallbackHttpPath, resultMapper, httpFallbackSupplier,
                    context, discoveryStartedAt));
        });
    }

    /** 解析目标服务所有带合法 grpc_port 元数据的健康实例地址，带 5 秒本地缓存与按服务单飞加载避免 TTL 到期并发击穿 Nacos */
    public List<String> resolveTargets(String serviceName) {
        long now = clockMillis.getAsLong();
        CachedTargets cached = targetCache.get(serviceName);
        if (cached != null && now < cached.expiresAtMillis) {
            return cached.targets;
        }
        Object loadLock = targetLoadLocks.computeIfAbsent(serviceName, ignored -> new Object());
        synchronized (loadLock) {
            now = clockMillis.getAsLong();
            cached = targetCache.get(serviceName);
            if (cached != null && now < cached.expiresAtMillis) {
                return cached.targets;
            }
            List<String> loaded = loadTargets(serviceName);
            targetCache.put(serviceName, new CachedTargets(loaded, now + TARGET_CACHE_TTL_MILLIS));
            return loaded;
        }
    }

    /** 按服务名计数器轮询选择一个可用 target */
    private String chooseTarget(String serviceName, List<String> targets) {
        AtomicInteger counter = roundRobinCounters.computeIfAbsent(serviceName, key -> new AtomicInteger());
        int index = Math.floorMod(counter.getAndIncrement(), targets.size());
        return targets.get(index);
    }

    /** 从 Nacos DiscoveryClient 读取并过滤带健康 grpc_port 的实例地址 */
    private List<String> loadTargets(String serviceName) {
        DiscoveryClient discoveryClient = discoveryClientProvider.getIfAvailable();
        if (discoveryClient == null) {
            return List.of();
        }
        List<ServiceInstance> instances;
        try {
            instances = discoveryClient.getInstances(serviceName);
        } catch (RuntimeException error) {
            return List.of();
        }
        if (instances == null || instances.isEmpty()) {
            return List.of();
        }
        Set<String> targets = new LinkedHashSet<>();
        for (ServiceInstance instance : instances) {
            if (instance == null || instance.getHost() == null || instance.getHost().isBlank()) {
                continue;
            }
            Map<String, String> metadata = instance.getMetadata();
            if (metadata == null || "false".equalsIgnoreCase(metadata.get("healthy"))
                || "false".equalsIgnoreCase(metadata.get("enabled"))) {
                continue;
            }
            Integer port = parsePort(metadata.get(GRPC_PORT_METADATA_KEY));
            if (port == null) {
                continue;
            }
            String host = instance.getHost();
            String formattedHost = host.indexOf(':') >= 0 && !host.startsWith("[") ? "[" + host + "]" : host;
            targets.add(formattedHost + ":" + port);
        }
        return List.copyOf(targets);
    }

    /** 处理寻址结果：空目标属于未发出请求，非幂等写在 fallbackHttp 开启时也允许回退 HTTP */
    private <T> Mono<T> executeAttemptWithDiscovery(String serviceName, String rpcPath,
        List<String> targets, Object params, Object body, boolean idempotent, String fallbackHttpPath,
        Function<JsonNode, T> resultMapper, Supplier<Mono<T>> httpFallbackSupplier,
        ContextView context, long discoveryStartedAt) {
        GrpcProperties.GrpcClient client = grpcProperties.client();
        boolean canFallbackTransient = idempotent && client.fallbackHttp();
        boolean canFallbackDiscovery = client.fallbackHttp();
        if (targets.isEmpty()) {
            String codeLabel = Status.Code.UNAVAILABLE.name().toLowerCase(Locale.ROOT);
            metricsRecorder.recordGrpcClientCall(serviceName, rpcPath, codeLabel,
                Defaults.METRIC_STATUS_FAILURE, System.nanoTime() - discoveryStartedAt);
            logger.warning("[gRPC] client discovery failed rpcPath=" + rpcPath
                + " serviceName=" + serviceName
                + " reason=discovery_not_found detail=no_healthy_grpc_port_instance target=none action="
                + (canFallbackDiscovery ? "fallback_http" : "error_503"));
            if (canFallbackDiscovery) {
                metricsRecorder.recordGrpcFallback(serviceName, rpcPath);
                return fallbackToHttp(rpcPath, "none", "UNAVAILABLE",
                    "discovery_not_found", "无可用 grpc_port 实例", fallbackHttpPath,
                    httpFallbackSupplier, discoveryStartedAt);
            }
            return Mono.error(new BusinessException(HttpCode.SERVICE_UNAVAILABLE,
                "未找到可用的 " + serviceName + " gRPC 实例"));
        }

        String target = chooseTarget(serviceName, targets);
        Context otelParent = GrpcReactorContexts.otelContext(context);
        long attemptStartedAt = System.nanoTime();
        return Mono.defer(() -> {
            MethodDescriptor<DynamicMessage, DynamicMessage> method = registry.grpcMethod(rpcPath);
            DynamicMessage request = buildRequest(rpcPath, params, body);
            Metadata metadata = buildMetadata(context);
            return executeGrpc(channelFactory.getChannel(target), method, request, metadata,
                client.timeout(), otelParent);
        })
            .map(this::extractDataNode)
            .flatMap(dataNode -> Mono.fromCallable(() -> applyMapper(resultMapper, dataNode))
                .doOnSuccess(mapped -> {
                    metricsRecorder.recordGrpcClientCall(serviceName, rpcPath, "ok",
                        Defaults.METRIC_STATUS_SUCCESS, System.nanoTime() - attemptStartedAt);
                    logSuccess(rpcPath, target, attemptStartedAt, dataNode, client.accessLog());
                }))
            .onErrorResume(error -> handleGrpcFailure(error, serviceName, rpcPath, target,
                canFallbackTransient, fallbackHttpPath, httpFallbackSupplier, attemptStartedAt));
    }

    /** 解析并校验 1 到 65535 范围内的端口号 */
    private Integer parsePort(String text) {
        if (text == null || text.isBlank()) {
            return null;
        }
        try {
            int port = Integer.parseInt(text.trim());
            return port >= 1 && port <= 65535 ? port : null;
        } catch (NumberFormatException error) {
            return null;
        }
    }

    /** 从 Reactor Context 构造出站 internal-token 与用户上下文 metadata，清洗非 ASCII 避免乱码或异常 */
    private Metadata buildMetadata(ContextView context) {
        Long userId = UserContext.getUserId(context);
        long tokenUserId = userId != null && userId > 0 ? userId : -1L;
        String jwt = internalTokenUtil.generateInternalToken(tokenUserId, Defaults.SPRING_SERVICE_NAME);
        Metadata metadata = new Metadata();
        metadata.put(INTERNAL_TOKEN_KEY, Defaults.BEARER_PREFIX + jwt);
        if (userId != null) {
            metadata.put(USER_ID_KEY, String.valueOf(userId));
        }
        putAsciiMetadata(metadata, USERNAME_KEY, UserContext.getUsername(context), true);
        putAsciiMetadata(metadata, SESSION_ID_KEY, UserContext.getSessionId(context), true);
        String accessToken = UserContext.getToken(context);
        if (accessToken != null && !accessToken.isBlank()) {
            String cleanToken = printableAscii(accessToken);
            if (!cleanToken.isEmpty()) {
                String authorization = cleanToken.startsWith(Defaults.BEARER_PREFIX)
                    ? cleanToken
                    : Defaults.BEARER_PREFIX + cleanToken;
                metadata.put(AUTHORIZATION_KEY, authorization);
            } else {
                logger.debug("[gRPC] skip empty printable authorization metadata");
            }
        }
        return metadata;
    }

    /** 写入可打印 ASCII metadata；dropOnNonAscii 为真时含非可打印字符的原值直接丢弃并记 debug 日志 */
    private void putAsciiMetadata(Metadata metadata, Metadata.Key<String> key, String value,
        boolean dropOnNonAscii) {
        if (value == null || value.isBlank()) {
            return;
        }
        boolean hasNonPrintableAscii = value.chars().anyMatch(ch -> ch < 0x20 || ch > 0x7E);
        String clean = printableAscii(value);
        if (clean.isEmpty() || (dropOnNonAscii && hasNonPrintableAscii)) {
            logger.debug("[gRPC] drop non-ascii metadata key=" + key.name());
            return;
        }
        metadata.put(key, clean);
    }

    /** 仅保留 0x20 到 0x7E 的可打印 ASCII 字符 */
    private String printableAscii(String value) {
        StringBuilder builder = new StringBuilder(value.length());
        for (int index = 0; index < value.length(); index++) {
            char ch = value.charAt(index);
            if (ch >= 0x20 && ch <= 0x7E) {
                builder.append(ch);
            }
        }
        return builder.toString();
    }

    /** 在显式 OTel 父上下文 Scope 内发起并驱动一次 gRPC 调用，退出后立即恢复线程原上下文 */
    private Mono<DynamicMessage> executeGrpc(Channel channel,
        MethodDescriptor<DynamicMessage, DynamicMessage> method, DynamicMessage request,
        Metadata metadata, long timeoutMs, Context otelParent) {
        return Mono.create(sink -> {
            CallOptions callOptions = CallOptions.DEFAULT.withDeadlineAfter(timeoutMs, TimeUnit.MILLISECONDS);
            AtomicBoolean finished = new AtomicBoolean(false);
            AtomicReference<DynamicMessage> responseRef = new AtomicReference<>();
            try (Scope ignored = (otelParent != null ? otelParent : Context.current()).makeCurrent()) {
                ClientCall<DynamicMessage, DynamicMessage> call = channel.newCall(method, callOptions);
                sink.onCancel(() -> {
                    if (finished.compareAndSet(false, true)) {
                        call.cancel("reactor cancelled", null);
                    }
                });
                try {
                    call.start(new ClientCall.Listener<>() {
                        @Override
                        public void onMessage(DynamicMessage value) {
                            responseRef.set(value);
                        }

                        @Override
                        public void onClose(Status status, Metadata trailers) {
                            if (!finished.compareAndSet(false, true)) {
                                return;
                            }
                            if (!status.isOk()) {
                                sink.error(new StatusRuntimeException(status, trailers));
                                return;
                            }
                            DynamicMessage response = responseRef.get();
                            if (response != null) {
                                sink.success(response);
                            } else {
                                sink.error(Status.INTERNAL.withDescription("gRPC 响应为空").asRuntimeException());
                            }
                        }
                    }, metadata);
                    call.request(1);
                    call.sendMessage(request);
                    call.halfClose();
                } catch (RuntimeException error) {
                    if (finished.compareAndSet(false, true)) {
                        sink.error(error);
                    }
                }
            }
        });
    }

    /** 按 accessLog 开关输出 L5 客户端成功访问日志（在 mapper 转换成功后调用） */
    private void logSuccess(String rpcPath, String target, long startedAt, JsonNode dataNode, boolean accessLog) {
        if (!accessLog) {
            return;
        }
        long durationMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();
        logger.info("[gRPC] client path=" + rpcPath + " target=" + target
            + " duration=" + durationMs + "ms status=OK items=" + countItems(dataNode));
    }

    /** 按请求描述符将顶层参数对象与 body 对象编码为强类型 DynamicMessage */
    private DynamicMessage buildRequest(String rpcPath, Object params, Object body) {
        ObjectNode node = objectMapper.createObjectNode();
        if (params != null) {
            JsonNode paramsNode = objectMapper.valueToTree(params);
            if (paramsNode != null && paramsNode.isObject()) {
                paramsNode.properties().forEach(entry -> node.set(entry.getKey(), entry.getValue()));
            }
        }
        if (body != null) {
            node.set("body", objectMapper.valueToTree(body));
        }
        return GrpcMessageConverter.toDynamicMessage(registry.methodDescriptor(rpcPath).getInputType(), node);
    }

    /** 将响应 DynamicMessage 转为 JSON 树并提取 data 字段（无 data 字段或未设置时返回 NullNode） */
    private JsonNode extractDataNode(DynamicMessage response) {
        JsonNode root = GrpcMessageConverter.toJsonNode(response);
        JsonNode data = root.get("data");
        return data == null ? NullNode.getInstance() : data;
    }

    /** 记录失败指标并处理回退或异常映射：非幂等写绝不因 UNAVAILABLE/DEADLINE_EXCEEDED 回退 */
    private <T> Mono<T> handleGrpcFailure(Throwable error, String serviceName, String rpcPath,
        String target, boolean canFallbackTransient, String fallbackHttpPath,
        Supplier<Mono<T>> httpFallbackSupplier, long startedAt) {
        StatusRuntimeException statusError = error instanceof StatusRuntimeException sre ? sre : null;
        Status status = statusError != null
            ? statusError.getStatus()
            : GrpcStatusMapper.fromThrowable(error).getStatus();
        Status.Code code = status.getCode();
        String codeLabel = code.name().toLowerCase(Locale.ROOT);
        boolean transientFailure = code == Status.Code.UNAVAILABLE || code == Status.Code.DEADLINE_EXCEEDED
            || code == Status.Code.RESOURCE_EXHAUSTED;
        boolean willFallback = statusError != null && canFallbackTransient && transientFailure;
        metricsRecorder.recordGrpcClientCall(serviceName, rpcPath, codeLabel,
            Defaults.METRIC_STATUS_FAILURE, System.nanoTime() - startedAt);

        long durationMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();
        String reason = abbreviate(status.getDescription() != null
            ? status.getDescription()
            : (statusError != null ? statusError.getMessage() : error.getMessage()));
        String summary = "[gRPC] client failed rpcPath=" + rpcPath + " target=" + target
            + " code=" + code.name() + " reason=" + reason + " duration=" + durationMs
            + "ms willFallback=" + willFallback;
        if (willFallback || transientFailure) {
            logger.warning(summary);
        } else {
            logger.error(summary);
        }

        if (willFallback) {
            metricsRecorder.recordGrpcFallback(serviceName, rpcPath);
            return fallbackToHttp(rpcPath, target, code.name(), codeLabel,
                reason, fallbackHttpPath, httpFallbackSupplier, startedAt);
        }
        if (statusError != null) {
            return Mono.error(new BusinessException(GrpcStatusMapper.toHttpStatus(statusError),
                GrpcStatusMapper.extractMessage(statusError)));
        }
        return Mono.error(error);
    }

    private <T> Mono<T> fallbackToHttp(String rpcPath, String target, String grpcCode,
        String trigger, String reason, String fallbackHttpPath, Supplier<Mono<T>> httpFallbackSupplier,
        long startedAt) {
        logger.warning("[gRPC] client fallback http trigger rpcPath=" + rpcPath + " target=" + target
            + " code=" + grpcCode + " trigger=" + trigger + " reason=" + abbreviate(reason)
            + " fallbackPath=" + fallbackHttpPath);
        return Mono.defer(httpFallbackSupplier)
            .doOnSuccess(ignored -> {
                long totalMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();
                logger.warning("[gRPC] client fallback http result rpcPath=" + rpcPath + " target=" + target
                    + " code=" + grpcCode + " fallbackPath=" + fallbackHttpPath
                    + " result=success totalDuration=" + totalMs + "ms");
            })
            .doOnError(error -> {
                long totalMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();
                logger.error("[gRPC] client fallback http result rpcPath=" + rpcPath + " target=" + target
                    + " code=" + grpcCode + " fallbackPath=" + fallbackHttpPath
                    + " result=error totalDuration=" + totalMs + "ms reason="
                    + abbreviate(error.getMessage()));
            });
    }

    /** 调用结果映射函数并将非业务异常映射为 503 BusinessException */
    private <T> T applyMapper(Function<JsonNode, T> mapper, JsonNode dataNode) {
        try {
            return mapper.apply(dataNode);
        } catch (BusinessException error) {
            throw error;
        } catch (Exception error) {
            throw new BusinessException(HttpCode.SERVICE_UNAVAILABLE, "gRPC 响应 data 解析失败", error);
        }
    }

    /** 压缩错误摘要为单行并限制长度避免日志膨胀 */
    private String abbreviate(String text) {
        if (text == null) {
            return "";
        }
        String singleLine = text.replace('\n', ' ').trim();
        return singleLine.length() <= 200 ? singleLine : singleLine.substring(0, 200);
    }

    /** 估算响应 data 条目数用于日志摘要而不打印内容本身 */
    private int countItems(JsonNode node) {
        if (node == null || node.isNull()) {
            return 0;
        }
        return node.isArray() ? node.size() : 1;
    }

    /** 缓存的实例目标列表与过期时间戳 */
    private static final class CachedTargets {
        private final List<String> targets;
        private final long expiresAtMillis;

        private CachedTargets(List<String> targets, long expiresAtMillis) {
            this.targets = targets;
            this.expiresAtMillis = expiresAtMillis;
        }
    }
}
