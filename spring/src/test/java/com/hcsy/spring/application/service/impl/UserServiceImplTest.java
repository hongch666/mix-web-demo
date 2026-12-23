package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyBoolean;
import static org.mockito.ArgumentMatchers.anyIterable;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.argThat;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.atLeastOnce;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.function.Supplier;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.openapitools.jackson.nullable.JsonNullable;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.EmailVerificationService;
import com.hcsy.spring.application.service.ImageCaptchaService;
import com.hcsy.spring.application.service.SmsVerificationService;
import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.MetricNames;
import com.hcsy.spring.common.constants.RedisKeys;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.CacheUtil;
import com.hcsy.spring.common.utils.PasswordEncryptor;
import com.hcsy.spring.common.utils.RedisUtil;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.config.properties.UserPasswordProperties;
import com.hcsy.spring.entity.dto.AiUserProfileDTO;
import com.hcsy.spring.entity.dto.EmailLoginDTO;
import com.hcsy.spring.entity.dto.GithubTokenExchangeDTO;
import com.hcsy.spring.entity.dto.GithubTokenTicketCreateDTO;
import com.hcsy.spring.entity.dto.GithubUserInternalDTO;
import com.hcsy.spring.entity.dto.LoginDTO;
import com.hcsy.spring.entity.dto.OAuthIdentityDTO;
import com.hcsy.spring.entity.dto.ResetPasswordDTO;
import com.hcsy.spring.entity.dto.SmsLoginDTO;
import com.hcsy.spring.entity.dto.SmsResetPasswordDTO;
import com.hcsy.spring.entity.dto.UserCreateDTO;
import com.hcsy.spring.entity.dto.UserRegisterDTO;
import com.hcsy.spring.entity.dto.UserUpdateDTO;
import com.hcsy.spring.entity.po.Authorization;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.vo.AuthorizationListVO;
import com.hcsy.spring.entity.vo.AuthorizationVO;
import com.hcsy.spring.entity.vo.UserListVO;
import com.hcsy.spring.entity.vo.UserLoginVO;
import com.hcsy.spring.entity.vo.UserVO;
import com.hcsy.spring.infra.repository.AuthorizationRepository;
import com.hcsy.spring.infra.repository.UserRepository;
import com.hcsy.spring.observability.MetricsRecorder;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;
import reactor.util.context.Context;

@ExtendWith(MockitoExtension.class)
class UserServiceImplTest {

    private static final Long USER_ID = 12L;
    private static final String USERNAME = "alice";
    private static final String EMAIL = "alice@example.com";
    private static final String PHONE = "13800138000";
    private static final String CAPTCHA_ID = "captcha-1";
    private static final String CAPTCHA_TEXT = "abcd";
    private static final String PASSWORD_DIGEST = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
    private static final String ENCODED_PASSWORD = "$2a$10$encoded";
    private static final String VERIFICATION_CODE = "123456";

    @Mock
    private UserRepository userRepository;
    @Mock
    private RedisUtil redisUtil;
    @Mock
    private TokenService tokenService;
    @Mock
    private PasswordEncryptor passwordEncryptor;
    @Mock
    private EmailVerificationService emailVerificationService;
    @Mock
    private SmsVerificationService smsVerificationService;
    @Mock
    private ImageCaptchaService imageCaptchaService;
    @Mock
    private ObjectMapper objectMapper;
    @Mock
    private TransactionalOperator transactionalOperator;
    @Mock
    private CacheUtil cacheUtil;
    @Mock
    private MetricsRecorder metricsRecorder;

    @Mock
    private AuthorizationRepository authorizationRepository;

    private UserServiceImpl userService;

    @BeforeEach
    void setUp() {
        userService = new UserServiceImpl(userRepository, redisUtil, tokenService, passwordEncryptor,
            new UserPasswordProperties("Default123"), emailVerificationService, smsVerificationService,
            imageCaptchaService, objectMapper, transactionalOperator, cacheUtil, metricsRecorder,
            authorizationRepository);
        lenient().when(passwordEncryptor.requireSha256Digest(anyString()))
            .thenAnswer(invocation -> invocation.getArgument(0));
        lenient().when(passwordEncryptor.hashPassword(anyString()))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    @Test
    @DisplayName("用户详情组合登录状态与在线设备数")
    void getUserDetailCombinesStatusAndDeviceCount() {
        User user = user(USERNAME);
        user.setPhone(PHONE);
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user));
        when(redisUtil.get(RedisKeys.userStatus(USER_ID))).thenReturn(Mono.just("1"));
        when(tokenService.getUserOnlineDeviceCount(USER_ID)).thenReturn(Mono.just(2L));

        StepVerifier.create(userService.getUserDetail(USER_ID))
            .assertNext(detail -> {
                assertThat(detail.getPhone()).isEqualTo(PHONE);
                assertThat(detail.getLoginStatus()).isEqualTo(1);
                assertThat(detail.getOnlineDeviceCount()).isEqualTo(2L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("仅剩待解绑的 OAuth 凭证时拒绝解绑")
    void rejectsRemovalOfLastOAuthCredential() {
        User account = user(USERNAME);
        account.setPassword(null);
        account.setEmail(null);
        account.setPhone(null);
        Authorization github = new Authorization();
        github.setProvider("github");
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(account));
        when(authorizationRepository.findByUserIdOrderByProvider(USER_ID)).thenReturn(Flux.just(github));
        stubTransactional();

        StepVerifier.create(userService.unbindOAuthAccount(USER_ID, "github"))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.CONFLICT, Messages.OAUTH_UNBIND_LAST_CREDENTIAL))
            .verify();

        verify(authorizationRepository, never()).save(github);
    }

    @Test
    @DisplayName("强制下线不存在的用户不操作会话")
    void forceLogoutUserSkipsUnknownUser() {
        when(userRepository.findById(USER_ID)).thenReturn(Mono.empty());

        StepVerifier.create(userService.forceLogoutUser(USER_ID)).expectNext(false).verifyComplete();

        verify(tokenService, never()).forceLogoutUser(anyLong());
    }

    @Test
    @DisplayName("强制下线存在的用户时撤销所有会话")
    void forceLogoutUserRevokesExistingUserSessions() {
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(tokenService.forceLogoutUser(USER_ID)).thenReturn(Mono.empty());

        StepVerifier.create(userService.forceLogoutUser(USER_ID)).expectNext(true).verifyComplete();

        verify(tokenService).forceLogoutUser(USER_ID);
    }

    @Test
    @DisplayName("踢出其他设备后返回移除数与剩余设备数")
    void kickOtherDevicesReturnsSessionCounts() {
        when(tokenService.removeOtherSessions(USER_ID, "token")).thenReturn(Mono.just(2));
        when(tokenService.getUserOnlineDeviceCount(USER_ID)).thenReturn(Mono.just(1L));

        StepVerifier.create(userService.kickOtherDevices(USER_ID, "token"))
            .assertNext(result -> {
                assertThat(result.getUserId()).isEqualTo(USER_ID);
                assertThat(result.getRemovedSessionCount()).isEqualTo(2);
                assertThat(result.getOnlineDeviceCount()).isEqualTo(1L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("发送验证码时拒绝无效邮箱和不支持的用途")
    void sendVerificationCodeRejectsInvalidInput() {
        StepVerifier.create(userService.sendVerificationCode("bad-email", "register"))
            .expectNext(UserService.EmailCodeSendOutcome.INVALID_EMAIL)
            .verifyComplete();
        StepVerifier.create(userService.sendVerificationCode(EMAIL, "other"))
            .expectNext(UserService.EmailCodeSendOutcome.INVALID_TYPE)
            .verifyComplete();

        verify(userRepository, never()).findByEmail(anyString());
        verify(emailVerificationService, never()).sendVerificationCode(anyString(), anyString());
    }

    @Test
    @DisplayName("注册用途邮箱已存在时不发送验证码")
    void sendVerificationCodeRejectsExistingRegistrationEmail() {
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.just(user(USERNAME)));

        StepVerifier.create(userService.sendVerificationCode(EMAIL, "register"))
            .expectNext(UserService.EmailCodeSendOutcome.EMAIL_EXISTS)
            .verifyComplete();

        verify(emailVerificationService, never()).sendVerificationCode(anyString(), anyString());
    }

    @Test
    @DisplayName("登录用途邮箱不存在时不发送验证码")
    void sendVerificationCodeRejectsMissingLoginEmail() {
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.empty());

        StepVerifier.create(userService.sendVerificationCode(EMAIL, "login"))
            .expectNext(UserService.EmailCodeSendOutcome.EMAIL_NOT_FOUND)
            .verifyComplete();

        verify(emailVerificationService, never()).sendVerificationCode(anyString(), anyString());
    }

    @Test
    @DisplayName("登录用途邮箱存在时发送验证码")
    void sendVerificationCodeSendsForExistingLoginEmail() {
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.just(user(USERNAME)));
        when(emailVerificationService.sendVerificationCode(EMAIL, "login")).thenReturn(Mono.empty());

        StepVerifier.create(userService.sendVerificationCode(EMAIL, "login"))
            .expectNext(UserService.EmailCodeSendOutcome.SENT)
            .verifyComplete();

        verify(emailVerificationService).sendVerificationCode(EMAIL, "login");
    }

    @Test
    @DisplayName("登录时图形验证码错误直接拒绝且不校验密码与会话")
    void loginRejectsInvalidCaptcha() {
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(false));
        when(userRepository.findByName(USERNAME)).thenReturn(Mono.empty());

        StepVerifier.create(userService.login(loginDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED,
                Messages.IMAGE_CAPTCHA_INVALID))
            .verify();

        verify(passwordEncryptor, never()).matchPassword(anyString(), anyString());
        verify(tokenService, never()).createLoginSession(any(), anyString());
    }

