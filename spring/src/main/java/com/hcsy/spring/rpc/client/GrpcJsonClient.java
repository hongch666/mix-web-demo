package com.hcsy.spring.rpc.client;

import java.time.Duration;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Function;
import java.util.function.Supplier;

import org.springframework.beans.factory.ObjectProvider;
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
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;
import com.hcsy.spring.rpc.GrpcPaths;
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
import jakarta.annotation.PostConstruct;
import reactor.core.publisher.Mono;
import reactor.util.context.ContextView;

/**
 * 通用 gRPC JSON 客户端：Nacos grpc_port 寻址轮询、出站身份与 trace 透传、只读瞬时失败 HTTP 回退与分级日志
 */
@Component
public class GrpcJsonClient {

    private static final String GRPC_PORT_METADATA_KEY = "grpc_port";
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
    private final ConcurrentMap<String, AtomicInteger> roundRobinCounters = new ConcurrentHashMap<>();

    /** 初始化通用 gRPC JSON 客户端依赖 */
    public GrpcJsonClient(GrpcProperties grpcProperties, GrpcDescriptorRegistry registry,
        InternalTokenUtil internalTokenUtil, GrpcChannelFactory channelFactory, ObjectMapper objectMapper,
        SimpleLogger logger, ObjectProvider<DiscoveryClient> discoveryClientProvider) {
        this.grpcProperties = grpcProperties;
        this.registry = registry;
        this.internalTokenUtil = internalTokenUtil;
        this.channelFactory = channelFactory;
        this.objectMapper = objectMapper;
        this.logger = logger;
        this.discoveryClientProvider = discoveryClientProvider;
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
     * 优先通过强类型 gRPC 调用并将响应 data 字段转为 JsonNode，按只读幂等与瞬时故障规则决定是否回退 HTTP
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
            long startedAt = System.nanoTime();
            List<String> targets = resolveTargets(serviceName);
            boolean canFallback = idempotent && client.fallbackHttp();
            if (targets.isEmpty()) {
                logger.warning("[gRPC] client discovery failed rpcPath=" + rpcPath
                    + " serviceName=" + serviceName + " reason=no_healthy_grpc_port_instance target=none action="
                    + (canFallback ? "fallback_http" : "error_503"));
                if (canFallback) {
                    return fallbackToHttp(rpcPath, "none", "UNAVAILABLE",
                        "无可用 grpc_port 实例", fallbackHttpPath, httpFallbackSupplier, startedAt);
                }
                return Mono.error(new BusinessException(HttpCode.SERVICE_UNAVAILABLE,
                    "未找到可用的 " + serviceName + " gRPC 实例"));
            }

            String target = chooseTarget(serviceName, targets);
            MethodDescriptor<DynamicMessage, DynamicMessage> method = registry.grpcMethod(rpcPath);
            DynamicMessage request = buildRequest(rpcPath, params, body);
            Metadata metadata = buildMetadata(context);

            return executeGrpc(channelFactory.getChannel(target), method, request, metadata, client.timeout())
                .map(this::extractDataNode)
                .doOnNext(dataNode -> logSuccess(rpcPath, target, startedAt, dataNode, client.accessLog()))
                .map(json -> applyMapper(resultMapper, json))
                .onErrorResume(error -> {
                    if (!(error instanceof StatusRuntimeException statusError)) {
                        return Mono.error(error);
                    }
                    return handleGrpcError(statusError, rpcPath, target, canFallback, fallbackHttpPath,
                        httpFallbackSupplier, startedAt);
                });
        });
    }

    /** 解析目标服务所有带合法 grpc_port 元数据的健康实例地址并去重 */
    public List<String> resolveTargets(String serviceName) {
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

    /** 按服务名计数器轮询选择一个可用 target */
    private String chooseTarget(String serviceName, List<String> targets) {
        AtomicInteger counter = roundRobinCounters.computeIfAbsent(serviceName, key -> new AtomicInteger());
        int index = Math.floorMod(counter.getAndIncrement(), targets.size());
        return targets.get(index);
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

    /** 从 Reactor Context 构造出站 internal-token 与用户上下文 metadata */
    private Metadata buildMetadata(ContextView context) {
        Long userId = UserContext.getUserId(context);
        long tokenUserId = userId != null && userId > 0 ? userId : -1L;
        String jwt = internalTokenUtil.generateInternalToken(tokenUserId, Defaults.SPRING_SERVICE_NAME);
        Metadata metadata = new Metadata();
        metadata.put(INTERNAL_TOKEN_KEY, Defaults.BEARER_PREFIX + jwt);
        if (userId != null) {
            metadata.put(USER_ID_KEY, String.valueOf(userId));
        }
        putIfNonBlank(metadata, USERNAME_KEY, UserContext.getUsername(context));
        putIfNonBlank(metadata, SESSION_ID_KEY, UserContext.getSessionId(context));
        String accessToken = UserContext.getToken(context);
        if (accessToken != null && !accessToken.isBlank()) {
            String authorization = accessToken.startsWith(Defaults.BEARER_PREFIX)
                ? accessToken
                : Defaults.BEARER_PREFIX + accessToken;
            metadata.put(AUTHORIZATION_KEY, authorization);
        }
        return metadata;
    }

    /** 值非空白时写入 metadata */
    private void putIfNonBlank(Metadata metadata, Metadata.Key<String> key, String value) {
        if (value != null && !value.isBlank()) {
            metadata.put(key, value);
        }
    }

    private Mono<DynamicMessage> executeGrpc(
        Channel channel,
        MethodDescriptor<DynamicMessage, DynamicMessage> method,
        DynamicMessage request,
        Metadata metadata,
        long timeoutMs) {
        return Mono.create(sink -> {
            CallOptions callOptions = CallOptions.DEFAULT.withDeadlineAfter(timeoutMs, TimeUnit.MILLISECONDS);
            ClientCall<DynamicMessage, DynamicMessage> call = channel.newCall(method, callOptions);
            AtomicBoolean finished = new AtomicBoolean(false);
            AtomicReference<DynamicMessage> responseRef = new AtomicReference<>();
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
        });
    }

    /** 按 accessLog 开关输出 L5 客户端成功访问日志 */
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

    private <T> Mono<T> handleGrpcError(StatusRuntimeException error, String rpcPath, String target,
        boolean canFallback, String fallbackHttpPath, Supplier<Mono<T>> httpFallbackSupplier, long startedAt) {
        Status.Code code = error.getStatus().getCode();
        boolean transientFailure = code == Status.Code.UNAVAILABLE || code == Status.Code.DEADLINE_EXCEEDED;
        boolean willFallback = canFallback && transientFailure;
        long durationMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();
        String reason = abbreviate(error.getStatus().getDescription() != null
            ? error.getStatus().getDescription()
            : error.getMessage());
        String summary = "[gRPC] client failed rpcPath=" + rpcPath + " target=" + target
            + " code=" + code.name() + " reason=" + reason + " duration=" + durationMs
            + "ms willFallback=" + willFallback;
        if (willFallback || transientFailure) {
            logger.warning(summary);
        } else {
            logger.error(summary);
        }

        if (willFallback) {
            return fallbackToHttp(rpcPath, target, code.name(), reason, fallbackHttpPath,
                httpFallbackSupplier, startedAt);
        }
        return Mono.error(new BusinessException(GrpcStatusMapper.toHttpStatus(error),
            GrpcStatusMapper.extractMessage(error)));
    }

    private <T> Mono<T> fallbackToHttp(String rpcPath, String target, String grpcCode, String reason,
        String fallbackHttpPath, Supplier<Mono<T>> httpFallbackSupplier, long startedAt) {
        logger.warning("[gRPC] client fallback http trigger rpcPath=" + rpcPath + " target=" + target
            + " code=" + grpcCode + " reason=" + abbreviate(reason) + " fallbackPath=" + fallbackHttpPath);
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
}
