package com.hcsy.spring.application.service.impl;

import java.util.Map;

import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.SmsVerificationService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RedisKeys;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.RedisUtil;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.dto.InternalSmsCodeSendDTO;
import com.hcsy.spring.infra.client.NestjsClient;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;

/**
 * SmsVerificationService 的实现，由 NestJS 调阿里云生成验证码后回传并存入 Redis（5分钟有效），校验通过后立即删除防重放
 */
@Service
@RequiredArgsConstructor
public class SmsVerificationServiceImpl implements SmsVerificationService {

    private final RedisUtil redisUtil;
    private final SimpleLogger logger;
    private final NestjsClient nestjsClient;

    /**
     * 接收短信发送请求并在后台调用短信服务与保存验证码
     */
    @Override
    public Mono<Void> sendVerificationCode(String phone, String type) {
        return Mono.deferContextual(context -> Mono.fromRunnable(() -> sendAndStore(phone, type)
            .contextWrite(context)
            .subscribeOn(Schedulers.boundedElastic())
            .subscribe(ignored -> {
            }, error -> logger.error(Messages.SMS_SEND_FAILED + " " + maskPhone(phone), error))));
    }

    /**
     * 校验手机验证码，正确后立即删除防重放，过期或出错返回 false
     */
    @Override
    public Mono<Boolean> verifyCode(String phone, String code, String type) {
        String key = RedisKeys.smsVerify(phone, type);
        return redisUtil.compareAndDelete(key, code)
            .doOnNext(valid -> logger.info((valid ? Messages.CODE_VERIFY_SUCCESS : Messages.CODE_VERIFY_FAIL)
                + maskPhone(phone)))
            .onErrorResume(error -> {
                logger.error(Messages.CODE_VERIFY_EXCEPTION + error.getMessage(), error);
                return Mono.just(false);
            });
    }

    /**
     * 调用短信服务并保存平台生成的验证码
     */
    private Mono<Void> sendAndStore(String phone, String type) {
        String key = RedisKeys.smsVerify(phone, type);
        return nestjsClient.sendSmsCode(new InternalSmsCodeSendDTO(phone, type))
            .flatMap(result -> {
                String code = extractVerifyCode(result);
                if (code == null) {
                    return Mono.<Void>error(
                        new BusinessException(HttpCode.SERVICE_UNAVAILABLE, Messages.SMS_SEND_FAILED));
                }
                return redisUtil.set(key, code, Defaults.SMS_CODE_TTL_SECONDS)
                    .filter(Boolean.TRUE::equals)
                    .switchIfEmpty(Mono.error(new BusinessException(HttpCode.SERVICE_UNAVAILABLE,
                        Messages.SMS_SEND_FAILED)))
                    .doOnNext(ignored -> logger.info(Messages.SMS_CODE_SUCCESS + maskPhone(phone)))
                    .then();
            });
    }

    /**
     * 从 NestJS 返回体中取出平台生成的验证码，状态码非成功或缺少 code 字段时返回 null
     */
    private String extractVerifyCode(Result<?> result) {
        if (result.getCode() != HttpCode.OK || !(result.getData() instanceof Map<?, ?> data)) {
            return null;
        }
        Object code = data.get("code");
        return code == null ? null : code.toString();
    }

    /**
     * 手机号脱敏，日志中只保留前三后四位
     */
    private String maskPhone(String phone) {
        return phone.replaceAll("^(\\d{3})\\d{4}(\\d{4})$", "$1****$2");
    }

}
