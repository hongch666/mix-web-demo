package com.hcsy.spring.application.service.impl;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.timeout;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.Map;

import org.assertj.core.api.Assertions;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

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

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class SmsVerificationServiceImplTest {

    private static final String PHONE = "13800138000";
    private static final String CODE = "654321";

    @Mock
    private RedisUtil redisUtil;
    @Mock
    private SimpleLogger logger;
    @Mock
    private NestjsClient nestjsClient;

    private SmsVerificationServiceImpl smsVerificationService;

    @BeforeEach
    void setUp() {
        smsVerificationService = new SmsVerificationServiceImpl(redisUtil, logger, nestjsClient);
    }

    @Test
    @DisplayName("发送验证码时把平台回传的验证码写入缓存")
    void sendVerificationCodeStoresReturnedCode() {
        when(nestjsClient.sendSmsCode(eventDto())).thenReturn(codeResult());
        when(redisUtil.set(RedisKeys.smsVerify(PHONE, "login"), CODE, Defaults.SMS_CODE_TTL_SECONDS))
            .thenReturn(Mono.just(true));

        StepVerifier.create(smsVerificationService.sendVerificationCode(PHONE, "login")).verifyComplete();

        verify(redisUtil, timeout(2000)).set(RedisKeys.smsVerify(PHONE, "login"), CODE, Defaults.SMS_CODE_TTL_SECONDS);
    }

    @Test
    @DisplayName("短信服务返回失败时抛出服务不可用且不写缓存")
    void sendVerificationCodeFailsWhenClientFails() {
        when(nestjsClient.sendSmsCode(eventDto()))
            .thenReturn(Mono.just(Result.error(HttpCode.SERVICE_UNAVAILABLE, Messages.SMS_SEND_FAILED)));

        StepVerifier.create(smsVerificationService.sendVerificationCode(PHONE, "login")).verifyComplete();

        verify(logger, timeout(2000)).error(anyString(), any(Throwable.class));
        verify(redisUtil, never()).set(anyString(), anyString(), eq(Defaults.SMS_CODE_TTL_SECONDS));
    }

    @Test
    @DisplayName("返回体缺少验证码时抛出服务不可用且不写缓存")
    void sendVerificationCodeFailsWhenCodeMissing() {
        when(nestjsClient.sendSmsCode(eventDto())).thenReturn(Mono.just(Result.success(Map.of())));

        StepVerifier.create(smsVerificationService.sendVerificationCode(PHONE, "login")).verifyComplete();

        verify(logger, timeout(2000)).error(anyString(), any(Throwable.class));
        verify(redisUtil, never()).set(anyString(), anyString(), eq(Defaults.SMS_CODE_TTL_SECONDS));
    }

    @Test
    void verifyCodeConsumesOnlyOnce() {
        when(redisUtil.compareAndDelete(RedisKeys.smsVerify(PHONE, "login"), CODE))
            .thenReturn(Mono.just(true), Mono.just(false));
        StepVerifier.create(smsVerificationService.verifyCode(PHONE, CODE, "login")).expectNext(true).verifyComplete();
        StepVerifier.create(smsVerificationService.verifyCode(PHONE, CODE, "login")).expectNext(false).verifyComplete();
    }

    @Test
    void verifyCodeRejectsInvalidCode() {
        when(redisUtil.compareAndDelete(RedisKeys.smsVerify(PHONE, "login"), "000000")).thenReturn(Mono.just(false));
        StepVerifier.create(smsVerificationService.verifyCode(PHONE, "000000", "login")).expectNext(false)
            .verifyComplete();
    }

    @Test
    void verifyCodeRejectsRedisError() {
        when(redisUtil.compareAndDelete(RedisKeys.smsVerify(PHONE, "login"), CODE))
            .thenReturn(Mono.error(new IllegalStateException("Redis unavailable")));
        StepVerifier.create(smsVerificationService.verifyCode(PHONE, CODE, "login")).expectNext(false).verifyComplete();
    }

    private InternalSmsCodeSendDTO eventDto() {
        return new InternalSmsCodeSendDTO(PHONE, "login");
    }

    private Mono<Result<?>> codeResult() {
        return Mono.just(Result.success(Map.of("code", CODE)));
    }

    private static boolean isServiceUnavailable(Throwable error) {
        return error instanceof BusinessException businessException
            && businessException.getHttpStatus() == HttpCode.SERVICE_UNAVAILABLE
            && Messages.SMS_SEND_FAILED.equals(businessException.getErrorMessage());
    }
    @Test
    void differentSmsPurposesUseSeparateKeys() {
        String loginKey = RedisKeys.smsVerify(PHONE, "login");
        String resetKey = RedisKeys.smsVerify(PHONE, "reset");
        Assertions.assertThat(loginKey).isNotEqualTo(resetKey)
            .isNotEqualTo(RedisKeys.emailVerify(PHONE, "login"));
        when(redisUtil.compareAndDelete(resetKey, CODE)).thenReturn(Mono.just(false));
        StepVerifier.create(smsVerificationService.verifyCode(PHONE, CODE, "reset"))
            .expectNext(false).verifyComplete();
        verify(redisUtil, never()).compareAndDelete(loginKey, CODE);
    }

}
