package com.hcsy.spring.application.service.impl;

import java.security.SecureRandom;

import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.SmsVerificationService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RedisKeys;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.RedisUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.dto.InternalSmsCodeSendDTO;
import com.hcsy.spring.infra.client.NestjsClient;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * SmsVerificationService 的实现，生成6位验证码存入Redis（5分钟有效）并调用 NestJS 短信服务投递，校验通过后立即删除防重放
 */
@Service
@RequiredArgsConstructor
public class SmsVerificationServiceImpl implements SmsVerificationService {

    private static final SecureRandom RANDOM = new SecureRandom();

    private final RedisUtil redisUtil;
    private final SimpleLogger logger;
    private final NestjsClient nestjsClient;

    /**
     * 生成6位验证码写入 Redis 并调用 NestJS 投递短信，投递失败时删除已写入的验证码并返回服务不可用
     */
    @Override
    public Mono<Void> sendVerificationCode(String phone, String type) {
        String code = String.format("%06d", RANDOM.nextInt(1_000_000));
        String key = RedisKeys.smsVerify(phone);
        return redisUtil.set(key, code, Defaults.SMS_CODE_TTL_SECONDS)
            .doOnSuccess(ignored -> logger.info(Messages.SMS_CODE_SAVE + maskPhone(phone)))
            .then(nestjsClient.sendSmsCode(
                new InternalSmsCodeSendDTO(phone, code, type, Defaults.SMS_CODE_TTL_MINUTES)))
            .flatMap(result -> {
                if (result.getCode() != HttpCode.OK) {
                    return redisUtil.delete(key)
                        .then(Mono.<Void>error(
                            new BusinessException(HttpCode.SERVICE_UNAVAILABLE, Messages.SMS_SEND_FAILED)));
                }
                logger.info(Messages.SMS_CODE_SUCCESS + maskPhone(phone));
                return Mono.<Void>empty();
            });
    }

    /**
     * 校验手机验证码，正确后立即删除防重放，过期或出错返回 false
     */
    @Override
    public Mono<Boolean> verifyCode(String phone, String code) {
        String key = RedisKeys.smsVerify(phone);
        return redisUtil.get(key)
            .flatMap(storedCode -> {
                if (!storedCode.equals(code)) {
                    logger.info(Messages.CODE_VERIFY_FAIL + maskPhone(phone));
                    return Mono.just(false);
                }
                return redisUtil.delete(key)
                    .doOnSuccess(ignored -> logger.info(Messages.CODE_VERIFY_SUCCESS + maskPhone(phone)))
                    .thenReturn(true);
            })
            .switchIfEmpty(Mono.fromSupplier(() -> {
                logger.info(Messages.CODE_EXPIRED + maskPhone(phone));
                return false;
            }))
            .onErrorResume(error -> {
                logger.error(Messages.CODE_VERIFY_EXCEPTION + error.getMessage(), error);
                return Mono.just(false);
            });
    }

    /**
     * 手机号脱敏，日志中只保留前三后四位
     */
    private String maskPhone(String phone) {
        return phone.replaceAll("^(\\d{3})\\d{4}(\\d{4})$", "$1****$2");
    }
}
