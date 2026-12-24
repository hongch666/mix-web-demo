package com.hcsy.spring.rpc.server;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.NullNode;
import reactor.core.publisher.Mono;

/**
 * 将 Controller 返回的 Mono<Result<T>> 提取并转换为业务 data 的 JsonNode
 */
public final class GrpcResults {

    /** 禁止实例化工具类 */
    private GrpcResults() {
    }

    /**
     * 提取 Result.data 转为 JsonNode，非 200 业务码转为 BusinessException
     */
    public static <T> Mono<JsonNode> toDataNode(Mono<Result<T>> mono, ObjectMapper objectMapper) {
        return mono.map(result -> {
            if (result.getCode() == null || result.getCode() != HttpCode.OK) {
                int code = result.getCode() == null ? HttpCode.INTERNAL_SERVER_ERROR : result.getCode();
                String message = result.getMsg() == null ? Messages.SYSTEM_EXCEPTION_BACK : result.getMsg();
                throw new BusinessException(code, message);
            }
            JsonNode node = objectMapper.valueToTree(result.getData());
            return node == null ? NullNode.getInstance() : node;
        });
    }
}
