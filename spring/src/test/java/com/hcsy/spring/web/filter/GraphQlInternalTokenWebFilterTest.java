package com.hcsy.spring.web.filter;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;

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
}
