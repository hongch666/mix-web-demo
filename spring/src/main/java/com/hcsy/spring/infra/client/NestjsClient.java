package com.hcsy.spring.infra.client;

import org.springframework.http.HttpMethod;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.InternalEmailCodeSendDTO;
import com.hcsy.spring.entity.dto.InternalSmsCodeSendDTO;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 封装对 NestJS 服务的调用，通过邮件与短信接口发送验证码
 */
@Component
@RequiredArgsConstructor
public class NestjsClient {

    private final ServiceWebClient serviceWebClient;

    /**
     * 调用 NestJS 服务的邮件接口发送验证码邮件
     */
    public Mono<Result<?>> sendEmailCode(InternalEmailCodeSendDTO dto) {
        ServiceRequestOptions options = ServiceRequestOptions.builder()
            .body(dto)
            .build();
        return serviceWebClient.request(HttpMethod.POST, "nestjs", "/email/internal/send-code", options,
            Messages.NESTJS_EMAIL_SERVICE_UNAVAILABLE_MSG);
    }

    /**
     * 调用 NestJS 服务的短信接口发送验证码短信
     */
    public Mono<Result<?>> sendSmsCode(InternalSmsCodeSendDTO dto) {
        ServiceRequestOptions options = ServiceRequestOptions.builder()
            .body(dto)
            .build();
        return serviceWebClient.request(HttpMethod.POST, "nestjs", "/sms/internal/send-code", options,
            Messages.NESTJS_SMS_SERVICE_UNAVAILABLE_MSG);
    }
}
