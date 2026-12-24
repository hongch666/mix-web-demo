package com.hcsy.spring.rpc.server;

import java.util.Map;
import java.util.function.Function;

import com.fasterxml.jackson.databind.JsonNode;
import reactor.core.publisher.Mono;

/**
 * 按服务域提供 gRPC RPC 全路径到业务适配 Mono 的映射表
 */
public interface GrpcEndpointProvider {

    /**
     * 返回本域负责的全部 RPC 映射（key 为带前导斜杠的完整 RPC 路径，value 输出业务 data 的 JsonNode）
     */
    Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> endpoints();
}
