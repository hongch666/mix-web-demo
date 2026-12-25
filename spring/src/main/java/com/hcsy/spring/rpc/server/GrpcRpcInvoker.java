package com.hcsy.spring.rpc.server;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.function.Function;

import org.reactivestreams.Publisher;
import org.reactivestreams.Subscription;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.config.properties.GrpcProperties;
import com.hcsy.spring.observability.MetricsRecorder;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;
import com.hcsy.spring.rpc.GrpcReactorContexts;
import com.hcsy.spring.rpc.GrpcStatusMapper;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.databind.node.NullNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.google.protobuf.Descriptors;
import com.google.protobuf.DynamicMessage;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.context.Scope;
import jakarta.validation.Validator;
import reactor.core.CoreSubscriber;
import reactor.core.publisher.Mono;
import reactor.util.context.Context;

/**
 * 统一执行单个 gRPC RPC 的业务适配 Mono，处理参数解析、Reactor 身份与 OTel 上下文、gRPC 指标、状态码与访问日志
 */
@Component
public class GrpcRpcInvoker {

    private static final String[] WRITE_PREFIXES = {
        "Create",
        "Update",
        "Replace",
        "Bind",
        "FindOrCreate",
        "Exchange",
        "Trigger",
        "Delete"
    };

    private final ObjectMapper objectMapper;
    private final Validator validator;
    private final GrpcProperties grpcProperties;
    private final GrpcDescriptorRegistry registry;
    private final SimpleLogger logger;
    private final MetricsRecorder metricsRecorder;

    /** 注入适配执行所需的序列化、校验、配置、注册表、日志与指标组件 */
    @Autowired
    public GrpcRpcInvoker(ObjectMapper objectMapper, Validator validator, GrpcProperties grpcProperties,
        GrpcDescriptorRegistry registry, SimpleLogger logger, MetricsRecorder metricsRecorder) {
        this.objectMapper = objectMapper;
        this.validator = validator;
        this.grpcProperties = grpcProperties;
        this.registry = registry;
        this.logger = logger;
        this.metricsRecorder = metricsRecorder;
    }

    /** 使用默认内存指标注册表构造 Invoker，兼容不校验指标的单元测试 */
    public GrpcRpcInvoker(ObjectMapper objectMapper, Validator validator, GrpcProperties grpcProperties,
        GrpcDescriptorRegistry registry, SimpleLogger logger) {
        this(objectMapper, validator, grpcProperties, registry, logger,
            new MetricsRecorder(new SimpleMeterRegistry()));
    }

    /** 执行适配 handler 并输出强类型 DynamicMessage 响应，所有业务与参数异常按契约映射为 StatusRuntimeException */
    public Mono<DynamicMessage> invoke(String rpcPath, DynamicMessage request,
        Function<GrpcRequestContext, Mono<JsonNode>> handler, GrpcIdentity identity, String peer, Span span) {
        long startedAt = System.nanoTime();
        String effectivePeer = peer == null || peer.isBlank() ? GrpcCallContexts.peer() : peer;

        Mono<JsonNode> businessMono = Mono.defer(() -> {
            JsonNode requestTree = GrpcMessageConverter.toJsonNode(request);
            Map<String, Object> params = new LinkedHashMap<>();
            JsonNode bodyNode = null;
            if (requestTree.isObject()) {
                for (Map.Entry<String, JsonNode> entry : requestTree.properties()) {
                    if ("body".equals(entry.getKey())) {
                        bodyNode = entry.getValue();
                    } else if (entry.getValue() != null && !entry.getValue().isNull()) {
                        params.put(entry.getKey(), objectMapper.convertValue(entry.getValue(), Object.class));
                    }
                }
            }
            GrpcRequestContext context = new GrpcRequestContext(params, bodyNode, identity, objectMapper, validator);
            return handler.apply(context);
        });
        if (identity != null) {
            businessMono = businessMono.contextWrite(ctx -> UserContext.writeContext(ctx,
                identity.userId(), identity.username(), identity.sessionId(), identity.token(),
                identity.internalToken()));
        }
        if (span != null && span.getSpanContext().isValid()) {
            businessMono = wrapSpanScope(businessMono, span);
        }

        return businessMono
            .doOnSubscribe(subscription -> logWriteStart(rpcPath, identity))
            .map(dataNode -> {
                DynamicMessage response = buildResponse(rpcPath, dataNode);
                logSuccess(rpcPath, effectivePeer, startedAt, dataNode);
                metricsRecorder.recordGrpcServerCall(rpcPath, "ok", System.nanoTime() - startedAt);
                return response;
            })
            .onErrorMap(error -> mapAndLog(rpcPath, effectivePeer, startedAt, error))
            .contextWrite(ctx -> {
                Context next = ctx.put(GrpcReactorContexts.GRPC_CALL_KEY, Boolean.TRUE);
                if (span != null && span.getSpanContext().isValid()) {
                    next = next.put(GrpcReactorContexts.OTEL_CONTEXT_KEY,
                        GrpcReactorContexts.contextWithSpan(span));
                }
                return next;
            });
    }

