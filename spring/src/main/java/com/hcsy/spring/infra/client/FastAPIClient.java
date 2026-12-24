package com.hcsy.spring.infra.client;

import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.client.GrpcJsonClient;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import reactor.core.publisher.Mono;

/**
 * 封装对 FastAPI 服务的调用，内部接口按配置优先走 gRPC 并保留原 HTTP 回退分支
 */
@Component
public class FastAPIClient {

    private static final String AI_USERS_RPC_SERVICE = "fastapi.ai.AiInternalService";
    private static final String GET_CONFIGURED_RPC = "GetConfiguredUserIds";

    private final ServiceWebClient serviceWebClient;
    private final GrpcJsonClient grpcJsonClient;
    private final GrpcDescriptorRegistry registry;
    private final ObjectMapper objectMapper;

    /** 注入 HTTP 客户端、gRPC JSON 客户端、描述符注册表与全局 ObjectMapper */
    public FastAPIClient(ServiceWebClient serviceWebClient, GrpcJsonClient grpcJsonClient,
        GrpcDescriptorRegistry registry, ObjectMapper objectMapper) {
        this.serviceWebClient = serviceWebClient;
        this.grpcJsonClient = grpcJsonClient;
        this.registry = registry;
        this.objectMapper = objectMapper;
    }

    /**
     * 调用 FastAPI 内部接口读取已配置的 AI 用户 ID 集合
     */
    public Mono<Set<Long>> getConfiguredAiUserIds() {
        String rpcPath = registry.fullMethod(AI_USERS_RPC_SERVICE, GET_CONFIGURED_RPC);
        return grpcJsonClient.call("fastapi", rpcPath, Map.of(), null, true,
            "GET /ai-users/internal/configured-user-ids", this::parseUserIds,
            this::getConfiguredAiUserIdsHttp);
    }

    /** 执行原 HTTP 读取 AI 用户配置分支供回退或开关关闭时调用 */
    private Mono<Set<Long>> getConfiguredAiUserIdsHttp() {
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

    /** 解析 FastAPI gRPC 响应 data 数字数组并转为 Set，格式异常映射 503 */
    private Set<Long> parseUserIds(JsonNode dataNode) {
        String message = "无法读取 AI 用户配置";
        if (dataNode == null || !dataNode.isArray()) {
            throw new BusinessException(HttpCode.SERVICE_UNAVAILABLE, message);
        }
        try {
            List<Long> ids = objectMapper.convertValue(dataNode, new TypeReference<List<Long>>() {
            });
            if (ids == null || ids.stream().anyMatch(Objects::isNull)) {
                throw new BusinessException(HttpCode.SERVICE_UNAVAILABLE, message);
            }
            return Set.copyOf(ids);
        } catch (BusinessException error) {
            throw error;
        } catch (Exception error) {
            throw new BusinessException(HttpCode.SERVICE_UNAVAILABLE, message, error);
        }
    }
}
