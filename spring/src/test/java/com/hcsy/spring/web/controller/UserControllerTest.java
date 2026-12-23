package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.ImageCaptchaService;
import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.application.service.UserService.EmailCodeSendOutcome;
import com.hcsy.spring.application.service.UserService.SmsCodeSendOutcome;
import com.hcsy.spring.common.constants.HeaderNames;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.dto.AdminResetPasswordDTO;
import com.hcsy.spring.entity.dto.AiUserProfileDTO;
import com.hcsy.spring.entity.dto.AuthIdentityDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.dto.BindEmailDTO;
import com.hcsy.spring.entity.dto.BindPhoneDTO;
import com.hcsy.spring.entity.dto.EmailCodeSendDTO;
import com.hcsy.spring.entity.dto.EmailLoginDTO;
import com.hcsy.spring.entity.dto.GithubTokenExchangeDTO;
import com.hcsy.spring.entity.dto.GithubTokenTicketCreateDTO;
import com.hcsy.spring.entity.dto.GithubUserInternalDTO;
import com.hcsy.spring.entity.dto.LoginDTO;
import com.hcsy.spring.entity.dto.OAuthBindDTO;
import com.hcsy.spring.entity.dto.OAuthIdentityDTO;
import com.hcsy.spring.entity.dto.RefreshTokenDTO;
import com.hcsy.spring.entity.dto.ResetPasswordDTO;
import com.hcsy.spring.entity.dto.SmsCodeSendDTO;
import com.hcsy.spring.entity.dto.SmsLoginDTO;
import com.hcsy.spring.entity.dto.SmsResetPasswordDTO;
import com.hcsy.spring.entity.dto.UserCreateDTO;
import com.hcsy.spring.entity.dto.UserQueryDTO;
import com.hcsy.spring.entity.dto.UserRegisterDTO;
import com.hcsy.spring.entity.dto.UserUpdateDTO;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.vo.AuthorizationListVO;
import com.hcsy.spring.entity.vo.GithubTokenTicketVO;
import com.hcsy.spring.entity.vo.ImageCaptchaVO;
import com.hcsy.spring.entity.vo.KickOtherDevicesVO;
import com.hcsy.spring.entity.vo.TokenRefreshVO;
import com.hcsy.spring.entity.vo.UserListVO;
import com.hcsy.spring.entity.vo.UserLoginVO;
import com.hcsy.spring.entity.vo.UserSyncVO;
import com.hcsy.spring.entity.vo.UserVO;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;
import reactor.util.context.Context;

@ExtendWith(MockitoExtension.class)
class UserControllerTest {

    @Mock
    private UserService userService;
    @Mock
    private TokenService tokenService;
    @Mock
    private ImageCaptchaService imageCaptchaService;
    @InjectMocks
    private UserController controller;

    @Test
    @DisplayName("分页与全量用户查询返回对应结果")
    void listUsersQueriesReturnResults() {
        UserListVO list = new UserListVO();
        when(userService.listUsersWithFilter(1, 10, "alice")).thenReturn(Mono.just(list));
        when(userService.getAllUsers(null)).thenReturn(Mono.just(list));
        when(userService.getAllAiUsers()).thenReturn(Mono.just(list));
        UserQueryDTO query = new UserQueryDTO();
        query.setUsername("alice");

        StepVerifier.create(controller.listUsers(query))
            .assertNext(result -> assertThat(result.getData()).isSameAs(list))
            .verifyComplete();
        StepVerifier.create(controller.getAllUsers())
            .assertNext(result -> assertThat(result.getData()).isSameAs(list))
            .verifyComplete();
        StepVerifier.create(controller.getAllAiUsers())
            .assertNext(result -> assertThat(result.getData()).isSameAs(list))
            .verifyComplete();
        StepVerifier.create(controller.getAllAiUsersInternal())
            .assertNext(result -> assertThat(result.getData()).isSameAs(list))
            .verifyComplete();
    }

