package com.hcsy.spring.web.filter;

import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Set;

import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HeaderNames;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.config.properties.GraphqlProperties;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/** 限制内部子图只接受联邦网关带签名请求 */
@RequiredArgsConstructor
public class GraphQlInternalTokenWebFilter implements WebFilter {
    private final InternalTokenUtil tokens;
    private final GraphqlProperties properties;

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
        var request = exchange.getRequest();
        if (!"/_graphql".equals(request.getPath().pathWithinApplication().value())) {
            return chain.filter(exchange);
        }
        if (!properties.enabled()) {
            exchange.getResponse().setStatusCode(HttpStatus.NOT_FOUND);
            return exchange.getResponse().setComplete();
        }
        exchange.getResponse().getHeaders().setCacheControl("no-store");
        String origin = request.getHeaders().getOrigin();
        if ("http://localhost:8080".equals(origin) || "http://127.0.0.1:8080".equals(origin)) {
            var headers = exchange.getResponse().getHeaders();
            headers.setAccessControlAllowOrigin(origin);
            headers.setVary(List.of("Origin"));
            if (request.getMethod() == HttpMethod.OPTIONS) {
                headers.setAccessControlAllowMethods(List.of(HttpMethod.POST));
                headers.setAccessControlAllowHeaders(
                    List.of("Authorization", "Content-Type", "X-Internal-Token", "X-User-Id"));
                exchange.getResponse().setStatusCode(HttpStatus.NO_CONTENT);
                return exchange.getResponse().setComplete();
            }
        }
        if (request.getMethod() != HttpMethod.POST) {
            exchange.getResponse().setStatusCode(HttpStatus.METHOD_NOT_ALLOWED);
            exchange.getResponse().getHeaders().setAllow(Set.of(HttpMethod.POST));
            return exchange.getResponse().setComplete();
        }
        String authorization = request.getHeaders().getFirst(HeaderNames.INTERNAL_TOKEN);
        String user = request.getHeaders().getFirst(HeaderNames.USER_ID);
        if (authorization != null && authorization.startsWith(Defaults.BEARER_PREFIX)
            && tokens.isGraphqlGatewayToken(authorization.substring(Defaults.BEARER_PREFIX.length()), user)) {
            return chain.filter(exchange);
        }
        var response = exchange.getResponse();
        response.setStatusCode(HttpStatus.UNAUTHORIZED);
        response.getHeaders().setContentType(MediaType.APPLICATION_JSON);
        String body = """
            {"errors":[{"message":"%s","extensions":{"code":"UNAUTHENTICATED","httpStatus":401}}]}
            """.formatted(Messages.INTERNAL_TOKEN_INVALID);
        return response.writeWith(Mono.just(response.bufferFactory().wrap(body.getBytes(StandardCharsets.UTF_8))));
    }
}
