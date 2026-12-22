package com.hcsy.spring.infra.client;

import java.net.URI;
import java.time.Duration;
import java.util.List;
import java.util.Map;

import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.util.MultiValueMap;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.util.UriBuilder;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HeaderNames;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.config.properties.ServiceClientProperties;
import com.hcsy.spring.observability.MetricsRecorder;

import io.github.resilience4j.circuitbreaker.CircuitBreakerRegistry;
import io.github.resilience4j.reactor.circuitbreaker.operator.CircuitBreakerOperator;
import io.github.resilience4j.reactor.retry.RetryOperator;
import io.github.resilience4j.retry.RetryRegistry;
import reactor.core.publisher.Mono;

/**
 * 封装微服务间 HTTP 请求，统一附加内部令牌与用户上下文并应用超时、重试、熔断与调用指标记录
 */
@Component
public class ServiceWebClient {

    private static final String INTERNAL_TOKEN_HEADER = HeaderNames.INTERNAL_TOKEN;
    private static final String USER_ID_HEADER = HeaderNames.USER_ID;
    private static final String USERNAME_HEADER = HeaderNames.USERNAME;
    private static final String SESSION_ID_HEADER = HeaderNames.SESSION_ID;
    private static final String BEARER_PREFIX = Defaults.BEARER_PREFIX;
    private static final String SERVICE_NAME = Defaults.SPRING_SERVICE_NAME;
    private static final ParameterizedTypeReference<Result<Object>> RESULT_TYPE = new ParameterizedTypeReference<>() {
    };

    private final WebClient webClient;
    private final InternalTokenUtil internalTokenUtil;
    private final SimpleLogger logger;
    private final CircuitBreakerRegistry circuitBreakerRegistry;
    private final RetryRegistry retryRegistry;
    private final ServiceClientProperties serviceClientProperties;
    private final MetricsRecorder metricsRecorder;

    /** 初始化微服务客户端及其调用依赖 */
    public ServiceWebClient(
        WebClient.Builder webClientBuilder,
        InternalTokenUtil internalTokenUtil,
        SimpleLogger logger,
        CircuitBreakerRegistry circuitBreakerRegistry,
        RetryRegistry retryRegistry,
        ServiceClientProperties serviceClientProperties,
        MetricsRecorder metricsRecorder) {
        // WebClient 不可变且线程安全，构建一次后缓存复用，避免每次请求重建
        this.webClient = webClientBuilder.build();
        this.internalTokenUtil = internalTokenUtil;
        this.logger = logger;
        this.circuitBreakerRegistry = circuitBreakerRegistry;
        this.retryRegistry = retryRegistry;
        this.serviceClientProperties = serviceClientProperties;
        this.metricsRecorder = metricsRecorder;
    }

    /**
     * 使用配置中的统一超时时间发起请求
     */
    public Mono<Result<?>> request(
        HttpMethod method,
        String serviceName,
        String path,
        ServiceRequestOptions options,
        String fallbackMessage) {
        return request(method, serviceName, path, options,
            serviceClientProperties.timeout(), fallbackMessage);
    }