    @Test
    @DisplayName("AI用户创建与更新返回对应成功结果")
    void aiUserEndpointsReturnSuccess() {
        User user = new User();
        user.setId(3L);
        user.setName("ai-user");
        AiUserProfileDTO profile = new AiUserProfileDTO("ai-user", "a@b.com", null, null);
        when(userService.createAiUser(profile)).thenReturn(Mono.just(user));
        when(userService.updateAiUser(3L, profile)).thenReturn(Mono.empty());

        StepVerifier.create(controller.createAiUser(profile))
            .assertNext(result -> assertThat(result.getData().getName()).isEqualTo("ai-user"))
            .verifyComplete();
        StepVerifier.create(controller.updateAiUser(3L, profile))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("创建与删除用户返回成功并正确解析批量ID")
    void userWriteEndpointsReturnSuccess() {
        User user = new User();
        user.setId(9L);
        when(userService.createUser(any(UserCreateDTO.class))).thenReturn(Mono.just(user));
        when(userService.deleteUserAndStatusById(1L)).thenReturn(Mono.empty());
        when(userService.deleteUsersAndStatusByIds(List.of(1L, 2L))).thenReturn(Mono.empty());

        StepVerifier.create(controller.addUser(new UserCreateDTO()))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(9L))
            .verifyComplete();
        StepVerifier.create(controller.deleteUser(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.deleteUsers("1, 2,,"))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        verify(userService).deleteUsersAndStatusByIds(List.of(1L, 2L));
    }

    @Test
    @DisplayName("查询用户详情存在时返回详情")
    void getUserByIdReturnsDetail() {
        UserVO vo = new UserVO();
        vo.setId(1L);
        when(userService.getUserDetail(1L)).thenReturn(Mono.just(vo));

        StepVerifier.create(controller.getUserById(1L))
            .assertNext(result -> assertThat(result.getData()).isSameAs(vo))
            .verifyComplete();
        StepVerifier.create(controller.getInternalUserById(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("查询用户详情不存在时返回404")
    void getUserByIdReturnsNotFoundWhenMissing() {
        when(userService.getUserDetail(2L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.getUserById(2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("更新用户信息与状态返回成功结果")
    void updateUserEndpointsReturnSuccess() {
        UserUpdateDTO dto = new UserUpdateDTO();
        when(userService.updateUserInfo(dto, 1L)).thenReturn(Mono.empty());
        when(userService.updateUserStatus(1L, "online")).thenReturn(Mono.empty());

        StepVerifier.create(controller.updateUser(dto)
            .contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.updateUserStatus(1L, "online"))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("获取图形验证码返回验证码信息")
    void getImageCaptchaReturnsCaptcha() {
        ImageCaptchaVO vo = new ImageCaptchaVO();
        vo.setCaptchaId("captcha");
        when(imageCaptchaService.createCaptcha()).thenReturn(Mono.just(vo));

        StepVerifier.create(controller.getImageCaptcha())
            .assertNext(result -> assertThat(result.getData().getCaptchaId()).isEqualTo("captcha"))
            .verifyComplete();
    }

    @Test
    @DisplayName("登录、刷新与GitHub票据兑换接口透传服务结果")
    void tokenEndpointsReturnServiceResults() {
        UserLoginVO login = new UserLoginVO();
        when(userService.login(any(LoginDTO.class))).thenReturn(Mono.just(login));
        TokenRefreshVO refresh = new TokenRefreshVO();
        when(tokenService.refreshToken("refresh")).thenReturn(Mono.just(refresh));
        GithubTokenTicketVO ticket = new GithubTokenTicketVO();
        when(userService.createGithubTokenTicket(any(GithubTokenTicketCreateDTO.class))).thenReturn(Mono.just(ticket));
        when(userService.exchangeGithubTokenTicket(any(GithubTokenExchangeDTO.class))).thenReturn(Mono.just(login));
        RefreshTokenDTO refreshDTO = new RefreshTokenDTO();
        refreshDTO.setRefreshToken("refresh");

        StepVerifier.create(controller.login(new LoginDTO()))
            .assertNext(result -> assertThat(result.getData()).isSameAs(login))
            .verifyComplete();
        StepVerifier.create(controller.refreshToken(refreshDTO))
            .assertNext(result -> assertThat(result.getData()).isSameAs(refresh))
            .verifyComplete();
        StepVerifier.create(controller.createGithubTokenTicket(new GithubTokenTicketCreateDTO()))
            .assertNext(result -> assertThat(result.getData()).isSameAs(ticket))
            .verifyComplete();
        StepVerifier.create(controller.exchangeGithubToken(new GithubTokenExchangeDTO()))
            .assertNext(result -> assertThat(result.getData()).isSameAs(login))
            .verifyComplete();
    }

    @Test
    @DisplayName("网关令牌校验通过时返回身份响应头")
    void validateGatewayAccessTokenReturnsIdentityHeaders() {
        AuthIdentityDTO identity = new AuthIdentityDTO(1L, "alice", "session-1");
        when(tokenService.validateGatewayAccessToken("Bearer token", "access", "/articles")).thenReturn(
            Mono.just(identity));

        StepVerifier.create(controller.validateGatewayAccessToken("Bearer token", "access", "/articles"))
            .assertNext(response -> {
                assertThat(response.getStatusCode().value()).isEqualTo(200);
                assertThat(response.getHeaders().getFirst(HeaderNames.USER_ID)).isEqualTo("1");
                assertThat(response.getHeaders().getFirst(HeaderNames.USERNAME)).isEqualTo("alice");
                assertThat(response.getHeaders().getFirst(HeaderNames.SESSION_ID)).isEqualTo("session-1");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("登出缺少令牌返回401，存在令牌则清理会话")
    void logoutHandlesMissingAndPresentToken() {
        when(tokenService.removeSessionByAccessToken("token")).thenReturn(Mono.empty());

        StepVerifier.create(controller.logout())
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.UNAUTHORIZED))
            .verify();
        StepVerifier.create(controller.logout().contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("强制下线用户存在与不存在分别返回成功与404")
    void forceLogoutUserHandlesExistsFlag() {
        when(userService.forceLogoutUser(1L)).thenReturn(Mono.just(true));
        when(userService.forceLogoutUser(2L)).thenReturn(Mono.just(false));

        StepVerifier.create(controller.forceLogoutUser(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.forceLogoutUser(2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("踢出其他设备缺少上下文返回401，正常返回设备信息")
    void kickOtherDevicesHandlesContext() {
        KickOtherDevicesVO vo = new KickOtherDevicesVO();
        when(userService.kickOtherDevices(1L, "token")).thenReturn(Mono.just(vo));

        StepVerifier.create(controller.kickOtherDevices())
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.UNAUTHORIZED))
            .verify();
        StepVerifier.create(controller.kickOtherDevices().contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getData()).isSameAs(vo))
            .verifyComplete();
    }

    @Test
    @DisplayName("注册成功返回新用户ID")
    void registerUserReturnsId() {
        User user = new User();
        user.setId(12L);
        when(userService.registerUser(any(UserRegisterDTO.class))).thenReturn(Mono.just(user));

        StepVerifier.create(controller.registerUser(new UserRegisterDTO()))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(12L))
            .verifyComplete();
    }

    @Test
    @DisplayName("邮箱验证码接口解析参数并映射全部发送结果")
    void sendVerificationCodeResolvesParamsAndMapsOutcomes() {
        when(userService.sendVerificationCode("body@example.com", "login")).thenReturn(
            Mono.just(EmailCodeSendOutcome.SENT));
        when(userService.sendVerificationCode("query@example.com", "register")).thenReturn(
            Mono.just(EmailCodeSendOutcome.INVALID_EMAIL));
        when(userService.sendVerificationCode("ignored@example.com", "reset")).thenReturn(
            Mono.just(EmailCodeSendOutcome.INVALID_TYPE));
        when(userService.sendVerificationCode("exists@example.com", "register")).thenReturn(
            Mono.just(EmailCodeSendOutcome.EMAIL_EXISTS));
        when(userService.sendVerificationCode("missing@example.com", "register")).thenReturn(
            Mono.just(EmailCodeSendOutcome.EMAIL_NOT_FOUND));

        EmailCodeSendDTO body = new EmailCodeSendDTO();
        body.setEmail("body@example.com");
        body.setType("login");
        StepVerifier.create(controller.sendVerificationCode(" ", " ", body))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.sendVerificationCode("query@example.com", "register", null))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.UNPROCESSABLE_ENTITY))
            .verify();
        EmailCodeSendDTO emptyBody = new EmailCodeSendDTO();
        emptyBody.setEmail("ignored@example.com");
        emptyBody.setType("reset");
        StepVerifier.create(controller.sendVerificationCode(null, null, emptyBody))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.BAD_REQUEST))
            .verify();
        StepVerifier.create(controller.sendVerificationCode("exists@example.com", null, null))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.CONFLICT))
            .verify();
        StepVerifier.create(controller.sendVerificationCode("missing@example.com", "register", null))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("邮箱登录、绑定、重置密码与验证码登录返回成功结果")
    void emailPasswordEndpointsReturnSuccess() {
        UserLoginVO login = new UserLoginVO();
        when(userService.emailLogin(any(EmailLoginDTO.class))).thenReturn(Mono.just(login));
        when(userService.bindEmail(1L, "a@b.com", "code")).thenReturn(Mono.empty());
        ResetPasswordDTO reset = new ResetPasswordDTO();
        reset.setEmail("a@b.com");
        reset.setVerificationCode("code");
        when(userService.resetPassword(reset, 1L, "token")).thenReturn(Mono.empty());

        StepVerifier.create(controller.emailLogin(new EmailLoginDTO()))
            .assertNext(result -> assertThat(result.getData()).isSameAs(login))
            .verifyComplete();
        BindEmailDTO bind = new BindEmailDTO();
        bind.setEmail("a@b.com");
        bind.setVerificationCode("code");
        StepVerifier.create(controller.bindEmail(bind).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.resetPassword(reset).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("短信验证码接口映射全部发送结果")
    void sendSmsVerificationCodeMapsOutcomes() {
        when(userService.sendSmsVerificationCode("1", "login")).thenReturn(Mono.just(SmsCodeSendOutcome.SENT));
        when(userService.sendSmsVerificationCode("2", "login")).thenReturn(
            Mono.just(SmsCodeSendOutcome.INVALID_PHONE));
        when(userService.sendSmsVerificationCode("3", "login")).thenReturn(
            Mono.just(SmsCodeSendOutcome.INVALID_TYPE));
        when(userService.sendSmsVerificationCode("4", "login")).thenReturn(
            Mono.just(SmsCodeSendOutcome.PHONE_NOT_FOUND));

        StepVerifier.create(controller.sendSmsVerificationCode(sms("1")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.sendSmsVerificationCode(sms("2")))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.UNPROCESSABLE_ENTITY))
            .verify();
        StepVerifier.create(controller.sendSmsVerificationCode(sms("3")))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.BAD_REQUEST))
            .verify();
        StepVerifier.create(controller.sendSmsVerificationCode(sms("4")))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("短信登录、绑定与重置密码返回成功结果")
    void smsPasswordEndpointsReturnSuccess() {
        UserLoginVO login = new UserLoginVO();
        when(userService.smsLogin(any(SmsLoginDTO.class))).thenReturn(Mono.just(login));
        when(userService.bindPhone(1L, "13800000000", "code")).thenReturn(Mono.empty());
        SmsResetPasswordDTO reset = new SmsResetPasswordDTO();
        reset.setPhone("13800000000");
        reset.setVerificationCode("code");
        when(userService.resetPasswordBySms(reset, 1L, "token")).thenReturn(Mono.empty());

        StepVerifier.create(controller.smsLogin(new SmsLoginDTO()))
            .assertNext(result -> assertThat(result.getData()).isSameAs(login))
            .verifyComplete();
        BindPhoneDTO bind = new BindPhoneDTO();
        bind.setPhone("13800000000");
        bind.setVerificationCode("code");
        StepVerifier.create(controller.bindPhone(bind).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.resetPasswordBySms(reset).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("管理员重置全部用户密码与指定用户密码返回成功")
    void resetPasswordAdminEndpointsReturnSuccess() {
        AdminResetPasswordDTO dto = new AdminResetPasswordDTO();
        dto.setPassword("digest");
        when(userService.resetAllPasswords(1L, "token", "digest")).thenReturn(Mono.empty());
        when(userService.resetUserPassword(2L, 1L, "token", "digest")).thenReturn(Mono.empty());

        StepVerifier.create(controller.resetAllPasswords(dto).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.resetUserPassword(2L, dto).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        when(userService.resetAllPasswords(1L, "token", null)).thenReturn(Mono.empty());
        when(userService.resetUserPassword(2L, 1L, "token", null)).thenReturn(Mono.empty());
        StepVerifier.create(controller.resetAllPasswords(null).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.resetUserPassword(2L, null).contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部批量查询与按名称查询用户返回VO列表")
    void internalUserQueriesReturnVoLists() {
        User user = new User();
        user.setId(1L);
        user.setName("alice");
        when(userService.listByIds(List.of(1L))).thenReturn(Flux.just(user));
        when(userService.listAllUserByUsername("ali")).thenReturn(Flux.just(user));

        StepVerifier.create(controller.getUserByIds(new BatchIdsDTO(List.of(1L))))
            .assertNext(result -> assertThat(result.getData()).extracting(UserVO::getId).containsExactly(1L))
            .verifyComplete();
        StepVerifier.create(controller.getUsersByName("ali"))
            .assertNext(result -> assertThat(result.getData()).extracting(UserVO::getName).containsExactly("alice"))
            .verifyComplete();
    }

    @Test
    @DisplayName("GitHub、Google与微信小程序登录绑定接口返回成功")
    void oauthEndpointsReturnSuccess() {
        User user = new User();
        user.setId(1L);
        OAuthIdentityDTO identity = new OAuthIdentityDTO("pid", "login", "name", null, null, null, null);
        OAuthBindDTO bind = new OAuthBindDTO(1L, identity);
        when(userService.findOrCreateGithubUser(any(GithubUserInternalDTO.class))).thenReturn(Mono.just(user));
        when(userService.bindOAuthAccount(1L, "github", identity)).thenReturn(Mono.empty());
        when(userService.unbindOAuthAccount(1L, "github")).thenReturn(Mono.empty());
        when(userService.bindOAuthAccount(1L, "google", identity)).thenReturn(Mono.empty());
        when(userService.unbindOAuthAccount(1L, "google")).thenReturn(Mono.empty());
        when(userService.findOrCreateOAuthUser("google", identity)).thenReturn(Mono.just(user));
        when(userService.findOrCreateOAuthUser("wechat_miniprogram", identity)).thenReturn(Mono.just(user));
        when(userService.bindOAuthAccount(1L, "wechat_miniprogram", identity)).thenReturn(Mono.empty());
        when(userService.unbindOAuthAccount(1L, "wechat_miniprogram")).thenReturn(Mono.empty());

        StepVerifier.create(controller.findOrCreateGithubUser(new GithubUserInternalDTO()))
            .assertNext(result -> assertThat(result.getData().getId()).isEqualTo(1L))
            .verifyComplete();
        StepVerifier.create(controller.bindGithubAccount(bind))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.unbindGithubAccount().contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.bindGoogleAccount(bind))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.unbindGoogleAccount().contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.findOrCreateGoogleUser(identity))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.findOrCreateWechatUser(identity))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.bindWechatAccount(bind))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.unbindWechatAccount().contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("OAuth票据、授权列表与内部统计接口返回对应数据")
    void oauthTicketAndStatisticsEndpointsReturnData() {
        GithubTokenTicketVO ticket = new GithubTokenTicketVO();
        UserLoginVO login = new UserLoginVO();
        AuthorizationListVO auth = new AuthorizationListVO(List.of(),
            new AuthorizationListVO.CanUnbind(true, true, true));
        GithubTokenTicketCreateDTO ticketCreate = new GithubTokenTicketCreateDTO();
        GithubTokenExchangeDTO ticketExchange = new GithubTokenExchangeDTO();
        when(userService.createOAuthTokenTicket("google", ticketCreate)).thenReturn(Mono.just(ticket));
        when(userService.exchangeOAuthTokenTicket("google", ticketExchange)).thenReturn(Mono.just(login));
        when(userService.createOAuthTokenTicket("wechat_miniprogram", ticketCreate))
            .thenReturn(Mono.just(ticket));
        when(userService.exchangeOAuthTokenTicket("wechat_miniprogram", ticketExchange))
            .thenReturn(Mono.just(login));
        when(userService.listAuthorizations(1L)).thenReturn(Mono.just(auth));
        when(userService.isAdminUser(1L)).thenReturn(Mono.just(true));
        when(userService.getNeo4jSyncUsers("2026-01-01")).thenReturn(Mono.just(List.of(new UserSyncVO())));

        StepVerifier.create(controller.createGoogleTokenTicket(ticketCreate))
            .assertNext(result -> assertThat(result.getData()).isSameAs(ticket))
            .verifyComplete();
        StepVerifier.create(controller.exchangeGoogleToken(ticketExchange))
            .assertNext(result -> assertThat(result.getData()).isSameAs(login))
            .verifyComplete();
        StepVerifier.create(controller.createWechatTokenTicket(ticketCreate))
            .assertNext(result -> assertThat(result.getData()).isSameAs(ticket))
            .verifyComplete();
        StepVerifier.create(controller.exchangeWechatToken(ticketExchange))
            .assertNext(result -> assertThat(result.getData()).isSameAs(login))
            .verifyComplete();
        StepVerifier.create(controller.exchangeInternalWechatToken(ticketExchange))
            .assertNext(result -> assertThat(result.getData()).isSameAs(login))
            .verifyComplete();
        StepVerifier.create(controller.listAuthorizations().contextWrite(context(1L, "token")))
            .assertNext(result -> assertThat(result.getData()).isSameAs(auth))
            .verifyComplete();
        StepVerifier.create(controller.isAdminUser(1L))
            .assertNext(result -> assertThat(result.getData()).isTrue())
            .verifyComplete();
        StepVerifier.create(controller.getNeo4jSyncUsers("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
    }

    @Test
    @DisplayName("授权列表VO构造异常时错误透传")
    void authorizationExceptionPropagates() {
        when(userService.listAuthorizations(2L)).thenReturn(Mono.error(new IllegalStateException("boom")));

        StepVerifier.create(controller.listAuthorizations().contextWrite(context(2L, "token")))
            .expectError(IllegalStateException.class)
            .verify();
    }

    private static SmsCodeSendDTO sms(String phone) {
        SmsCodeSendDTO dto = new SmsCodeSendDTO();
        dto.setPhone(phone);
        dto.setType("login");
        return dto;
    }

    private static Context context(Long userId, String token) {
        return Context.of(UserContext.CONTEXT_KEY_USER_ID, userId, UserContext.CONTEXT_KEY_TOKEN, token);
    }
}