    /** 按响应描述符构造含 data 字段或空消息的 DynamicMessage 响应 */
    private DynamicMessage buildResponse(String rpcPath, JsonNode dataNode) {
        Descriptors.Descriptor outputType = registry.methodDescriptor(rpcPath).getOutputType();
        Descriptors.FieldDescriptor dataField = outputType.findFieldByName("data");
        if (dataField == null) {
            return DynamicMessage.getDefaultInstance(outputType);
        }
        ObjectNode responseNode = JsonNodeFactory.instance.objectNode();
        responseNode.set(dataField.getJsonName(), dataNode == null ? NullNode.getInstance() : dataNode);
        return GrpcMessageConverter.toDynamicMessage(outputType, responseNode);
    }

    /** 对非幂等写入口在 accessLog 开启时打印 L13 摘要日志 */
    private void logWriteStart(String rpcPath, GrpcIdentity identity) {
        if (!grpcProperties.server().accessLog() || !isWriteRpc(rpcPath)) {
            return;
        }
        Long userId = identity == null ? null : identity.userId();
        logger.info("[gRPC] server write-start rpcPath=" + rpcPath + " userId=" + (userId == null ? "-" : userId));
    }

    /** 按 accessLog 开关输出 L9 服务端成功访问日志 */
    private void logSuccess(String rpcPath, String peer, long startedAt, JsonNode dataNode) {
        if (!grpcProperties.server().accessLog()) {
            return;
        }
        long durationMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();
        logger.info("[gRPC] server path=" + rpcPath + " peer=" + peer
            + " duration=" + durationMs + "ms code=OK items=" + countItems(dataNode));
    }

    /** 映射异常为 gRPC 状态异常、记录服务端失败指标并按 L10 或 L11 记录一次日志 */
    private StatusRuntimeException mapAndLog(String rpcPath, String peer, long startedAt, Throwable error) {
        StatusRuntimeException mapped = GrpcStatusMapper.fromThrowable(error);
        metricsRecorder.recordGrpcServerCall(rpcPath,
            mapped.getStatus().getCode().name().toLowerCase(Locale.ROOT), System.nanoTime() - startedAt);
        long durationMs = Duration.ofNanos(System.nanoTime() - startedAt).toMillis();
        String description = mapped.getStatus().getDescription() == null ? "" : mapped.getStatus().getDescription();
        String httpStatus = extractHttpStatus(description, mapped.getStatus().getCode().value());
        String businessMessage = description.startsWith("[") && description.indexOf(']') > 0
            ? description.substring(description.indexOf(']') + 1).trim()
            : description;
        String summary = "[gRPC] server failed rpcPath=" + rpcPath + " peer=" + peer
            + " code=" + mapped.getStatus().getCode().name() + " httpStatus=" + httpStatus
            + " message=" + businessMessage + " duration=" + durationMs + "ms";
        if (isExpectedClientError(mapped.getStatus().getCode())) {
            logger.warning(summary);
        } else if (!(error instanceof BusinessException)) {
            logger.error(summary + " exception=" + error.getClass().getSimpleName());
        } else {
            logger.error(summary);
        }
        return mapped;
    }

    /** 从详情方括号中提取原 HTTP 状态码，缺失时用回退码 */
    private String extractHttpStatus(String description, int fallbackCode) {
        if (description.startsWith("[") && description.indexOf(']') > 1) {
            return description.substring(1, description.indexOf(']'));
        }
        return String.valueOf(fallbackCode);
    }

    /** 判断 gRPC 状态码是否属于预期业务 4xx 类别 */
    private boolean isExpectedClientError(Status.Code code) {
        return switch (code) {
            case INVALID_ARGUMENT, UNAUTHENTICATED, PERMISSION_DENIED, NOT_FOUND, ALREADY_EXISTS,
                FAILED_PRECONDITION -> true;
            default -> false;
        };
    }

    /** 按 RPC 名前缀判断是否属于非幂等写接口 */
    private boolean isWriteRpc(String rpcPath) {
        String method = rpcPath.substring(rpcPath.lastIndexOf('/') + 1);
        for (String prefix : WRITE_PREFIXES) {
            if (method.startsWith(prefix)) {
                return true;
            }
        }
        return false;
    }

    /** 统计返回数组长度或标量条数用于日志摘要 */
    private int countItems(JsonNode node) {
        if (node == null || node.isNull()) {
            return 0;
        }
        return node.isArray() ? node.size() : 1;
    }

    /** 在源 Mono 订阅与信号回调期间包裹 OTel Span Scope 以保证 Span.current 有效 */
    private Mono<JsonNode> wrapSpanScope(Mono<JsonNode> source, Span span) {
        return Mono.from((Publisher<JsonNode>) downstream -> {
            try (Scope ignored = span.makeCurrent()) {
                source.subscribe(new CoreSubscriber<JsonNode>() {
                    @Override
                    public void onSubscribe(Subscription subscription) {
                        downstream.onSubscribe(subscription);
                    }

                    @Override
                    public void onNext(JsonNode item) {
                        try (Scope inner = span.makeCurrent()) {
                            downstream.onNext(item);
                        }
                    }

                    @Override
                    public void onError(Throwable throwable) {
                        try (Scope inner = span.makeCurrent()) {
                            downstream.onError(throwable);
                        }
                    }

                    @Override
                    public void onComplete() {
                        try (Scope inner = span.makeCurrent()) {
                            downstream.onComplete();
                        }
                    }

                    @Override
                    public Context currentContext() {
                        return downstream instanceof CoreSubscriber<?> core
                            ? ((CoreSubscriber<?>) core).currentContext()
                            : Context.empty();
                    }
                });
            }
        });
    }
}
