package com.hcsy.spring.web.filter;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.config.properties.GraphqlProperties;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class GraphQlInternalTokenWebFilterTest {
    private final InternalTokenUtil tokens = mock(InternalTokenUtil.class);
    private final GraphQlInternalTokenWebFilter filter = new GraphQlInternalTokenWebFilter(tokens,
        new GraphqlProperties(true));

    @Test
    void rejectsMissingInternalToken() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.post("/_graphql").build());
        StepVerifier.create(filter.filter(exchange, ignored -> Mono.error(new AssertionError())))
            .verifyComplete();
        assertThat(exchange.getResponse().getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
    }

    @Test
    void acceptsBoundInternalToken() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.post("/_graphql")
            .header("X-Internal-Token", "Bearer valid-test-token").header("X-User-Id", "12").build());
        when(tokens.isGraphqlGatewayToken("valid-test-token", "12")).thenReturn(true);
        StepVerifier.create(filter.filter(exchange, request -> {
            request.getResponse().setStatusCode(HttpStatus.NO_CONTENT);
            return Mono.empty();
        })).verifyComplete();
        assertThat(exchange.getResponse().getStatusCode()).isEqualTo(HttpStatus.NO_CONTENT);
    }

    @Test
    void passesThroughUnrelatedPathsWithoutTokenCheck() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.get("/users/1").build());
        StepVerifier.create(filter.filter(exchange, request -> {
            request.getResponse().setStatusCode(HttpStatus.NO_CONTENT);
            return Mono.empty();
        })).verifyComplete();
        assertThat(exchange.getResponse().getStatusCode()).isEqualTo(HttpStatus.NO_CONTENT);
    }

    @Test
    void returnsNotFoundWhenGraphqlDisabled() {
        var disabledFilter = new GraphQlInternalTokenWebFilter(tokens, new GraphqlProperties(false));
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.post("/_graphql").build());
        StepVerifier.create(disabledFilter.filter(exchange, ignored -> Mono.error(new AssertionError())))
            .verifyComplete();
        assertThat(exchange.getResponse().getStatusCode()).isEqualTo(HttpStatus.NOT_FOUND);
    }

    @Test
    void rejectsNonPostMethodWith405AndAllowHeader() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.get("/_graphql").build());
        StepVerifier.create(filter.filter(exchange, ignored -> Mono.error(new AssertionError())))
            .verifyComplete();
        assertThat(exchange.getResponse().getStatusCode()).isEqualTo(HttpStatus.METHOD_NOT_ALLOWED);
        assertThat(exchange.getResponse().getHeaders().getAllow()).containsExactly(HttpMethod.POST);
        assertThat(exchange.getResponse().getHeaders().getCacheControl()).isEqualTo("no-store");
    }

    @Test
    void handlesLocalSwaggerPreflightOptionsWithCorsHeaders() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.options("/_graphql")
            .header("Origin", "http://localhost:8080").build());
        StepVerifier.create(filter.filter(exchange, ignored -> Mono.error(new AssertionError())))
            .verifyComplete();
        var response = exchange.getResponse();
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.NO_CONTENT);
        assertThat(response.getHeaders().getAccessControlAllowOrigin()).isEqualTo("http://localhost:8080");
        assertThat(response.getHeaders().getAccessControlAllowMethods()).contains(HttpMethod.POST);
        assertThat(response.getHeaders().getAccessControlAllowHeaders()).contains("X-Internal-Token",
            "Authorization");
        assertThat(response.getHeaders().getVary()).containsExactly("Origin");
    }

    @Test
    void rejectsInvalidTokenWithGraphqlJsonErrorBody() {
        var exchange = MockServerWebExchange.from(MockServerHttpRequest.post("/_graphql")
            .header("X-Internal-Token", "Bearer invalid-token").header("X-User-Id", "12").build());
        when(tokens.isGraphqlGatewayToken("invalid-token", "12")).thenReturn(false);
        StepVerifier.create(filter.filter(exchange, ignored -> Mono.error(new AssertionError())))
            .verifyComplete();
        var response = exchange.getResponse();
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
        assertThat(response.getHeaders().getContentType()).isEqualTo(MediaType.APPLICATION_JSON);
        assertThat(response.getHeaders().getCacheControl()).isEqualTo("no-store");
        StepVerifier.create(response.getBodyAsString())
            .expectNextMatches(body -> body.contains(Messages.INTERNAL_TOKEN_INVALID)
                && body.contains("\"httpStatus\":401"))
            .verifyComplete();
    }
}
