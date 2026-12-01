package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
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
    @DisplayName("发送验证码写入六位数字并将同一验证码下发给短信服务")
    void sendVerificationCodeStoresCodeAndForwardsIt() {
        ArgumentCaptor<String> codeCaptor = ArgumentCaptor.forClass(String.class);
        when(redisUtil.set(eq(RedisKeys.smsVerify(PHONE)), codeCaptor.capture(),
            eq(Defaults.SMS_CODE_TTL_SECONDS))).thenReturn(Mono.just(true));
        when(nestjsClient.sendSmsCode(any(InternalSmsCodeSendDTO.class))).thenReturn(okResult());

        StepVerifier.create(smsVerificationService.sendVerificationCode(PHONE, "login")).verifyComplete();

        String storedCode = codeCaptor.getValue();
        assertThat(storedCode).matches("\\d{6}");

        ArgumentCaptor<InternalSmsCodeSendDTO> dtoCaptor = ArgumentCaptor
            .forClass(InternalSmsCodeSendDTO.class);
        verify(nestjsClient).sendSmsCode(dtoCaptor.capture());
        InternalSmsCodeSendDTO dto = dtoCaptor.getValue();
        assertThat(dto.getPhone()).isEqualTo(PHONE);
        assertThat(dto.getType()).isEqualTo("login");
        assertThat(dto.getCode()).isEqualTo(storedCode);
        assertThat(dto.getExpireMinutes()).isEqualTo(Defaults.SMS_CODE_TTL_MINUTES);
    }

    @Test
    @DisplayName("短信服务返回失败时清理已写入的验证码并抛出服务不可用")
    void sendVerificationCodeClearsCodeOnDeliveryFailure() {
        when(redisUtil.set(eq(RedisKeys.smsVerify(PHONE)), any(String.class),
            eq(Defaults.SMS_CODE_TTL_SECONDS))).thenReturn(Mono.just(true));
        when(nestjsClient.sendSmsCode(any(InternalSmsCodeSendDTO.class)))
            .thenReturn(Mono.just(Result.error(HttpCode.SERVICE_UNAVAILABLE, Messages.SMS_SEND_FAILED)));
        when(redisUtil.delete(RedisKeys.smsVerify(PHONE))).thenReturn(Mono.just(true));

        StepVerifier.create(smsVerificationService.sendVerificationCode(PHONE, "login"))
            .expectErrorMatches(error -> error instanceof BusinessException businessException
                && businessException.getHttpStatus() == HttpCode.SERVICE_UNAVAILABLE
                && Messages.SMS_SEND_FAILED.equals(businessException.getErrorMessage()))
            .verify();

        verify(redisUtil).delete(RedisKeys.smsVerify(PHONE));
    }

    @Test
    @DisplayName("验证码匹配时消费验证码并返回成功")
    void verifyCodeConsumesMatchedCode() {
        when(redisUtil.get(RedisKeys.smsVerify(PHONE))).thenReturn(Mono.just(CODE));
        when(redisUtil.delete(RedisKeys.smsVerify(PHONE))).thenReturn(Mono.just(true));

        StepVerifier.create(smsVerificationService.verifyCode(PHONE, CODE))
            .expectNext(true)
            .verifyComplete();

        verify(redisUtil).delete(RedisKeys.smsVerify(PHONE));
    }

    @Test
    @DisplayName("验证码不匹配时返回失败且不消费验证码")
    void verifyCodeRejectsMismatchedCode() {
        when(redisUtil.get(RedisKeys.smsVerify(PHONE))).thenReturn(Mono.just(CODE));

        StepVerifier.create(smsVerificationService.verifyCode(PHONE, "000000"))
            .expectNext(false)
            .verifyComplete();

        verify(redisUtil, never()).delete(any(String.class));
    }

    @Test
    @DisplayName("验证码已过期时返回失败")
    void verifyCodeRejectsExpiredCode() {
        when(redisUtil.get(RedisKeys.smsVerify(PHONE))).thenReturn(Mono.empty());

        StepVerifier.create(smsVerificationService.verifyCode(PHONE, CODE))
            .expectNext(false)
            .verifyComplete();
    }

    private Mono<Result<?>> okResult() {
        return Mono.just(Result.success());
    }
}
