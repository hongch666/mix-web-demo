package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;

import java.time.LocalDateTime;
import java.util.Map;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;

import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.mockito.Mockito;

import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.config.properties.GrpcProperties;
import com.hcsy.spring.entity.dto.AiUserProfileDTO;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.GrpcMessageConverter;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.node.NullNode;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import com.google.protobuf.DynamicMessage;
import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.sdk.trace.SdkTracerProvider;
import jakarta.validation.Validation;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class GrpcRpcInvokerTest {

    private static final String RPC_PATH = "/spring.user.UserInternalService/GetUserById";

    private final GrpcDescriptorRegistry registry = new GrpcDescriptorRegistry();
    private final ObjectMapper objectMapper = new ObjectMapper()
        .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
        .registerModule(new JavaTimeModule());

    private DynamicMessage request(String rpcPath, String json) throws Exception {
        return GrpcMessageConverter.toDynamicMessage(registry.methodDescriptor(rpcPath).getInputType(),
            objectMapper.readTree(json));
    }

    @Test
    void successEmitsTypedDataLogsL9AndPopulatesSpanAndReactorContext() throws Exception {
        SimpleLogger logger = mock(SimpleLogger.class);
        SdkTracerProvider provider = SdkTracerProvider.builder().build();
        Span span = provider.get("test").spanBuilder("parent").startSpan();
        try {
            GrpcRpcInvoker invoker = invoker(true, logger);
            GrpcIdentity identity = new GrpcIdentity("raw-jwt", 77L, "alice", "s1", "tok");
            DynamicMessage req = request(RPC_PATH, "{\"id\":77}");
            AtomicReference<String> seenTrace = new AtomicReference<>();
            AtomicLong seenUser = new AtomicLong();

            Mono<DynamicMessage> result = invoker.invoke(RPC_PATH, req,
                ctx -> Mono.deferContextual(reactorCtx -> {
                    seenTrace.set(Span.current().getSpanContext().getTraceId());
                    seenUser.set(UserContext.getUserId(reactorCtx));
                    return ctx.data(Mono.just(Result.success(Map.of("id", ctx.requireLong("id")))));
                }), identity, "peer-1", span);

            StepVerifier.create(result)
                .assertNext(message -> {
                    JsonNode data = GrpcMessageConverter.toJsonNode(message).get("data");
                    assertThat(data.get("id").asLong()).isEqualTo(77L);
                })
                .verifyComplete();

            assertThat(seenTrace.get()).isEqualTo(span.getSpanContext().getTraceId());
            assertThat(seenUser.get()).isEqualTo(77L);
            ArgumentCaptor<String> infoCaptor = ArgumentCaptor.forClass(String.class);
            verify(logger).info(infoCaptor.capture());
            assertThat(infoCaptor.getValue()).contains("code=OK", "items=1", "peer=peer-1", RPC_PATH);
        } finally {
            span.end();
            provider.close();
        }
    }

    @Test
    void separatesBodyMessageFromTopLevelPathParams() throws Exception {
        SimpleLogger logger = mock(SimpleLogger.class);
        GrpcRpcInvoker invoker = invoker(false, logger);
        String updateRpc = "/spring.user.UserInternalService/UpdateAiUser";
        DynamicMessage req = request(updateRpc,
            "{\"id\":31,\"body\":{\"name\":\"ai\",\"email\":\"a@b.com\"}}");
        AtomicLong seenId = new AtomicLong();
        AtomicReference<String> seenName = new AtomicReference<>();

        StepVerifier.create(invoker.invoke(updateRpc, req, ctx -> {
            seenId.set(ctx.requireLong("id"));
            AiUserProfileDTO body = ctx.body(AiUserProfileDTO.class);
            seenName.set(body.name());
            return Mono.just(NullNode.getInstance());
        }, null, "peer", null)).expectNextCount(1).verifyComplete();

        assertThat(seenId.get()).isEqualTo(31L);
        assertThat(seenName.get()).isEqualTo("ai");
    }

    @Test
    void accessLogFalseSuppressesL9AndL13ButKeepsFailureLogs() throws Exception {
        SimpleLogger logger = mock(SimpleLogger.class);
        GrpcRpcInvoker invoker = invoker(false, logger);
        DynamicMessage cleanupReq = request(
            "/spring.task.TaskInternalService/TriggerTokenCleanup", "{}");

        StepVerifier.create(invoker.invoke("/spring.task.TaskInternalService/TriggerTokenCleanup",
            cleanupReq, ctx -> ctx.data(Mono.just(Result.success(null))), null, "peer-2", null))
            .assertNext(message -> assertThat(GrpcMessageConverter.toJsonNode(message).isEmpty()).isTrue())
            .verifyComplete();
        verify(logger, never()).info(Mockito.anyString());

        DynamicMessage req = request(RPC_PATH, "{\"id\":1}");
        StepVerifier.create(invoker.invoke(RPC_PATH, req,
            ctx -> Mono.error(new BusinessException(404, "用户不存在")), null, "peer-2", null))
            .expectErrorSatisfies(error -> assertThat(((StatusRuntimeException) error).getStatus().getCode())
                .isEqualTo(Status.Code.NOT_FOUND))
            .verify();
        verify(logger).warning(Mockito.argThat(message -> message != null
            && message.contains("NOT_FOUND") && message.contains("404") && message.contains(RPC_PATH)));

        StepVerifier.create(invoker.invoke(RPC_PATH, req,
            ctx -> Mono.error(new IllegalStateException("db down")), null, "peer-2", null))
            .expectErrorSatisfies(error -> assertThat(((StatusRuntimeException) error).getStatus().getDescription())
                .isEqualTo("[500] db down"))
            .verify();
        verify(logger).error(Mockito.argThat(message -> message != null
            && message.contains("INTERNAL") && message.contains("IllegalStateException")));
    }

    @Test
    void mapsBusinessStatusesAndInvalidParamErrors() throws Exception {
        SimpleLogger logger = mock(SimpleLogger.class);
        GrpcRpcInvoker invoker = invoker(true, logger);
        String warehouseRpc = "/spring.warehouse.WarehouseInternalService/SyncWarehouse";
        DynamicMessage badDateReq = request(warehouseRpc, "{\"resource\":\"user\",\"updated_after\":\"bad-date\"}");

        StepVerifier.create(invoker.invoke(warehouseRpc, badDateReq,
            ctx -> Mono.fromCallable(() -> {
                ctx.paramDateTime(LocalDateTime.MIN, "updated_after");
                return NullNode.getInstance();
            }), null, "peer", null))
            .expectErrorSatisfies(error -> {
                StatusRuntimeException sre = (StatusRuntimeException) error;
                assertThat(sre.getStatus().getCode()).isEqualTo(Status.Code.INVALID_ARGUMENT);
                assertThat(sre.getStatus().getDescription()).startsWith("[400] ");
            })
            .verify();

        int[] cases = { 400, 403, 409, 422, 503 };
        Status.Code[] codes = {
            Status.Code.INVALID_ARGUMENT,
            Status.Code.PERMISSION_DENIED,
            Status.Code.ALREADY_EXISTS,
            Status.Code.FAILED_PRECONDITION,
            Status.Code.UNAVAILABLE
        };
        DynamicMessage okRequest = request(RPC_PATH, "{\"id\":1}");
        for (int index = 0; index < cases.length; index++) {
            int status = cases[index];
            Status.Code expected = codes[index];
            StepVerifier.create(invoker.invoke(RPC_PATH, okRequest,
                ctx -> Mono.error(new BusinessException(status, "err" + status)), null, "peer", null))
                .expectErrorSatisfies(error -> {
                    StatusRuntimeException sre = (StatusRuntimeException) error;
                    assertThat(sre.getStatus().getCode()).isEqualTo(expected);
                    assertThat(sre.getStatus().getDescription()).isEqualTo("[" + status + "] err" + status);
                })
                .verify();
        }
    }

    private GrpcRpcInvoker invoker(boolean accessLog, SimpleLogger logger) {
        GrpcProperties properties = new GrpcProperties(true, 18081, accessLog,
            new GrpcProperties.GrpcClient(true, true, 3000L, true));
        return new GrpcRpcInvoker(objectMapper, Validation.buildDefaultValidatorFactory().getValidator(),
            properties, registry, logger);
    }
}