    /**
     * 以指定超时时间发起微服务 HTTP 请求，统一附加内部令牌与用户上下文，并应用重试、熔断与调用指标记录
     */
    public Mono<Result<?>> request(
        HttpMethod method,
        String serviceName,
        String path,
        ServiceRequestOptions options,
        Duration timeout,
        String fallbackMessage) {
        ServiceRequestOptions requestOptions = options == null ? ServiceRequestOptions.empty() : options;

        // 获取对应服务的熔断器和重试器
        var circuitBreaker = circuitBreakerRegistry.circuitBreaker(serviceName);
        var retry = retryRegistry.retry(serviceName);

        return Mono.deferContextual(context -> {
            long startedAt = System.nanoTime();
            Long userId = UserContext.getUserId(context);
            String username = UserContext.getUsername(context);
            String sessionId = UserContext.getSessionId(context);
            String accessToken = UserContext.getToken(context);
            String token = internalTokenUtil.generateInternalToken(userId == null ? -1L : userId, SERVICE_NAME);

            WebClient.RequestBodySpec request = webClient
                .method(method)
                .uri(uriBuilder -> buildUri(
                    uriBuilder, serviceName, path, requestOptions.getQueryParameters(),
                    requestOptions.getPathVariables()))
                .headers(requestHeaders -> applyHeaders(
                    requestHeaders, requestOptions.getHeaders(), userId, username, sessionId, accessToken, token));
            WebClient.RequestHeadersSpec<?> requestSpec = requestOptions.getBody() == null
                ? request
                : request.bodyValue(requestOptions.getBody());
            return requestSpec
                .retrieve()
                .bodyToMono(RESULT_TYPE)
                .cast(Result.class)
                .map(result -> (Result<?>) result)
                .timeout(timeout)
                // 应用重试机制
                .transformDeferred(RetryOperator.of(retry))
                // 应用熔断机制
                .transformDeferred(CircuitBreakerOperator.of(circuitBreaker))
                .doOnNext(result -> metricsRecorder.recordClientCall(
                    serviceName,
                    method.name(),
                    result.getCode() == HttpCode.OK ? Defaults.METRIC_STATUS_SUCCESS : Defaults.METRIC_STATUS_FAILURE,
                    System.nanoTime() - startedAt))
                .onErrorResume(error -> {
                    metricsRecorder.recordClientCall(
                        serviceName, method.name(), Defaults.METRIC_STATUS_FAILURE, System.nanoTime() - startedAt);
                    logger.error(fallbackMessage + error.getMessage(), error);
                    return Mono.just(Result.error(HttpCode.SERVICE_UNAVAILABLE, fallbackMessage));
                });
        });
    }

    /**
     * 按服务名解析目标主机并拼接路径、查询参数与路径变量，构建请求 URI
     */
    private URI buildUri(
        UriBuilder uriBuilder,
        String serviceName,
        String path,
        MultiValueMap<String, String> queryParameters,
        Map<String, ?> pathVariables) {
        UriBuilder target = uriBuilder
            .scheme("http")
            .host(serviceName)
            .path(normalizePath(path));
        if (queryParameters != null) {
            queryParameters.forEach((name, values) -> addQueryParameter(target, name, values));
        }
        return target.build(pathVariables == null ? Map.of() : pathVariables);
    }

    /**
     * 向 URI 追加单个查询参数，值为空列表时仅输出参数名
     */
    private void addQueryParameter(UriBuilder uriBuilder, String name, List<String> values) {
        if (values == null || values.isEmpty()) {
            uriBuilder.queryParam(name);
            return;
        }
        uriBuilder.queryParam(name, values.toArray());
    }

    /**
     * 为请求设置 JSON 接受类型、内部令牌、用户上下文与访问令牌等请求头
     */
    private void applyHeaders(
        HttpHeaders requestHeaders,
        HttpHeaders customHeaders,
        Long userId,
        String username,
        String sessionId,
        String accessToken,
        String internalToken) {
        if (customHeaders != null) {
            requestHeaders.addAll(customHeaders);
        }

        requestHeaders.setAccept(List.of(MediaType.APPLICATION_JSON));
        requestHeaders.set(INTERNAL_TOKEN_HEADER, BEARER_PREFIX + internalToken);
        setOrRemove(requestHeaders, USER_ID_HEADER, userId == null ? null : userId.toString());
        setOrRemove(requestHeaders, USERNAME_HEADER, username);
        setOrRemove(requestHeaders, SESSION_ID_HEADER, sessionId);
        setOrRemove(requestHeaders, HttpHeaders.AUTHORIZATION,
            accessToken == null || accessToken.isBlank() ? null : BEARER_PREFIX + accessToken);
    }

    /**
     * 设置请求头，值为空时移除该请求头
     */
    private void setOrRemove(HttpHeaders headers, String name, String value) {
        if (value == null) {
            headers.remove(name);
            return;
        }
        headers.set(name, value);
    }

    /**
     * 确保请求路径以斜杠开头
     */
    private String normalizePath(String path) {
        return path.startsWith("/") ? path : "/" + path;
    }
}
