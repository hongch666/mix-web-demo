package com.hcsy.spring.infra.client;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.doAnswer;
import static org.mockito.Mockito.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.function.Supplier;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.client.GrpcJsonClient;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class FastAPIClientTest {

    private final ServiceWebClient serviceWebClient = mock(ServiceWebClient.class);
    private final GrpcJsonClient grpcJsonClient = mock(GrpcJsonClient.class);
    private final ObjectMapper objectMapper = new ObjectMapper()
        .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE);
    private final FastAPIClient client = new FastAPIClient(serviceWebClient, grpcJsonClient,
        new GrpcDescriptorRegistry(), objectMapper);

    @Test
    @SuppressWarnings("unchecked")
    void grpcPreferredBranchParsesDataArrayIntoSet() {
        when(grpcJsonClient.call(eq("fastapi"), eq("/fastapi.ai.AiInternalService/GetConfiguredUserIds"),
            any(), any(), anyBoolean(), anyString(), any(), any()))
            .thenAnswer(invocation -> {
                assertThat((Map<?, ?>) invocation.getArgument(2)).isEmpty();
                assertThat((Object) invocation.getArgument(3)).isNull();
                assertThat((Object) invocation.getArgument(4)).isEqualTo(true);
                Function<JsonNode, Set<Long>> mapper = invocation.getArgument(6);
                return Mono.fromSupplier(() -> mapper.apply(objectMapper.valueToTree(List.of(1L, 2L, 2L))));
            });

        StepVerifier.create(client.getConfiguredAiUserIds())
            .expectNext(Set.of(1L, 2L))
            .verifyComplete();
        verify(serviceWebClient, never()).request(any(), anyString(), anyString(), any(), anyString());
    }

    @Test
    @SuppressWarnings("unchecked")
    void httpFallbackSupplierUsesOriginalHttpPathAndParsingContract() {
        when(serviceWebClient.request(any(HttpMethod.class), anyString(), anyString(), any(), anyString()))
            .thenReturn(Mono.just(Result.success(List.of(5L, 6L))));

        doAnswer(invocation -> {
            Supplier<Mono<Set<Long>>> supplier = invocation.getArgument(7);
            return supplier.get();
        }).when(grpcJsonClient).call(anyString(), anyString(), any(), any(), anyBoolean(),
            anyString(), any(), any());

        StepVerifier.create(client.getConfiguredAiUserIds())
            .expectNext(Set.of(5L, 6L))
            .verifyComplete();
        verify(serviceWebClient).request(eq(HttpMethod.GET), eq("fastapi"),
            eq("/ai-users/internal/configured-user-ids"), any(ServiceRequestOptions.class), anyString());
    }

    @Test
    @SuppressWarnings("unchecked")
    void invalidGrpcPayloadMapsToBusiness503LikeOriginalContract() {
        when(grpcJsonClient.call(anyString(), anyString(), any(), any(), anyBoolean(),
            anyString(), any(), any())).thenAnswer(invocation -> {
                Function<JsonNode, Set<Long>> mapper = invocation.getArgument(6);
                return Mono.fromSupplier(() -> mapper.apply(objectMapper.valueToTree(Map.of("bad", true))));
            });

        StepVerifier.create(client.getConfiguredAiUserIds())
            .expectErrorSatisfies(error -> {
                assertThat(error).isInstanceOf(BusinessException.class);
                assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(HttpCode.SERVICE_UNAVAILABLE);
            })
            .verify();
    }
}
