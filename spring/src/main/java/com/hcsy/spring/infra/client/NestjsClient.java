package com.hcsy.spring.infra.client;

import java.util.Map;

import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.InternalEmailCodeSendDTO;
import com.hcsy.spring.entity.dto.InternalSmsCodeSendDTO;
import com.hcsy.spring.rpc.GrpcDescriptorRegistry;
import com.hcsy.spring.rpc.client.GrpcJsonClient;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import reactor.core.publisher.Mono;

/**
 * 封装对 NestJS 服务的调用，发送验证码为写操作仅允许按开关切换 gRPC 或 HTTP，严禁运行时回退重发
 */
@Component
public class NestjsClient {

    private static final String MESSAGE_RPC_SERVICE = "nestjs.message.MessageInternalService";
    private static final String SEND_EMAIL_RPC = "SendEmailCode";
    private static final String SEND_SMS_RPC = "SendSmsCode";

    private final ServiceWebClient serviceWebClient;
    private final GrpcJsonClient grpcJsonClient;
    private final GrpcDescriptorRegistry registry;
    private final ObjectMapper objectMapper;

    /** 注入 HTTP 客户端、gRPC JSON 客户端、描述符注册表与全局 ObjectMapper */
    public NestjsClient(ServiceWebClient serviceWebClient, GrpcJsonClient grpcJsonClient,
        GrpcDescriptorRegistry registry, ObjectMapper objectMapper) {
        this.serviceWebClient = serviceWebClient;
        this.grpcJsonClient = grpcJsonClient;
        this.registry = registry;
        this.objectMapper = objectMapper;
    }

    /**
     * 调用 NestJS 服务的邮件接口发送验证码邮件
     */
    public Mono<Result<?>> sendEmailCode(InternalEmailCodeSendDTO dto) {
        String rpcPath = registry.fullMethod(MESSAGE_RPC_SERVICE, SEND_EMAIL_RPC);
        return Mono.defer(() -> grpcJsonClient.call("nestjs", rpcPath, Map.of(), dto, false,
            "POST /email/internal/send-code", this::toResult, () -> sendEmailCodeHttp(dto)));
    }

    /**
     * 调用 NestJS 服务的短信接口发送验证码短信
     */
    public Mono<Result<?>> sendSmsCode(InternalSmsCodeSendDTO dto) {
        String rpcPath = registry.fullMethod(MESSAGE_RPC_SERVICE, SEND_SMS_RPC);
        return Mono.defer(() -> grpcJsonClient.call("nestjs", rpcPath, Map.of(), dto, false,
            "POST /sms/internal/send-code", this::toResult, () -> sendSmsCodeHttp(dto)));
    }

    /** 执行原 HTTP 发送邮件验证码分支 */
    private Mono<Result<?>> sendEmailCodeHttp(InternalEmailCodeSendDTO dto) {
        ServiceRequestOptions options = ServiceRequestOptions.builder()
            .body(dto)
            .build();
        return serviceWebClient.request(HttpMethod.POST, "nestjs", "/email/internal/send-code", options,
            Messages.NESTJS_EMAIL_SERVICE_UNAVAILABLE_MSG);
    }

    /** 执行原 HTTP 发送短信验证码分支 */
    private Mono<Result<?>> sendSmsCodeHttp(InternalSmsCodeSendDTO dto) {
        ServiceRequestOptions options = ServiceRequestOptions.builder()
            .body(dto)
            .build();
        return serviceWebClient.request(HttpMethod.POST, "nestjs", "/sms/internal/send-code", options,
            Messages.NESTJS_SMS_SERVICE_UNAVAILABLE_MSG);
    }

    /** 将 gRPC 响应 data 字段 JsonNode 包装为保持调用方签名兼容的 Result */
    private Result<?> toResult(JsonNode dataNode) {
        if (dataNode == null || dataNode.isNull()) {
            return Result.success(null);
        }
        try {
            Object data = objectMapper.convertValue(dataNode, Object.class);
            return Result.success(data);
        } catch (IllegalArgumentException error) {
            throw new BusinessException(HttpCode.INTERNAL_SERVER_ERROR, "下游返回结果解析失败", error);
        }
    }
}
