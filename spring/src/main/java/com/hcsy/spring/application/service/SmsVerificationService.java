package com.hcsy.spring.application.service;

import reactor.core.publisher.Mono;

/**
 * 手机验证码业务接口，定义验证码发送、校验与一次性消费
 */
public interface SmsVerificationService {

    /**
     * 生成6位验证码写入 Redis 并调用短信服务投递，投递失败时返回错误
     */
    Mono<Void> sendVerificationCode(String phone, String type);

    /**
     * 校验手机验证码，正确后立即删除防重放，过期或错误返回 false
     */
    Mono<Boolean> verifyCode(String phone, String code, String type);
}