    @Test
    @DisplayName("登录时用户不存在返回未授权且不校验密码")
    void loginRejectsUnknownUser() {
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(true));
        when(userRepository.findByName(USERNAME)).thenReturn(Mono.empty());

        StepVerifier.create(userService.login(loginDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.LOGIN))
            .verify();

        verify(passwordEncryptor, never()).matchPassword(anyString(), anyString());
    }

    @Test
    @DisplayName("GitHub 账号按普通密码校验规则处理")
    void loginValidatesGithubAccountPasswordLikeOtherAccounts() {
        User user = user(USERNAME);
        user.setAuthProvider("github");
        user.setPassword(Defaults.HIDE_PASSWORD);
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(true));
        when(userRepository.findByName(USERNAME)).thenReturn(Mono.just(user));
        when(tokenService.createLoginSession(USER_ID, USERNAME)).thenReturn(Mono.empty());

        StepVerifier.create(userService.login(loginDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED,
                Messages.LOGIN))
            .verify();

        verify(passwordEncryptor).matchPassword(anyString(), eq(Defaults.HIDE_PASSWORD));
    }

    @Test
    @DisplayName("登录成功后创建会话、清理验证码并刷新最后登录时间")
    void loginCreatesSessionAndClearsCaptcha() {
        User user = user(USERNAME);
        user.setPassword(ENCODED_PASSWORD);
        UserLoginVO login = UserLoginVO.builder().accessToken("access-token").userId(USER_ID).build();
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(true));
        when(userRepository.findByName(USERNAME)).thenReturn(Mono.just(user));
        when(passwordEncryptor.matchPassword(PASSWORD_DIGEST, ENCODED_PASSWORD)).thenReturn(true);
        when(tokenService.createLoginSession(USER_ID, USERNAME)).thenReturn(Mono.just(login));
        stubTransactional();
        when(userRepository.save(any(User.class))).thenReturn(Mono.just(user));
        stubUserCacheEviction();
        when(imageCaptchaService.deleteCaptcha(CAPTCHA_ID)).thenReturn(Mono.empty());

        StepVerifier.create(userService.login(loginDTO()))
            .assertNext(result -> assertThat(result.getAccessToken()).isEqualTo("access-token"))
            .verifyComplete();

        verify(imageCaptchaService).deleteCaptcha(CAPTCHA_ID);
        verify(userRepository).save(any(User.class));
        assertThat(user.getLastLoginAt()).isNotNull();
    }

    @Test
    @DisplayName("密码不匹配时登录返回未授权")
    void loginRejectsWrongPassword() {
        User user = user(USERNAME);
        user.setPassword(ENCODED_PASSWORD);
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(true));
        when(userRepository.findByName(USERNAME)).thenReturn(Mono.just(user));
        when(passwordEncryptor.matchPassword(PASSWORD_DIGEST, ENCODED_PASSWORD)).thenReturn(false);
        when(tokenService.createLoginSession(USER_ID, USERNAME)).thenReturn(Mono.empty());

        StepVerifier.create(userService.login(loginDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.LOGIN))
            .verify();

        verify(passwordEncryptor).matchPassword(PASSWORD_DIGEST, ENCODED_PASSWORD);
    }

    @Test
    @DisplayName("邮箱登录时图形验证码错误优先拒绝")
    void emailLoginRejectsInvalidCaptcha() {
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(false));
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "login")).thenReturn(Mono.just(true));

        StepVerifier.create(userService.emailLogin(emailLoginDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED,
                Messages.IMAGE_CAPTCHA_INVALID))
            .verify();

        verify(emailVerificationService, never()).markEmailAsVerified(anyString());
    }

    @Test
    @DisplayName("邮箱登录时邮箱验证码错误返回未授权")
    void emailLoginRejectsInvalidEmailCode() {
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(true));
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "login")).thenReturn(Mono.just(false));

        StepVerifier.create(userService.emailLogin(emailLoginDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.VERIFY_CODE))
            .verify();

        verify(tokenService, never()).createLoginSession(any(), anyString());
    }

    @Test
    @DisplayName("短信验证码 login 场景不校验手机号是否已绑定")
    void sendSmsCodeForLoginSkipsPhoneExistenceCheck() {
        when(smsVerificationService.sendVerificationCode(PHONE, "login")).thenReturn(Mono.empty());

        StepVerifier.create(userService.sendSmsVerificationCode(PHONE, "login"))
            .expectNext(UserService.SmsCodeSendOutcome.SENT)
            .verifyComplete();

        verify(userRepository, never()).findByPhone(anyString());
    }

    @Test
    @DisplayName("短信验证码 reset 场景手机号未绑定返回未绑定状态")
    void sendSmsCodeForResetRejectsUnboundPhone() {
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.empty());

        StepVerifier.create(userService.sendSmsVerificationCode(PHONE, "reset"))
            .expectNext(UserService.SmsCodeSendOutcome.PHONE_NOT_FOUND)
            .verifyComplete();

        verify(smsVerificationService, never()).sendVerificationCode(anyString(), anyString());
    }

    @Test
    @DisplayName("短信验证码手机号格式非法时直接拒绝")
    void sendSmsCodeRejectsInvalidPhone() {
        StepVerifier.create(userService.sendSmsVerificationCode("12345", "login"))
            .expectNext(UserService.SmsCodeSendOutcome.INVALID_PHONE)
            .verifyComplete();

        verify(smsVerificationService, never()).sendVerificationCode(anyString(), anyString());
    }

    @Test
    @DisplayName("手机号登录时验证码正确且手机号不存在则自动建号并登录")
    void smsLoginCreatesUserWhenPhoneAbsent() {
        UserLoginVO login = UserLoginVO.builder().accessToken("access-token").userId(USER_ID).build();
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(true));
        when(smsVerificationService.verifyCode(PHONE, VERIFICATION_CODE, "login")).thenReturn(Mono.just(true));
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.empty());
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        stubTransactional();
        stubUserCacheEviction();
        when(redisUtil.set(anyString(), anyString())).thenReturn(Mono.just(true));
        when(tokenService.createLoginSession(any(), anyString())).thenReturn(Mono.just(login));
        when(imageCaptchaService.deleteCaptcha(CAPTCHA_ID)).thenReturn(Mono.empty());

        StepVerifier.create(userService.smsLogin(smsLoginDTO()))
            .assertNext(result -> assertThat(result.getAccessToken()).isEqualTo("access-token"))
            .verifyComplete();

        verify(userRepository, atLeastOnce()).save(argThat(user -> PHONE.equals(user.getPhone())
            && Defaults.PHONE_USER_NAME_PREFIX.concat(PHONE).equals(user.getName())
            && "phone".equals(user.getAuthProvider())));
        verify(imageCaptchaService).deleteCaptcha(CAPTCHA_ID);
    }

    @Test
    @DisplayName("手机号登录时短信验证码错误返回未授权且不建号")
    void smsLoginRejectsInvalidSmsCode() {
        when(imageCaptchaService.verifyCaptcha(CAPTCHA_ID, CAPTCHA_TEXT)).thenReturn(Mono.just(true));
        when(smsVerificationService.verifyCode(PHONE, VERIFICATION_CODE, "login")).thenReturn(Mono.just(false));

        StepVerifier.create(userService.smsLogin(smsLoginDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED,
                Messages.SMS_VERIFY_CODE))
            .verify();

        verify(userRepository, never()).save(any(User.class));
        verify(tokenService, never()).createLoginSession(any(), anyString());
    }

    @Test
    @DisplayName("注册时邮箱已存在返回冲突且不落库")
    void registerRejectsExistingEmail() {
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.just(user(USERNAME)));
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "register")).thenReturn(Mono.just(true));

        StepVerifier.create(userService.registerUser(registerDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, Messages.EMAIL_REGISTER))
            .verify();

        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    @DisplayName("注册时验证码无效返回未授权且不落库")
    void registerRejectsInvalidCode() {
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.empty());
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "register")).thenReturn(Mono.just(false));

        StepVerifier.create(userService.registerUser(registerDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.VERIFY_CODE))
            .verify();

        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    @DisplayName("注册成功时加密密码并按普通用户与本地来源落库")
    void registerEncryptsPasswordAndPersistsNormalUser() {
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.empty());
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "register")).thenReturn(Mono.just(true));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(redisUtil.set(anyString(), anyString())).thenReturn(Mono.just(true));
        stubUserCacheEviction();
        when(emailVerificationService.markEmailAsVerified(EMAIL)).thenReturn(Mono.empty());

        StepVerifier.create(userService.registerUser(registerDTO()))
            .assertNext(saved -> {
                assertThat(saved.getId()).isEqualTo(USER_ID);
                assertThat(saved.getPassword()).isEqualTo(ENCODED_PASSWORD);
                assertThat(saved.getRole()).isEqualTo("user");
                assertThat(saved.getAuthProvider()).isEqualTo("local");
            })
            .verifyComplete();

        verify(passwordEncryptor).encryptPassword(PASSWORD_DIGEST);
        verify(emailVerificationService).markEmailAsVerified(EMAIL);
    }

    @Test
    @DisplayName("注册时邮箱与密码省略则跳过邮箱校验并使用默认密码")
    void registerWithoutEmailUsesDefaultPassword() {
        UserRegisterDTO dto = registerDTO();
        dto.setEmail(null);
        dto.setPassword(null);
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.registerUser(dto))
            .assertNext(saved -> {
                assertThat(saved.getPassword()).isEqualTo(ENCODED_PASSWORD);
                assertThat(saved.getEmail()).isNull();
            })
            .verifyComplete();

        verify(userRepository, never()).findByEmail(anyString());
        verify(emailVerificationService, never()).verifyCode(anyString(), anyString(), anyString());
        verify(emailVerificationService, never()).markEmailAsVerified(anyString());
        verify(passwordEncryptor).hashPassword("Default123");
    }

    @Test
    @DisplayName("批量删除时空入参直接完成且不开启事务")
    void deleteUsersByIdsSkipsEmptyInput() {
        StepVerifier.create(userService.deleteUsersAndStatusByIds(List.of())).verifyComplete();
        StepVerifier.create(userService.deleteUsersAndStatusByIds(null)).verifyComplete();

        verify(transactionalOperator, never()).transactional(any(Mono.class));
        verify(userRepository, never()).deleteAllById(anyIterable());
    }

    @Test
    @DisplayName("批量删除时存在不存在的用户则整体拒绝")
    void deleteUsersByIdsRejectsPartiallyMissingUsers() {
        when(userRepository.findAllById(List.of(1L, 2L))).thenReturn(Flux.just(user(USERNAME)));
        when(userRepository.deleteAllById(List.of(1L, 2L))).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(userService.deleteUsersAndStatusByIds(List.of(1L, 2L)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USERS))
            .verify();

        verify(userRepository).findAllById(List.of(1L, 2L));
    }

    @Test
    @DisplayName("批量删除时去重并跳过空 ID")
    void deleteUsersByIdsNormalizesInput() {
        when(userRepository.findAllById(List.of(1L, 2L))).thenReturn(Flux.just(user(USERNAME), user(USERNAME)));
        stubTransactional();
        when(userRepository.findByIdForUpdate(anyLong())).thenReturn(Mono.just(user(USERNAME)));
        when(authorizationRepository.markDeletedByUserIds(List.of(1L, 2L))).thenReturn(Mono.just(0));
        when(userRepository.deleteAllById(List.of(1L, 2L))).thenReturn(Mono.empty());
        when(redisUtil.delete(anyString())).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.deleteUsersAndStatusByIds(Arrays.asList(1L, null, 2L, 1L))).verifyComplete();

        verify(userRepository).deleteAllById(List.of(1L, 2L));
    }

    @Test
    @DisplayName("管理员判定对空 ID、管理员、普通用户与不存在用户分别返回预期结果")
    void isAdminUserCoversNullAdminNormalAndMissing() {
        StepVerifier.create(userService.isAdminUser(null)).expectNext(false).verifyComplete();
        verify(userRepository, never()).findById(anyLong());

        when(userRepository.findById(1L)).thenReturn(Mono.just(userWithRole("admin")));
        when(userRepository.findById(2L)).thenReturn(Mono.just(userWithRole("user")));
        when(userRepository.findById(3L)).thenReturn(Mono.empty());

        StepVerifier.create(userService.isAdminUser(1L)).expectNext(true).verifyComplete();
        StepVerifier.create(userService.isAdminUser(2L)).expectNext(false).verifyComplete();
        StepVerifier.create(userService.isAdminUser(3L)).expectNext(false).verifyComplete();
    }

    @Test
    @DisplayName("登录状态按 Redis 值映射为 1、0 与默认 0")
    void getUserLoginStatusMapsStoredValue() {
        when(redisUtil.get(RedisKeys.userStatus(1L))).thenReturn(Mono.just("1"));
        when(redisUtil.get(RedisKeys.userStatus(2L))).thenReturn(Mono.just("0"));
        when(redisUtil.get(RedisKeys.userStatus(3L))).thenReturn(Mono.empty());

        StepVerifier.create(userService.getUserLoginStatus(1L)).expectNext(1).verifyComplete();
        StepVerifier.create(userService.getUserLoginStatus(2L)).expectNext(0).verifyComplete();
        StepVerifier.create(userService.getUserLoginStatus(3L)).expectNext(0).verifyComplete();
    }

    @Test
    @DisplayName("用户名与邮箱为空时不查询数据库")
    void findBlankUsernameAndEmailReturnsEmpty() {
        StepVerifier.create(userService.findByUsername("  ")).verifyComplete();
        StepVerifier.create(userService.findByEmail(null)).verifyComplete();

        verify(userRepository, never()).findByName(anyString());
        verify(userRepository, never()).findByEmail(anyString());
    }

    @Test
    @DisplayName("增量同步按时间戳查询并转换为同步视图对象")
    void getNeo4jSyncUsersUsesUpdateAtWhenProvided() {
        LocalDateTime after = LocalDateTime.parse("2026-01-01T00:00:00");
        when(userRepository.findByUpdateAtAfter(after)).thenReturn(Flux.just(user(USERNAME)));

        StepVerifier.create(userService.getNeo4jSyncUsers("2026-01-01T00:00:00"))
            .assertNext(list -> {
                assertThat(list).hasSize(1);
                assertThat(list.get(0).getName()).isEqualTo(USERNAME);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("重置密码目标为当前用户时保留当前令牌只踢其他设备")
    void resetPasswordKeepsCurrentSessionForSameUser() {
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "reset")).thenReturn(Mono.just(true));
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.just(user(USERNAME)));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(tokenService.removeOtherSessions(USER_ID, "current-token")).thenReturn(Mono.just(1));

        StepVerifier.create(userService.resetPassword(resetPasswordDTO(), USER_ID, "current-token"))
            .verifyComplete();

        verify(tokenService).removeOtherSessions(USER_ID, "current-token");
        verify(tokenService, never()).forceLogoutUser(anyLong());
    }

    @Test
    @DisplayName("重置密码目标非当前用户时撤销其全部会话")
    void resetPasswordForceLogsOutDifferentUser() {
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "reset")).thenReturn(Mono.just(true));
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.just(user(USERNAME)));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(tokenService.forceLogoutUser(USER_ID)).thenReturn(Mono.empty());

        StepVerifier.create(userService.resetPassword(resetPasswordDTO(), 99L, "current-token"))
            .verifyComplete();

        verify(tokenService).forceLogoutUser(USER_ID);
        verify(tokenService, never()).removeOtherSessions(anyLong(), anyString());
    }

    @Test
    void resetPasswordRejectsUnknownEmail() {
        when(emailVerificationService.verifyCode(EMAIL, VERIFICATION_CODE, "reset")).thenReturn(Mono.just(true));
        when(userRepository.findByEmail(EMAIL)).thenReturn(Mono.empty());

        StepVerifier.create(userService.resetPassword(resetPasswordDTO(), USER_ID, "current-token"))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USER))
            .verify();

        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    void resetPasswordBySmsRejectsUnboundPhone() {
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.empty());

        StepVerifier.create(userService.resetPasswordBySms(smsResetPasswordDTO(), USER_ID, "current-token"))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.PHONE_UNREGISTER))
            .verify();

        verify(smsVerificationService, never()).verifyCode(anyString(), anyString(), anyString());
        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    void resetPasswordBySmsRejectsInvalidCode() {
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.just(user(USERNAME)));
        when(smsVerificationService.verifyCode(PHONE, VERIFICATION_CODE, "reset")).thenReturn(Mono.just(false));

        StepVerifier.create(userService.resetPasswordBySms(smsResetPasswordDTO(), USER_ID, "current-token"))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.SMS_VERIFY_CODE))
            .verify();

        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    void resetPasswordBySmsSavesEncryptedPasswordAndRevokesOtherSessions() {
        User user = user(USERNAME);
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.just(user));
        when(smsVerificationService.verifyCode(PHONE, VERIFICATION_CODE, "reset")).thenReturn(Mono.just(true));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(user)).thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(tokenService.removeOtherSessions(USER_ID, "current-token")).thenReturn(Mono.just(1));

        StepVerifier.create(userService.resetPasswordBySms(smsResetPasswordDTO(), USER_ID, "current-token"))
            .verifyComplete();

        assertThat(user.getPassword()).isEqualTo(ENCODED_PASSWORD);
        verify(tokenService).removeOtherSessions(USER_ID, "current-token");
    }

    @Test
    @DisplayName("管理员重置指定用户密码且目标为本人时保留当前令牌")
    void resetUserPasswordKeepsCurrentSessionForSameUser() {
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(tokenService.removeOtherSessions(USER_ID, "current-token")).thenReturn(Mono.just(1));

        StepVerifier.create(userService.resetUserPassword(USER_ID, USER_ID, "current-token", null))
            .verifyComplete();

        verify(tokenService).removeOtherSessions(USER_ID, "current-token");
        verify(tokenService, never()).forceLogoutUser(anyLong());
    }

    @Test
    @DisplayName("管理员重置指定用户密码且目标非本人时撤销其全部会话")
    void resetUserPasswordForceLogsOutDifferentUser() {
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(tokenService.forceLogoutUser(USER_ID)).thenReturn(Mono.empty());

        StepVerifier.create(userService.resetUserPassword(USER_ID, 99L, "current-token", null))
            .verifyComplete();

        verify(tokenService).forceLogoutUser(USER_ID);
        verify(tokenService, never()).removeOtherSessions(anyLong(), anyString());
    }

    @Test
    @DisplayName("管理员指定摘要重置密码时按摘要加密而不使用配置密码")
    void resetUserPasswordUsesSpecifiedDigest() {
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(tokenService.forceLogoutUser(USER_ID)).thenReturn(Mono.empty());

        StepVerifier.create(userService.resetUserPassword(USER_ID, 99L, "current-token", PASSWORD_DIGEST))
            .verifyComplete();

        verify(passwordEncryptor).requireSha256Digest(PASSWORD_DIGEST);
        verify(passwordEncryptor, never()).hashPassword(anyString());
    }

    @Test
    @DisplayName("管理员重置全部用户密码后使全部旧会话失效且保留当前令牌")
    void resetAllPasswordsInvalidatesAllSessions() {
        User other = user(USERNAME);
        other.setId(99L);
        when(userRepository.count()).thenReturn(Mono.just(2L));
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        when(userRepository.updateAllPasswords(ENCODED_PASSWORD)).thenReturn(Mono.just(2));
        when(userRepository.findAllIdAndName()).thenReturn(Flux.just(user(USERNAME), other));
        when(tokenService.removeOtherSessions(USER_ID, "current-token")).thenReturn(Mono.just(1));
        when(tokenService.forceLogoutUser(99L)).thenReturn(Mono.empty());

        StepVerifier.create(userService.resetAllPasswords(USER_ID, "current-token", null))
            .verifyComplete();

        verify(tokenService).removeOtherSessions(USER_ID, "current-token");
        verify(tokenService).forceLogoutUser(99L);
    }

    @Test
    void sendBindingCodesDoesNotRequireTheContactsToBeRegistered() {
        when(emailVerificationService.sendVerificationCode(EMAIL, "bind")).thenReturn(Mono.empty());
        when(smsVerificationService.sendVerificationCode(PHONE, "bind")).thenReturn(Mono.empty());

        StepVerifier.create(userService.sendVerificationCode(EMAIL, "bind"))
            .expectNext(UserService.EmailCodeSendOutcome.SENT).verifyComplete();
        StepVerifier.create(userService.sendSmsVerificationCode(PHONE, "bind"))
            .expectNext(UserService.SmsCodeSendOutcome.SENT).verifyComplete();
    }

    @Test
    void bindEmailReplacesExistingEmailAfterBindCode() {
        String email = "new@example.com";
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.findByEmail(email)).thenReturn(Mono.empty());
        when(emailVerificationService.verifyCode(email, VERIFICATION_CODE, "bind")).thenReturn(Mono.just(true));
        when(userRepository.updateEmail(USER_ID, email)).thenReturn(Mono.just(1));
        stubUserCacheEviction();

        StepVerifier.create(userService.bindEmail(USER_ID, email, VERIFICATION_CODE)).verifyComplete();

        verify(userRepository).updateEmail(USER_ID, email);
    }

    @Test
    void bindPhoneRejectsContactOwnedByAnotherUser() {
        User owner = user(USERNAME);
        owner.setId(USER_ID + 1);
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.just(owner));

        StepVerifier.create(userService.bindPhone(USER_ID, PHONE, VERIFICATION_CODE))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, Messages.PHONE_ALREADY_BOUND))
            .verify();

        verify(smsVerificationService, never()).verifyCode(anyString(), anyString(), anyString());
        verify(userRepository, never()).updatePhone(USER_ID, PHONE);
    }

    @Test
    void bindPhoneRejectsCodeMissingFromBindPurpose() {
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.empty());
        when(smsVerificationService.verifyCode(PHONE, VERIFICATION_CODE, "bind")).thenReturn(Mono.just(false));

        StepVerifier.create(userService.bindPhone(USER_ID, PHONE, VERIFICATION_CODE))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.SMS_VERIFY_CODE))
            .verify();

        verify(userRepository, never()).updatePhone(USER_ID, PHONE);
    }

    @Test
    void bindPhoneMapsConcurrentUniqueKeyConflict() {
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.empty());
        when(smsVerificationService.verifyCode(PHONE, VERIFICATION_CODE, "bind")).thenReturn(Mono.just(true));
        when(userRepository.updatePhone(USER_ID, PHONE))
            .thenReturn(Mono.error(new DuplicateKeyException("uk_user_phone")));

        StepVerifier.create(userService.bindPhone(USER_ID, PHONE, VERIFICATION_CODE))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, Messages.PHONE_ALREADY_BOUND))
            .verify();
    }

    @Test
    void adminCanUpdateEmailWithoutChangingPhone() {
        UserUpdateDTO dto = profileUpdate();
        dto.setEmail(JsonNullable.of("new@example.com"));
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.findById(99L)).thenReturn(Mono.just(userWithRole("admin")));
        when(userRepository.updateProfile(USER_ID, USERNAME, 20, null, null, null, "", "new@example.com", null,
            true, false)).thenReturn(Mono.just(1));
        stubUserCacheEviction();

        StepVerifier.create(userService.updateUserInfo(dto, 99L)).verifyComplete();

        verify(userRepository).updateProfile(USER_ID, USERNAME, 20, null, null, null, "", "new@example.com", null,
            true, false);
    }

    @Test
    void adminCanClearEmailAndPhoneWithExplicitNull() {
        UserUpdateDTO dto = profileUpdate();
        dto.setEmail(JsonNullable.of(null));
        dto.setPhone(JsonNullable.of(null));
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.findById(99L)).thenReturn(Mono.just(userWithRole("admin")));
        when(userRepository.updateProfile(USER_ID, USERNAME, 20, null, null, null, "", null, null, true, true))
            .thenReturn(Mono.just(1));
        stubUserCacheEviction();

        StepVerifier.create(userService.updateUserInfo(dto, 99L)).verifyComplete();

        verify(userRepository).updateProfile(USER_ID, USERNAME, 20, null, null, null, "", null, null, true, true);
    }

    @Test
    void adminCanSetEmptyEmailAsNormalValue() {
        UserUpdateDTO dto = profileUpdate();
        dto.setEmail(JsonNullable.of(""));
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.findById(99L)).thenReturn(Mono.just(userWithRole("admin")));
        when(userRepository.updateProfile(USER_ID, USERNAME, 20, null, null, null, "", "", null, true, false))
            .thenReturn(Mono.just(1));
        stubUserCacheEviction();

        StepVerifier.create(userService.updateUserInfo(dto, 99L)).verifyComplete();

        verify(userRepository).updateProfile(USER_ID, USERNAME, 20, null, null, null, "", "", null, true, false);
    }

    @Test
    void selfUpdateCannotSetPhonePasswordOrGrantAdminRole() {
        UserUpdateDTO dto = profileUpdate();
        dto.setPhone(JsonNullable.of(PHONE));
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(userWithRole("user")));

        StepVerifier.create(userService.updateUserInfo(dto, USER_ID))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.FORBIDDEN, Messages.USER_ADMIN_FIELDS_FORBIDDEN))
            .verify();

        dto.setPhone(JsonNullable.of(""));
        StepVerifier.create(userService.updateUserInfo(dto, USER_ID))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.FORBIDDEN, Messages.USER_ADMIN_FIELDS_FORBIDDEN))
            .verify();

        dto.setPhone(JsonNullable.undefined());
        dto.setEmail(JsonNullable.of(""));
        StepVerifier.create(userService.updateUserInfo(dto, USER_ID))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.FORBIDDEN, Messages.USER_ADMIN_FIELDS_FORBIDDEN))
            .verify();

        dto.setEmail(JsonNullable.of(null));
        StepVerifier.create(userService.updateUserInfo(dto, USER_ID))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.FORBIDDEN, Messages.USER_ADMIN_FIELDS_FORBIDDEN))
            .verify();

        dto.setEmail(JsonNullable.undefined());
        dto.setPassword(PASSWORD_DIGEST);
        StepVerifier.create(userService.updateUserInfo(dto, USER_ID))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.FORBIDDEN, Messages.USER_ADMIN_FIELDS_FORBIDDEN))
            .verify();

        dto.setPassword(null);
        dto.setRole("admin");
        StepVerifier.create(userService.updateUserInfo(dto, USER_ID))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.FORBIDDEN, Messages.USER_ADMIN_FIELDS_FORBIDDEN))
            .verify();
    }

    @Test
    @DisplayName("AI 用户名作为稳定展示标识，管理员也不能改名")
    void adminCannotRenameAiUser() {
        UserUpdateDTO dto = profileUpdate();
        dto.setName("Claude-Renamed");
        User aiUser = user("Claude");
        aiUser.setRole(Defaults.AI_ROLE);
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(aiUser));

        StepVerifier.create(userService.updateUserInfo(dto, 99L))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.FORBIDDEN, Messages.AI_USERNAME_IMMUTABLE))
            .verify();

        verify(userRepository, never()).findById(99L);
        verify(userRepository, never()).updateProfile(anyLong(), anyString(), any(), any(), any(), any(),
            anyString(), any(), any(), anyBoolean(), anyBoolean());
    }

    @Test
    @DisplayName("AI 用户保留用户名时允许管理员更新其他资料")
    void adminCanUpdateAiUserProfileWhenNameUnchanged() {
        UserUpdateDTO dto = profileUpdate();
        User aiUser = user(USERNAME);
        aiUser.setRole(Defaults.AI_ROLE);
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(aiUser));
        when(userRepository.findById(99L)).thenReturn(Mono.just(userWithRole("admin")));
        when(userRepository.updateProfile(USER_ID, USERNAME, 20, null, null, null, "", null, null, false, false))
            .thenReturn(Mono.just(1));
        stubUserCacheEviction();

        StepVerifier.create(userService.updateUserInfo(dto, 99L)).verifyComplete();

        verify(userRepository).updateProfile(USER_ID, USERNAME, 20, null, null, null, "", null, null, false, false);
    }

    @Test
    void createUserPersistsEmailAndOptionalPhone() {
        UserCreateDTO dto = new UserCreateDTO();
        dto.setName(USERNAME);
        dto.setEmail(EMAIL);
        dto.setPhone(PHONE);
        dto.setPassword(PASSWORD_DIGEST);
        when(passwordEncryptor.encryptPassword(PASSWORD_DIGEST)).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.createUser(dto))
            .assertNext(saved -> {
                assertThat(saved.getEmail()).isEqualTo(EMAIL);
                assertThat(saved.getPhone()).isEqualTo(PHONE);
                assertThat(saved.getPassword()).isEqualTo(ENCODED_PASSWORD);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("查询他人用户详情时不加载绑定列表")
    void getUserDetailForOtherUserSkipsAuthorizations() {
        User user = user(USERNAME);
        user.setPhone(PHONE);
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user));
        when(redisUtil.get(RedisKeys.userStatus(USER_ID))).thenReturn(Mono.empty());
        when(tokenService.getUserOnlineDeviceCount(USER_ID)).thenReturn(Mono.just(0L));

        StepVerifier.create(userService.getUserDetail(USER_ID)
            .contextWrite(Context.of(UserContext.CONTEXT_KEY_USER_ID, USER_ID + 1)))
            .assertNext(detail -> {
                assertThat(detail.getAuthorizations()).isEmpty();
                assertThat(detail.getLoginStatus()).isZero();
            })
            .verifyComplete();

        verify(authorizationRepository, never()).findByUserIdOrderByProvider(anyLong());
    }

    @Test
    @DisplayName("短信验证码拒绝空手机号与不支持的用途")
    void sendSmsCodeRejectsNullPhoneAndInvalidType() {
        StepVerifier.create(userService.sendSmsVerificationCode(null, "login"))
            .expectNext(UserService.SmsCodeSendOutcome.INVALID_PHONE)
            .verifyComplete();
        StepVerifier.create(userService.sendSmsVerificationCode(PHONE, "other"))
            .expectNext(UserService.SmsCodeSendOutcome.INVALID_TYPE)
            .verifyComplete();
        when(smsVerificationService.sendVerificationCode(PHONE, "bind")).thenReturn(Mono.empty());
        StepVerifier.create(userService.sendSmsVerificationCode(PHONE, "bind"))
            .expectNext(UserService.SmsCodeSendOutcome.SENT)
            .verifyComplete();
        verify(smsVerificationService).sendVerificationCode(PHONE, "bind");
    }

    @Test
    @DisplayName("复位短信验证码在手机号已绑定时发送")
    void sendSmsCodeForResetSendsWhenPhoneBound() {
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.just(user(USERNAME)));
        when(smsVerificationService.sendVerificationCode(PHONE, "reset")).thenReturn(Mono.empty());

        StepVerifier.create(userService.sendSmsVerificationCode(PHONE, "reset"))
            .expectNext(UserService.SmsCodeSendOutcome.SENT)
            .verifyComplete();
        verify(smsVerificationService).sendVerificationCode(PHONE, "reset");
    }

    @Test
    @DisplayName("手机号查询空值直接返回空且非空委托仓储")
    void findByPhoneHandlesBlankAndPresent() {
        when(userRepository.findByPhone(PHONE)).thenReturn(Mono.just(user(USERNAME)));

        StepVerifier.create(userService.findByPhone("  ")).verifyComplete();
        StepVerifier.create(userService.findByPhone(PHONE))
            .assertNext(user -> assertThat(user.getName()).isEqualTo(USERNAME))
            .verifyComplete();
    }

    @Test
    @DisplayName("按用户名列表查询支持空条件返回全部与名称过滤")
    void listAllUserByUsernameHandlesBlankAndFilter() {
        when(userRepository.findAll()).thenReturn(Flux.just(user("bob")));
        when(userRepository.findByNameContaining("ali")).thenReturn(Flux.just(user(USERNAME)));

        StepVerifier.create(userService.listAllUserByUsername(null))
            .assertNext(user -> assertThat(user.getName()).isEqualTo("bob"))
            .verifyComplete();
        StepVerifier.create(userService.listAllUserByUsername("ali"))
            .assertNext(user -> assertThat(user.getName()).isEqualTo(USERNAME))
            .verifyComplete();
    }

    @Test
    @DisplayName("用户列表为空时返回空分页且不读取状态")
    void listUsersWithFilterReturnsEmptyForNoUsers() {
        when(userRepository.findByRoleNotOrderByIdAsc(Defaults.AI_ROLE)).thenReturn(Flux.empty());

        StepVerifier.create(userService.listUsersWithFilter(1, 10, null))
            .assertNext(page -> {
                assertThat(page.getTotal()).isZero();
                assertThat(page.getList()).isEmpty();
            })
            .verifyComplete();

        verify(redisUtil, never()).batchGet(any());
    }

    @Test
    @DisplayName("用户列表按在线优先与ID排序后进行内存分页")
    void listUsersWithFilterSortsAndPaginates() {
        User offlineFirst = user("a");
        offlineFirst.setId(1L);
        User online = user("b");
        online.setId(2L);
        User offlineLast = user("c");
        offlineLast.setId(3L);
        when(userRepository.findByRoleNotAndNameContainingOrderByIdAsc(Defaults.AI_ROLE, "name"))
            .thenReturn(Flux.just(offlineFirst, online, offlineLast));
        when(redisUtil.batchGet(List.of(RedisKeys.userStatus(1L), RedisKeys.userStatus(2L),
            RedisKeys.userStatus(3L)))).thenReturn(Mono.just(List.of("0", "1")));
        when(tokenService.getUserOnlineDeviceCount(anyLong())).thenReturn(Mono.just(2L));

        StepVerifier.create(userService.listUsersWithFilter(1, 2, "name"))
            .assertNext(page -> {
                assertThat(page.getTotal()).isEqualTo(3L);
                assertThat(page.getList()).extracting(UserVO::getId).containsExactly(2L, 1L);
                assertThat(page.getList().get(0).getLoginStatus()).isEqualTo(1);
                assertThat(page.getList().get(0).getOnlineDeviceCount()).isEqualTo(2L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("读取登录状态失败时降级所有用户离线")
    void listUsersWithFilterFallsBackWhenStatusLookupFails() {
        User user = user(USERNAME);
        user.setId(1L);
        when(userRepository.findByRoleNotOrderByIdAsc(Defaults.AI_ROLE)).thenReturn(Flux.just(user));
        when(redisUtil.batchGet(List.of(RedisKeys.userStatus(1L))))
            .thenReturn(Mono.error(new IllegalStateException("redis down")));
        when(tokenService.getUserOnlineDeviceCount(1L)).thenReturn(Mono.just(0L));

        StepVerifier.create(userService.listUsersWithFilter(1, 10, " "))
            .assertNext(page -> {
                assertThat(page.getTotal()).isEqualTo(1L);
                assertThat(page.getList().get(0).getLoginStatus()).isZero();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("删除单个用户时清理绑定、状态与全部缓存")
    void deleteUserByIdDeletesAndEvictsCaches() {
        User user = user(USERNAME);
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.markDeletedByUserIds(List.of(USER_ID))).thenReturn(Mono.just(1));
        when(userRepository.delete(user)).thenReturn(Mono.empty());
        stubTransactional();
        stubUserCacheEviction();
        when(redisUtil.delete(RedisKeys.userStatus(USER_ID))).thenReturn(Mono.just(true));

        StepVerifier.create(userService.deleteUserAndStatusById(USER_ID)).verifyComplete();

        verify(redisUtil).delete(RedisKeys.userStatus(USER_ID));
        verify(userRepository).delete(user);
    }

    @Test
    @DisplayName("删除不存在的用户返回404且不删除缓存")
    void deleteUserByIdRejectsMissingUser() {
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(userService.deleteUserAndStatusById(USER_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USER))
            .verify();

        verify(userRepository, never()).delete(any(User.class));
    }

    @Test
    @DisplayName("获取全部用户支持缓存读取与用户名过滤")
    void getAllUsersUsesCacheAndUsernameFilter() {
        UserListVO cached = UserListVO.builder().total(1L).list(List.of(new UserVO())).build();
        when(cacheUtil.get(any(), eq(RedisKeys.allUsersCache()), eq(RedisKeys.allUsersCache()),
            eq(UserListVO.class), any(Supplier.class))).thenReturn(Mono.just(cached));
        when(userRepository.findByRoleNotAndNameContainingOrderByIdAsc(Defaults.AI_ROLE, "ali"))
            .thenReturn(Flux.just(user(USERNAME)));

        StepVerifier.create(userService.getAllUsers(null))
            .assertNext(result -> {
                assertThat(result.getTotal()).isEqualTo(1L);
                assertThat(result.getList()).hasSize(1);
            })
            .verifyComplete();
        StepVerifier.create(userService.getAllUsers("ali"))
            .assertNext(result -> {
                assertThat(result.getTotal()).isEqualTo(1L);
                assertThat(result.getList()).hasSize(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("读取全部用户名称映射时处理空ID、缓存与空名称")
    @SuppressWarnings("unchecked")
    void getUserNamesByIdsHandlesEmptyAndCacheLoader() {
        StepVerifier.create(userService.getUserNamesByIds(List.of()))
            .expectNext(Map.of())
            .verifyComplete();

        when(cacheUtil.get(any(), eq(RedisKeys.userNames()), eq(RedisKeys.userNames()), any(TypeReference.class),
            any(Supplier.class))).thenAnswer(
                invocation -> ((Supplier<Mono<Map<Long, String>>>) invocation
                    .getArgument(4)).get());
        User current = user(USERNAME);
        User unnamed = user(null);
        unnamed.setId(USER_ID + 1);
        when(userRepository.findAllIdAndName()).thenReturn(Flux.just(current, unnamed));

        StepVerifier.create(userService.getUserNamesByIds(List.of(USER_ID)))
            .assertNext(names -> {
                assertThat(names).containsEntry(USER_ID, USERNAME);
                assertThat(names).containsEntry(USER_ID + 1, "");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("查询全部AI用户返回VO列表")
    void getAllAiUsersMapsToVoList() {
        User aiUser = user("ai-bot");
        aiUser.setRole(Defaults.AI_ROLE);
        when(userRepository.findByRoleOrderByIdAsc(Defaults.AI_ROLE)).thenReturn(Flux.just(aiUser));

        StepVerifier.create(userService.getAllAiUsers())
            .assertNext(result -> {
                assertThat(result.getTotal()).isEqualTo(1L);
                assertThat(result.getList()).extracting(UserVO::getName).containsExactly("ai-bot");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("更新用户状态写入Redis并失效列表缓存")
    void updateUserStatusWritesRedisAndEvictsCache() {
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "1")).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.updateUserStatus(USER_ID, "1")).verifyComplete();

        verify(redisUtil).set(RedisKeys.userStatus(USER_ID), "1");
    }

    @Test
    @DisplayName("创建AI用户拒绝空白名称")
    void createAiUserRejectsBlankName() {
        StepVerifier.create(userService.createAiUser(new AiUserProfileDTO(" ", null, null, null)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST, "AI 用户名不能为空"))
            .verify();

        verify(userRepository, never()).save(any(User.class));
    }

    @Test
    @DisplayName("创建AI用户裁剪名称与邮箱并保存为AI角色")
    void createAiUserSavesTrimmedProfile() {
        AiUserProfileDTO profile = new AiUserProfileDTO(" ai-bot ", " ai@example.com ", "img", "sig");
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.createAiUser(profile))
            .assertNext(saved -> {
                assertThat(saved.getName()).isEqualTo("ai-bot");
                assertThat(saved.getEmail()).isEqualTo("ai@example.com");
                assertThat(saved.getRole()).isEqualTo(Defaults.AI_ROLE);
                assertThat(saved.getPassword()).isEqualTo(ENCODED_PASSWORD);
                assertThat(saved.getImg()).isEqualTo("img");
                assertThat(saved.getSignature()).isEqualTo("sig");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("创建AI用户邮箱为空时保存空邮箱并映射重名冲突")
    void createAiUserHandlesBlankEmailAndConflict() {
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class)))
            .thenAnswer(invocation -> {
                User saved = invocation.getArgument(0);
                saved.setId(USER_ID);
                return Mono.just(saved);
            })
            .thenReturn(Mono.error(new DuplicateKeyException("uk_user_name")));
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.createAiUser(new AiUserProfileDTO("ai-bot", " ", null, null)))
            .assertNext(saved -> assertThat(saved.getEmail()).isNull())
            .verifyComplete();
        StepVerifier.create(userService.createAiUser(new AiUserProfileDTO("ai-bot", null, null, null)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, "用户名或邮箱已被占用"))
            .verify();
    }

    @Test
    @DisplayName("更新AI用户仅接受已存在的AI用户")
    void updateAiUserRejectsMissingOrNonAiUser() {
        when(userRepository.findByIdForUpdate(1L)).thenReturn(Mono.empty());
        User normal = user(USERNAME);
        normal.setId(2L);
        normal.setRole("user");
        when(userRepository.findByIdForUpdate(2L)).thenReturn(Mono.just(normal));
        stubTransactional();

        StepVerifier.create(userService.updateAiUser(1L, new AiUserProfileDTO(null, null, null, null)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USER))
            .verify();
        StepVerifier.create(userService.updateAiUser(2L, new AiUserProfileDTO(null, null, null, null)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USER))
            .verify();
    }

    @Test
    @DisplayName("更新AI用户按提供字段更新并映射邮箱冲突")
    void updateAiUserUpdatesProvidedFields() {
        User aiUser = user("ai-bot");
        aiUser.setRole(Defaults.AI_ROLE);
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(aiUser));
        when(userRepository.save(aiUser)).thenReturn(Mono.just(aiUser));
        stubTransactional();
        stubUserCacheEviction();

        StepVerifier.create(userService.updateAiUser(USER_ID,
            new AiUserProfileDTO("ignored", " new@example.com ", "new-img", "new-sig")))
            .verifyComplete();

        assertThat(aiUser.getEmail()).isEqualTo("new@example.com");
        assertThat(aiUser.getImg()).isEqualTo("new-img");
        assertThat(aiUser.getSignature()).isEqualTo("new-sig");
        assertThat(aiUser.getUpdateAt()).isNotNull();
    }

    @Test
    @DisplayName("更新AI用户邮箱冲突映射为409")
    void updateAiUserMapsDuplicateEmailConflict() {
        User aiUser = user("ai-bot");
        aiUser.setRole(Defaults.AI_ROLE);
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(aiUser));
        when(userRepository.save(aiUser)).thenReturn(Mono.error(new DuplicateKeyException("uk_user_email")));
        stubTransactional();

        StepVerifier.create(userService.updateAiUser(USER_ID,
            new AiUserProfileDTO(null, "taken@example.com", null, null)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, "邮箱已被占用"))
            .verify();
    }

    @Test
    @DisplayName("保存用户时已加密密码跳过重新加密并补本地来源")
    void saveUserAndStatusKeepsEncodedPasswordAndDefaultsProvider() {
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        for (String prefix : List.of("$2a$", "$2b$", "$2x$", "$2y$")) {
            User user = user(USERNAME);
            user.setAuthProvider(null);
            user.setPassword(prefix + "encoded");
            StepVerifier.create(userService.saveUserAndStatus(user))
                .assertNext(saved -> {
                    assertThat(saved.getAuthProvider()).isEqualTo("local");
                    assertThat(saved.getPassword()).isEqualTo(prefix + "encoded");
                })
                .verifyComplete();
        }
        verify(passwordEncryptor, never()).encryptPassword(anyString());
    }

    @Test
    @DisplayName("保存用户时未加密密码先使用默认密码加密")
    void saveUserAndStatusEncryptsPlainPassword() {
        User user = user(USERNAME);
        user.setPassword("plain-password");
        when(passwordEncryptor.encryptPassword("plain-password")).thenReturn(ENCODED_PASSWORD);
        stubTransactional();
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.saveUserAndStatus(user))
            .assertNext(saved -> assertThat(saved.getPassword()).isEqualTo(ENCODED_PASSWORD))
            .verifyComplete();
    }

    @Test
    @DisplayName("按ID查询与批量查询用户委托仓储")
    void getByIdAndListByIdsDelegateRepository() {
        User user = user(USERNAME);
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user));
        when(userRepository.findAllById(List.of(USER_ID))).thenReturn(Flux.just(user));

        StepVerifier.create(userService.getById(USER_ID)).expectNext(user).verifyComplete();
        StepVerifier.create(userService.listByIds(List.of(USER_ID))).expectNext(user).verifyComplete();
    }

    @Test
    @DisplayName("Neo4j全量同步处理空与非空列表，增量同步处理空列表")
    void getNeo4jSyncUsersCoversFullAndEmptyBranches() {
        User user = user(USERNAME);
        when(userRepository.findAll()).thenReturn(Flux.just(user)).thenReturn(Flux.empty());
        LocalDateTime after = LocalDateTime.parse("2026-01-01T00:00:00");
        when(userRepository.findByUpdateAtAfter(after)).thenReturn(Flux.empty());

        StepVerifier.create(userService.getNeo4jSyncUsers(null))
            .assertNext(list -> assertThat(list).hasSize(1))
            .verifyComplete();
        StepVerifier.create(userService.getNeo4jSyncUsers(" "))
            .assertNext(list -> assertThat(list).isEmpty())
            .verifyComplete();
        StepVerifier.create(userService.getNeo4jSyncUsers("2026-01-01T00:00:00"))
            .assertNext(list -> assertThat(list).isEmpty())
            .verifyComplete();
    }

    @Test
    @DisplayName("为存在用户创建OAuth登录票据并写入Redis")
    void createOAuthTokenTicketStoresTicketInRedis() throws Exception {
        User user = user(USERNAME);
        UserLoginVO login = UserLoginVO.builder().userId(USER_ID).username(USERNAME).accessToken("access").build();
        when(objectMapper.writeValueAsString(login)).thenReturn("{\"accessToken\":\"access\"}");
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user));
        when(tokenService.createLoginSession(USER_ID, USERNAME)).thenReturn(Mono.just(login));
        when(redisUtil.set(anyString(), eq("{\"accessToken\":\"access\"}"),
            eq(Defaults.GITHUB_TOKEN_TICKET_TTL_SECONDS))).thenReturn(Mono.just(true));
        stubUserCacheEviction();

        StepVerifier.create(userService.createGithubTokenTicket(ticketCreateDTO()))
            .assertNext(ticket -> {
                assertThat(ticket.getTicket()).isNotBlank();
                assertThat(ticket.getExpiresIn()).isEqualTo(Defaults.GITHUB_TOKEN_TICKET_TTL_SECONDS);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("为不存在用户创建票据返回404且缓存失败回滚会话")
    void createOAuthTokenTicketHandlesMissingUserAndCacheFailure() throws Exception {
        when(userRepository.findById(1L)).thenReturn(Mono.empty());
        StepVerifier.create(userService.createOAuthTokenTicket("github",
            new GithubTokenTicketCreateDTO(1L, USERNAME)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USER))
            .verify();

        User user = user(USERNAME);
        UserLoginVO login = UserLoginVO.builder().userId(USER_ID).username(USERNAME).accessToken("access").build();
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user));
        when(tokenService.createLoginSession(USER_ID, USERNAME)).thenReturn(Mono.just(login));
        when(objectMapper.writeValueAsString(login)).thenReturn("{}");
        when(redisUtil.set(anyString(), eq("{}"), eq(Defaults.GITHUB_TOKEN_TICKET_TTL_SECONDS)))
            .thenReturn(Mono.error(new IllegalStateException("cache down")));
        when(tokenService.removeSessionByAccessToken("access")).thenReturn(Mono.empty());
        when(cacheUtil.evict(anyString(), any(CacheUtil.CacheOptions[].class))).thenReturn(Mono.empty());

        StepVerifier.create(userService.createOAuthTokenTicket("github", ticketCreateDTO()))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.INTERNAL_SERVER_ERROR,
                Messages.GITHUB_LOGIN_TICKET_CACHE_FAILED))
            .verify();
        verify(tokenService).removeSessionByAccessToken("access");
    }

    @Test
    @DisplayName("兑换OAuth票据拒绝空票据、过期票据与解析失败")
    void exchangeOAuthTokenTicketHandlesInvalidTickets() throws Exception {
        StepVerifier.create(userService.exchangeGithubTokenTicket(new GithubTokenExchangeDTO("  ")))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST,
                Messages.GITHUB_TOKEN_TICKET_EMPTY))
            .verify();

        String key = RedisKeys.oauthTokenTicket("github", "ticket-1");
        when(redisUtil.getAndDelete(key)).thenReturn(Mono.empty());
        StepVerifier.create(userService.exchangeGithubTokenTicket(new GithubTokenExchangeDTO("ticket-1")))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED,
                Messages.GITHUB_TOKEN_TICKET_EXPIRED))
            .verify();

        when(redisUtil.getAndDelete(key)).thenReturn(Mono.just("bad json"));
        when(objectMapper.readValue("bad json", UserLoginVO.class))
            .thenThrow(new IllegalStateException("bad json"));
        StepVerifier.create(userService.exchangeGithubTokenTicket(new GithubTokenExchangeDTO("ticket-1")))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.INTERNAL_SERVER_ERROR,
                Messages.GITHUB_TOKEN_TICKET_PARSE_FAILED))
            .verify();
    }

    @Test
    @DisplayName("兑换OAuth票据成功返回登录信息并记录微信指标")
    void exchangeOAuthTokenTicketReturnsLoginAndRecordsWechatMetrics() throws Exception {
        String key = RedisKeys.oauthTokenTicket("wechat_miniprogram", "ticket-1");
        UserLoginVO login = UserLoginVO.builder().userId(USER_ID).username(USERNAME).accessToken("access").build();
        when(redisUtil.getAndDelete(key)).thenReturn(Mono.just("{}"));
        when(objectMapper.readValue("{}", UserLoginVO.class)).thenReturn(login);

        StepVerifier.create(userService.exchangeOAuthTokenTicket("wechat_miniprogram",
            new GithubTokenExchangeDTO("ticket-1")))
            .assertNext(result -> assertThat(result.getAccessToken()).isEqualTo("access"))
            .verifyComplete();

        verify(metricsRecorder).increment(MetricNames.WECHAT_EVENTS, "stage", "exchange", "result", "success");
    }

    @Test
    @DisplayName("兑换微信票据失败时记录失败指标")
    void exchangeWechatOAuthTokenRecordsFailureMetric() {
        String key = RedisKeys.oauthTokenTicket("wechat_miniprogram", "ticket-2");
        when(redisUtil.getAndDelete(key)).thenReturn(Mono.empty());

        StepVerifier.create(userService.exchangeOAuthTokenTicket("wechat_miniprogram",
            new GithubTokenExchangeDTO("ticket-2")))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED,
                Messages.GITHUB_TOKEN_TICKET_EXPIRED))
            .verify();

        verify(metricsRecorder).increment(MetricNames.WECHAT_EVENTS, "stage", "exchange", "result", "failure");
    }

    @Test
    @DisplayName("已有第三方绑定时刷新资料与最后登录时间")
    void findOrCreateOAuthUserRefreshesExistingBinding() {
        User user = user(USERNAME);
        Authorization binding = new Authorization();
        binding.setId(5L);
        binding.setUserId(USER_ID);
        binding.setProvider("github");
        binding.setProviderUserId("pid");
        Authorization active = new Authorization();
        active.setId(5L);
        active.setProviderUserId("pid");
        when(authorizationRepository.findByProviderAndProviderUserId("github", "pid"))
            .thenReturn(Mono.just(binding));
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findActiveByIdForUpdate(5L)).thenReturn(Mono.just(active));
        when(authorizationRepository.save(active)).thenReturn(Mono.just(active));
        when(userRepository.save(user)).thenReturn(Mono.just(user));
        stubFluxTransactional();

        StepVerifier.create(userService.findOrCreateOAuthUser("github", identity("pid", "github")))
            .assertNext(result -> {
                assertThat(result.getId()).isEqualTo(USER_ID);
                assertThat(result.getLastLoginAt()).isNotNull();
            })
            .verifyComplete();
        verify(authorizationRepository).save(active);
    }

    @Test
    @DisplayName("首次OAuth登录创建用户并绑定授权")
    void findOrCreateOAuthUserCreatesUserAndBinding() {
        when(authorizationRepository.findByProviderAndProviderUserId("github", "pid"))
            .thenReturn(Mono.empty());
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(authorizationRepository.save(any(Authorization.class)))
            .thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();
        stubFluxTransactional();

        StepVerifier.create(userService.findOrCreateOAuthUser("github", identity("pid", "github")))
            .assertNext(result -> {
                assertThat(result.getName()).isEqualTo("Name");
                assertThat(result.getRole()).isEqualTo("user");
                assertThat(result.getAuthProvider()).isEqualTo("github");
                assertThat(result.getImg()).isNull();
            })
            .verifyComplete();
        verify(authorizationRepository).save(any(Authorization.class));
    }

    @Test
    @DisplayName("GitHub内部请求转换为OAuth用户创建")
    void findOrCreateGithubUserDelegatesToOAuth() {
        GithubUserInternalDTO dto = new GithubUserInternalDTO();
        dto.setGithubId("gh-id");
        dto.setGithubLogin("gh-login");
        dto.setGithubName("GH Name");
        dto.setGithubUrl("https://github.com/gh");
        dto.setAvatarUrl("https://avatar");
        dto.setEmail("gh@example.com");
        when(authorizationRepository.findByProviderAndProviderUserId("github", "gh-id"))
            .thenReturn(Mono.empty());
        when(passwordEncryptor.encryptPassword(anyString())).thenReturn(ENCODED_PASSWORD);
        when(userRepository.save(any(User.class))).thenAnswer(invocation -> {
            User saved = invocation.getArgument(0);
            saved.setId(USER_ID);
            return Mono.just(saved);
        });
        when(authorizationRepository.save(any(Authorization.class)))
            .thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        when(redisUtil.set(RedisKeys.userStatus(USER_ID), "0")).thenReturn(Mono.just(true));
        stubUserCacheEviction();
        stubFluxTransactional();

        StepVerifier.create(userService.findOrCreateGithubUser(dto))
            .assertNext(result -> assertThat(result.getEmail()).isEqualTo("gh@example.com"))
            .verifyComplete();
    }

    @Test
    @DisplayName("绑定OAuth账号校验用户并更新已有绑定")
    void bindOAuthAccountRevalidatesUserAndSavesExistingBinding() {
        User user = user(USERNAME);
        Authorization existing = new Authorization();
        existing.setId(5L);
        existing.setUserId(USER_ID);
        existing.setProvider("github");
        existing.setProviderUserId("pid");
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findByProviderAndProviderUserId("github", "pid"))
            .thenReturn(Mono.just(existing));
        when(authorizationRepository.save(existing)).thenReturn(Mono.just(existing));
        stubTransactional();

        StepVerifier.create(userService.bindOAuthAccount(USER_ID, "github", identity("pid", "github")))
            .verifyComplete();
        verify(authorizationRepository).save(existing);
    }

    @Test
    @DisplayName("绑定OAuth账号拒绝他人占用与新绑定冲突")
    void bindOAuthAccountRejectsOtherOwnerAndInvalidUser() {
        stubTransactional();
        StepVerifier.create(userService.bindOAuthAccount(null, "github", identity("pid", "github")))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.GET_USER_TOKEN_ID))
            .verify();

        User user = user(USERNAME);
        Authorization other = new Authorization();
        other.setId(5L);
        other.setUserId(USER_ID + 1);
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findByProviderAndProviderUserId("github", "pid"))
            .thenReturn(Mono.just(other));

        StepVerifier.create(userService.bindOAuthAccount(USER_ID, "github", identity("pid", "github")))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, Messages.OAUTH_BIND_CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("绑定OAuth账号在无已有绑定时更新同平台旧绑定或创建新绑定")
    void bindOAuthAccountCreatesOrUpdatesProviderBinding() {
        User user = user(USERNAME);
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findByProviderAndProviderUserId("github", "new-pid"))
            .thenReturn(Mono.empty());
        Authorization previous = new Authorization();
        previous.setId(6L);
        previous.setUserId(USER_ID);
        previous.setProvider("github");
        previous.setProviderUserId("old-pid");
        when(authorizationRepository.findByUserIdOrderByProvider(USER_ID)).thenReturn(Flux.just(previous));
        when(authorizationRepository.save(any(Authorization.class)))
            .thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        stubTransactional();

        StepVerifier.create(userService.bindOAuthAccount(USER_ID, "github", identity("new-pid", "github")))
            .verifyComplete();
        assertThat(previous.getProviderUserId()).isEqualTo("new-pid");
    }

    @Test
    @DisplayName("绑定OAuth账号处理并发唯一键冲突")
    void bindOAuthAccountHandlesDuplicateKeyException() {
        User user = user(USERNAME);
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findByProviderAndProviderUserId("google", "pid"))
            .thenReturn(Mono.empty());
        when(authorizationRepository.findByUserIdOrderByProvider(USER_ID)).thenReturn(Flux.empty());
        when(authorizationRepository.save(any(Authorization.class)))
            .thenReturn(Mono.error(new DuplicateKeyException("dup")));
        stubTransactional();

        StepVerifier.create(userService.bindOAuthAccount(USER_ID, "google", identity("pid", "google")))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, Messages.OAUTH_BIND_CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("解绑OAuth账号更新目标绑定标记")
    void unbindOAuthAccountMarksBindingDeleted() {
        User user = user(USERNAME);
        user.setPassword(ENCODED_PASSWORD);
        Authorization github = new Authorization();
        github.setProvider("github");
        github.setProviderUserId("pid");
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findByUserIdOrderByProvider(USER_ID)).thenReturn(Flux.just(github));
        when(authorizationRepository.save(github)).thenReturn(Mono.just(github));
        stubTransactional();

        StepVerifier.create(userService.unbindOAuthAccount(USER_ID, "github")).verifyComplete();

        assertThat(github.isDeleted()).isTrue();
        assertThat(github.getUpdateAt()).isNotNull();
    }

    @Test
    @DisplayName("解绑OAuth账号时无目标绑定直接完成")
    void unbindOAuthAccountSkipsWhenNoMatchingBinding() {
        User user = user(USERNAME);
        Authorization google = new Authorization();
        google.setProvider("google");
        when(userRepository.findByIdForUpdate(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findByUserIdOrderByProvider(USER_ID)).thenReturn(Flux.just(google));
        stubTransactional();

        StepVerifier.create(userService.unbindOAuthAccount(USER_ID, "github")).verifyComplete();

        verify(authorizationRepository, never()).save(any(Authorization.class));
    }

    @Test
    @DisplayName("查询授权列表返回绑定信息与各平台解绑权限")
    void listAuthorizationsListsBindingsAndCanUnbindFlags() {
        StepVerifier.create(userService.listAuthorizations(null))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNAUTHORIZED, Messages.GET_USER_TOKEN_ID))
            .verify();
        when(userRepository.findById(USER_ID)).thenReturn(Mono.empty());
        StepVerifier.create(userService.listAuthorizations(USER_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USER))
            .verify();

        User user = user(USERNAME);
        user.setPassword(null);
        user.setEmail(null);
        user.setPhone(PHONE);
        Authorization github = new Authorization();
        github.setProvider("github");
        github.setProviderLogin("gh");
        github.setProviderUrl("https://github.com/gh");
        github.setBoundAt(LocalDateTime.parse("2026-01-01T00:00:00"));
        Authorization google = new Authorization();
        google.setProvider("google");
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user));
        when(authorizationRepository.findByUserIdOrderByProvider(USER_ID))
            .thenReturn(Flux.just(github, google));

        StepVerifier.create(userService.listAuthorizations(USER_ID))
            .assertNext(result -> {
                AuthorizationListVO vo = result;
                assertThat(vo.authorizations()).extracting(AuthorizationVO::provider)
                    .containsExactly("github", "google");
                assertThat(vo.canUnbind().github()).isTrue();
                assertThat(vo.canUnbind().google()).isTrue();
                assertThat(vo.canUnbind().wechatMiniprogram()).isFalse();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("本人更新非受保护资料允许修改且重复键冲突映射409")
    void updateUserInfoHandlesSelfPlainUpdateAndDuplicateConflict() {
        UserUpdateDTO dto = profileUpdate();
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(user(USERNAME)));
        when(userRepository.updateProfile(USER_ID, USERNAME, 20, null, null, null, "", null, null, false, false))
            .thenReturn(Mono.just(1))
            .thenReturn(Mono.error(new DuplicateKeyException("uk_user_name")));
        stubUserCacheEviction();

        StepVerifier.create(userService.updateUserInfo(dto, USER_ID)).verifyComplete();
        StepVerifier.create(userService.updateUserInfo(dto, USER_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.CONFLICT, Messages.USER_PROFILE_CONFLICT))
            .verify();
    }

    private void stubFluxTransactional() {
        when(transactionalOperator.transactional(any(Flux.class)))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    private OAuthIdentityDTO identity(String providerUserId, String provider) {
        return new OAuthIdentityDTO(providerUserId, provider + "-login", "Name", "https://profile",
            null, provider + "@example.com", "{}");
    }

    private GithubTokenTicketCreateDTO ticketCreateDTO() {
        return new GithubTokenTicketCreateDTO(USER_ID, USERNAME);
    }

    private UserUpdateDTO profileUpdate() {
        UserUpdateDTO dto = new UserUpdateDTO();
        dto.setId(USER_ID.intValue());
        dto.setName(USERNAME);
        dto.setAge(20);
        return dto;
    }

    private void stubTransactional() {
        when(transactionalOperator.transactional(any(Mono.class)))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    private void stubUserCacheEviction() {
        when(cacheUtil.evict(anyString(), any(CacheUtil.CacheOptions[].class))).thenReturn(Mono.empty());
    }

    private LoginDTO loginDTO() {
        return new LoginDTO(PASSWORD_DIGEST, USERNAME, CAPTCHA_ID, CAPTCHA_TEXT);
    }

    private ResetPasswordDTO resetPasswordDTO() {
        return new ResetPasswordDTO(EMAIL, VERIFICATION_CODE, PASSWORD_DIGEST);
    }

    private SmsResetPasswordDTO smsResetPasswordDTO() {
        return new SmsResetPasswordDTO(PHONE, VERIFICATION_CODE, PASSWORD_DIGEST);
    }

    private EmailLoginDTO emailLoginDTO() {
        return new EmailLoginDTO(EMAIL, VERIFICATION_CODE, CAPTCHA_ID, CAPTCHA_TEXT);
    }

    private SmsLoginDTO smsLoginDTO() {
        return new SmsLoginDTO(PHONE, VERIFICATION_CODE, CAPTCHA_ID, CAPTCHA_TEXT);
    }

    private UserRegisterDTO registerDTO() {
        UserRegisterDTO dto = new UserRegisterDTO();
        dto.setName(USERNAME);
        dto.setPassword(PASSWORD_DIGEST);
        dto.setEmail(EMAIL);
        dto.setAge(20);
        dto.setVerificationCode(VERIFICATION_CODE);
        return dto;
    }

    private User user(String name) {
        User user = new User();
        user.setId(USER_ID);
        user.setName(name);
        user.setEmail(EMAIL);
        user.setRole("user");
        user.setAuthProvider("local");
        return user;
    }

    private User userWithRole(String role) {
        User user = user(USERNAME);
        user.setRole(role);
        return user;
    }

    private boolean isBusinessError(Throwable error, int expectedStatus, String expectedMessage) {
        return error instanceof BusinessException businessException
            && businessException.getHttpStatus() == expectedStatus
            && expectedMessage.equals(businessException.getErrorMessage());
    }
}
