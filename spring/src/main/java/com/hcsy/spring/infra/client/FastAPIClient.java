package com.hcsy.spring.infra.client;

import java.util.List;
import java.util.Set;

import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 封装对 FastAPI 服务的调用
 */
@Component
@RequiredArgsConstructor
public class FastAPIClient {

    private final ServiceWebClient serviceWebClient;

    /**
     * 调用 FastAPI 内部接口读取已配置的 AI 用户 ID 集合
     */
    public Mono<Set<Long>> getConfiguredAiUserIds() {
        String message = "无法读取 AI 用户配置";
        return serviceWebClient.request(HttpMethod.GET, "fastapi", "/ai-users/internal/configured-user-ids",
            ServiceRequestOptions.empty(), message)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.SERVICE_UNAVAILABLE, message)))
            .map(result -> {
                if (result.getCode() != HttpCode.OK || !(result.getData() instanceof List<?> ids)
                    || ids.stream().anyMatch(id -> !(id instanceof Number))) {
                    throw new BusinessException(HttpCode.SERVICE_UNAVAILABLE, message);
                }
                return Set.copyOf(ids.stream().map(id -> ((Number) id).longValue()).toList());
            });
    }
}
