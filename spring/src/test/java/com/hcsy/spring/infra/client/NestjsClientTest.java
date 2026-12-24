package com.hcsy.spring.infra.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.when;

import java.util.Map;
import java.util.function.Function;
import java.util.function.Supplier;

import org.junit.jupiter.api.Test;
import org.mockito.Mockito;
import org.springframework.http.HttpMethod;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.InternalEmailCodeSendDTO;
import com.hcsy.spring.entity.dto.InternalSmsCodeSendDTO;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.client.GrpcJsonClient;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class NestjsClientTest {

    private final ServiceWebClient serviceWebClient = Mockito.mock(ServiceWebClient.class);
    private final GrpcJsonClient grpcJsonClient = Mockito.mock(GrpcJsonClient.class);
    private final ObjectMapper objectMapper = new ObjectMapper()
        .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE);
    private final NestjsClient client = new NestjsClient(serviceWebClient, grpcJsonClient,
        new GrpcDescriptorRegistry(), objectMapper);

    @Test
    @SuppressWarnings("unchecked")
    void grpcSendSmsPassesSnakeBodyDtoAndWrapsCodeMapInResult() {
        when(grpcJsonClient.call(anyString(), anyString(), any(), any(), anyBoolean(),
            anyString(), any(), any())).thenAnswer(invocation -> {
                assertThat((Object) invocation.getArgument(0)).isEqualTo("nestjs");
                assertThat((Object) invocation.getArgument(1))
                    .isEqualTo("/nestjs.message.MessageInternalService/SendSmsCode");
                assertThat((Map<?, ?>) invocation.getArgument(2)).isEmpty();
                Object body = invocation.getArgument(3);
                assertThat(body).isInstanceOf(InternalSmsCodeSendDTO.class);
                JsonNode bodyNode = objectMapper.valueToTree(body);
                assertThat(bodyNode.get("phone").asText()).isEqualTo("13800000000");
                assertThat((Object) invocation.getArgument(4)).isEqualTo(false);
                Function<JsonNode, Result<?>> mapper = invocation.getArgument(6);
                return Mono.just(mapper.apply(objectMapper.createObjectNode().put("code", "654321")));
            });

        StepVerifier.create(client.sendSmsCode(new InternalSmsCodeSendDTO("13800000000", "login")))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                assertThat(result.getData()).isInstanceOf(Map.class);
                assertThat(((Map<?, ?>) result.getData()).get("code")).isEqualTo("654321");
            })
            .verifyComplete();
    }

    @Test
    @SuppressWarnings("unchecked")
    void grpcSendEmailSerializesExpireMinutesAndReturnsSuccessNullData() {
        when(grpcJsonClient.call(anyString(), anyString(), any(), any(), anyBoolean(),
            anyString(), any(), any())).thenAnswer(invocation -> {
                assertThat((Object) invocation.getArgument(1))
                    .isEqualTo("/nestjs.message.MessageInternalService/SendEmailCode");
                JsonNode bodyNode = objectMapper.valueToTree(invocation.getArgument(3));
                assertThat(bodyNode.get("expire_minutes").asInt()).isEqualTo(10);
                assertThat(bodyNode.get("email").asText()).isEqualTo("a@b.com");
                Function<JsonNode, Result<?>> mapper = invocation.getArgument(6);
                return Mono.just(mapper.apply(objectMapper.nullNode()));
            });

        StepVerifier.create(client.sendEmailCode(new InternalEmailCodeSendDTO(
            "a@b.com", "123456", "register", 10)))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                assertThat(result.getData()).isNull();
            })
            .verifyComplete();
    }

    @Test
    @SuppressWarnings("unchecked")
    void httpFallbackPreservesExactOriginalServiceWebClientResult() {
        Result<?> httpResult = Result.error(HttpCode.SERVICE_UNAVAILABLE,
            Messages.NESTJS_SMS_SERVICE_UNAVAILABLE_MSG);
        when(serviceWebClient.request(eq(HttpMethod.POST), eq("nestjs"),
            eq("/sms/internal/send-code"), any(), anyString())).thenReturn(Mono.just(httpResult));

        doAnswer(invocation -> {
            Supplier<Mono<Result<?>>> supplier = invocation.getArgument(7);
            return supplier.get();
        }).when(grpcJsonClient).call(anyString(), anyString(), any(), any(), anyBoolean(),
            anyString(), any(), any());

        StepVerifier.create(client.sendSmsCode(new InternalSmsCodeSendDTO("13800000000", "login")))
            .assertNext(result -> assertThat(result).isSameAs(httpResult))
            .verifyComplete();
    }
}
