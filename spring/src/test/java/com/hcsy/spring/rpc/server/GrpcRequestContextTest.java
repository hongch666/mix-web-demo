package com.hcsy.spring.rpc.server;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.Test;

import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.BatchIdsDTO;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.fasterxml.jackson.datatype.jsr310.JavaTimeModule;
import jakarta.validation.Validation;
import jakarta.validation.Validator;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class GrpcRequestContextTest {

    private final ObjectMapper objectMapper = new ObjectMapper()
        .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
        .registerModule(new JavaTimeModule());
    private final Validator validator = Validation.buildDefaultValidatorFactory().getValidator();

    private GrpcRequestContext context(Map<String, Object> params, String bodyJson) {
        JsonNode node = JsonNodeFactory.instance.nullNode();
        try {
            if (bodyJson != null && !bodyJson.isEmpty()) {
                node = objectMapper.readTree(bodyJson);
            }
        } catch (Exception error) {
            throw new IllegalArgumentException(error);
        }
        return new GrpcRequestContext(params, node,
            new GrpcIdentity("raw-token", 42L, "user", "sess", "access"), objectMapper, validator);
    }

    @Test
    void readsSnakeAndCamelParamAliasesAndDefaults() {
        GrpcRequestContext snake = context(Map.of("user_id", 7, "after_id", "10", "page", 3), "");
        assertThat(snake.requireLong("user_id")).isEqualTo(7L);
        assertThat(snake.paramLong(0L, "after_id")).isEqualTo(10L);
        assertThat(snake.paramInt(1, "page")).isEqualTo(3);
        assertThat(snake.paramInt(99, "size")).isEqualTo(99);

        GrpcRequestContext camel = context(Map.of("userId", 8, "articleId", 12), "");
        assertThat(camel.requireLong("user_id")).isEqualTo(8L);
        assertThat(camel.requireLong("article_id")).isEqualTo(12L);
        assertThat(camel.paramString("fallback", "missing")).isEqualTo("fallback");
        assertThat(camel.identity().userId()).isEqualTo(42L);
    }

    @Test
    void rejectsMissingOrInvalidRequiredParamsWithHttp400() {
        GrpcRequestContext missing = context(Map.of(), "");
        assertThatThrownBy(() -> missing.requireLong("id"))
            .isInstanceOfSatisfying(BusinessException.class,
                error -> assertThat(error.getHttpStatus()).isEqualTo(400));
        assertThatThrownBy(() -> missing.requiredString("name"))
            .isInstanceOfSatisfying(BusinessException.class,
                error -> assertThat(error.getHttpStatus()).isEqualTo(400));
        assertThatThrownBy(() -> context(Map.of("id", "abc"), "").requireLong("id"))
            .isInstanceOfSatisfying(BusinessException.class,
                error -> assertThat(error.getHttpStatus()).isEqualTo(400));
    }

    @Test
    void parsesDateAndDateTimeFormatsAndDefaults() {
        LocalDateTime defaultTime = LocalDateTime.of(1970, 1, 1, 0, 0);
        assertThat(context(Map.of(), "").paramDateTime(defaultTime, "updated_after")).isEqualTo(defaultTime);
        assertThat(context(Map.of("updated_after", "2025-01-02 03:04:05"), "")
            .paramDateTime(defaultTime, "updated_after"))
            .isEqualTo(LocalDateTime.of(2025, 1, 2, 3, 4, 5));
        assertThat(context(Map.of("updatedAfter", "2025-01-02T03:04:05"), "")
            .requireDateTime("updated_after"))
            .isEqualTo(LocalDateTime.of(2025, 1, 2, 3, 4, 5));
        assertThat(context(Map.of("as_of", "2025-03-04"), "").requireDate("as_of"))
            .isEqualTo(LocalDate.of(2025, 3, 4));
        assertThatThrownBy(() -> context(Map.of("as_of", "bad-date"), "").requireDate("as_of"))
            .isInstanceOfSatisfying(BusinessException.class,
                error -> assertThat(error.getHttpStatus()).isEqualTo(400));
    }

    @Test
    void deserializesAndValidatesBodyDtoWithSnakeCaseFields() {
        BatchIdsDTO dto = context(Map.of(), "{\"ids\":[3,4]}").validatedBody(BatchIdsDTO.class);
        assertThat(dto.getIds()).containsExactly(3L, 4L);

        assertThatThrownBy(() -> context(Map.of(), "{\"ids\":[]}").validatedBody(BatchIdsDTO.class))
            .isInstanceOfSatisfying(BusinessException.class, error -> {
                assertThat(error.getHttpStatus()).isEqualTo(400);
                assertThat(error.getErrorMessage()).isEqualTo("ID列表不能为空");
            });
        assertThatThrownBy(() -> context(Map.of(), "\"not-object\"").body(BatchIdsDTO.class))
            .isInstanceOfSatisfying(BusinessException.class,
                error -> assertThat(error.getHttpStatus()).isEqualTo(400));
        assertThatThrownBy(() -> context(Map.of(), "").body(BatchIdsDTO.class))
            .isInstanceOfSatisfying(BusinessException.class,
                error -> assertThat(error.getHttpStatus()).isEqualTo(400));
    }

    @Test
    void convertsResultDataAndNonSuccessResult() {
        StepVerifier.create(context(Map.of(), "").data(Mono.just(Result.success(List.of("a", "b")))))
            .assertNext(node -> assertThat(node.get(1).asText()).isEqualTo("b"))
            .verifyComplete();

        StepVerifier.create(context(Map.of(), "").data(Mono.just(Result.error(409, "已存在"))))
            .expectErrorSatisfies(error -> {
                assertThat(error).isInstanceOf(BusinessException.class);
                assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(409);
                assertThat(((BusinessException) error).getErrorMessage()).isEqualTo("已存在");
            })
            .verify();
    }
}
