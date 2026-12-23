package com.hcsy.spring.web.filter;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.core.io.buffer.DataBufferUtils;
import org.springframework.http.MediaType;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import org.springframework.web.server.WebFilterChain;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class SnakeCaseParameterWebFilterTest {
    // 验证该场景的预期行为
    @Test
    @DisplayName("查询参数补充驼峰别名")
    void addsCamelCaseQueryAlias() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.get("/?user_id=7").build());
        WebFilterChain chain = ex -> {
            assertEquals("7", ex.getRequest().getQueryParams().getFirst("userId"));
            return Mono.empty();
        };
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(exchange, chain)).verifyComplete();
    }

    @Test
    @DisplayName("无查询参数或无下划线参数时保持原请求")
    void keepsRequestWhenQueryNeedsNoConversion() {
        var noQuery = MockServerWebExchange.from(MockServerHttpRequest.get("/plain").build());
        AtomicReference<ServerHttpRequest> captured = new AtomicReference<>();
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(noQuery, ex -> {
            captured.set(ex.getRequest());
            return Mono.empty();
        })).verifyComplete();
        assertTrue(captured.get().getQueryParams().isEmpty());

        var noUnderscore = MockServerWebExchange.from(MockServerHttpRequest.get("/?page=1&size=10").build());
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(noUnderscore, ex -> {
            assertNull(ex.getRequest().getQueryParams().getFirst("pageSize"));
            assertEquals("1", ex.getRequest().getQueryParams().getFirst("page"));
            return Mono.empty();
        })).verifyComplete();
    }

    @Test
    @DisplayName("已存在显式驼峰参数时保留下划线与显式值")
    void mergeParamsKeepsExplicitCamelCaseValue() {
        var exchange = MockServerWebExchange.from(
            MockServerHttpRequest.get("/?user_id=7&userId=8&plain=1").build());
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(exchange, ex -> {
            assertEquals(List.of("7"), ex.getRequest().getQueryParams().get("user_id"));
            assertEquals(List.of("8"), ex.getRequest().getQueryParams().get("userId"));
            return Mono.empty();
        })).verifyComplete();
    }

    @Test
    @DisplayName("非表单请求与非下划线表单不转换请求体")
    void skipsFormDecorationForNonFormOrPlainFields() {
        var noContentType = MockServerWebExchange.from(MockServerHttpRequest.post("/form").body("a=1"));
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(noContentType, ex -> {
            assertNull(ex.getRequest().getHeaders().getContentType());
            return Mono.empty();
        })).verifyComplete();

        var jsonRequest = MockServerWebExchange.from(MockServerHttpRequest.post("/form")
            .contentType(MediaType.APPLICATION_JSON).body("{\"a\":1}"));
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(jsonRequest, ex -> {
            assertEquals(MediaType.APPLICATION_JSON, ex.getRequest().getHeaders().getContentType());
            return Mono.empty();
        })).verifyComplete();

        var plainForm = MockServerWebExchange.from(MockServerHttpRequest.post("/form")
            .contentType(MediaType.APPLICATION_FORM_URLENCODED).body("a=1&b=2"));
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(plainForm,
            ex -> DataBufferUtils.join(ex.getRequest().getBody())
                .doOnNext(DataBufferUtils::release)
                .then()))
            .verifyComplete();

        var emptyForm = MockServerWebExchange.from(MockServerHttpRequest.post("/form")
            .contentType(MediaType.APPLICATION_FORM_URLENCODED).body(""));
        StepVerifier.create(new SnakeCaseParameterWebFilter().filter(emptyForm,
            ex -> DataBufferUtils.join(ex.getRequest().getBody())
                .doOnNext(DataBufferUtils::release)
                .then()))
            .verifyComplete();
    }

    @Test
    @DisplayName("表单参数补充驼峰别名并保留无值参数与多值参数")
    void decoratesFormParamsWithCamelAliases() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.post("/form")
            .contentType(MediaType.APPLICATION_FORM_URLENCODED)
            .body("user_id=7&user__name=alice&flag&tag=a&tag=b"));
        StepVerifier.create(
            new SnakeCaseParameterWebFilter().filter(exchange, ex -> DataBufferUtils.join(ex.getRequest().getBody())
                .doOnNext(buffer -> {
                    byte[] bytes = new byte[buffer.readableByteCount()];
                    buffer.read(bytes);
                    DataBufferUtils.release(buffer);
                    String body = new String(bytes, StandardCharsets.UTF_8);
                    assertTrue(body.contains("user_id=7"));
                    assertTrue(body.contains("userId=7"));
                    assertTrue(body.contains("flag="));
                    assertTrue(body.contains("tag=a&tag=b"));
                })
                .then()))
            .verifyComplete();
    }
}
