package com.hcsy.spring.web.controller;

import static org.hamcrest.Matchers.equalTo;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.hcsy.spring.application.service.ImageCaptchaService;
import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.application.service.UserService.EmailCodeSendOutcome;
import com.hcsy.spring.application.service.UserService.SmsCodeSendOutcome;
import com.hcsy.spring.common.constants.HeaderNames;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.entity.dto.AiUserProfileDTO;
import com.hcsy.spring.entity.dto.AuthIdentityDTO;
import com.hcsy.spring.entity.dto.BindEmailDTO;
import com.hcsy.spring.entity.dto.BindPhoneDTO;
import com.hcsy.spring.entity.dto.EmailLoginDTO;
import com.hcsy.spring.entity.dto.GithubTokenExchangeDTO;
import com.hcsy.spring.entity.dto.GithubTokenTicketCreateDTO;
import com.hcsy.spring.entity.dto.LoginDTO;
import com.hcsy.spring.entity.dto.OAuthBindDTO;
import com.hcsy.spring.entity.dto.OAuthIdentityDTO;
import com.hcsy.spring.entity.dto.RefreshTokenDTO;
import com.hcsy.spring.entity.dto.ResetPasswordDTO;
import com.hcsy.spring.entity.dto.SmsLoginDTO;
import com.hcsy.spring.entity.dto.SmsResetPasswordDTO;
import com.hcsy.spring.entity.dto.UserCreateDTO;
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

@WebFluxTest(controllers = UserController.class)
@Import(JacksonConfig.class)
class UserControllerTest {

    private static final String DIGEST = "a".repeat(64);

    @Autowired
    private WebTestClient client;

    @MockBean
    private UserService userService;
    @MockBean
    private TokenService tokenService;
    @MockBean
    private ImageCaptchaService imageCaptchaService;
    @MockBean
    private SimpleLogger simpleLogger;

    @Test
    @DisplayName("分页与全量用户查询通过 HTTP 查询参数与路由返回结果")
    void listUsersQueriesReturnResults() {
        UserListVO list = new UserListVO();
        when(userService.listUsersWithFilter(1, 10, "alice")).thenReturn(Mono.just(list));
        when(userService.getAllUsers(null)).thenReturn(Mono.just(list));
        when(userService.getAllAiUsers()).thenReturn(Mono.just(list));

        client.get().uri("/users?username=alice").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
        client.get().uri("/users/all").exchange().expectStatus().isOk();
        client.get().uri("/users/ai").exchange().expectStatus().isOk();
        client.get().uri("/users/internal/ai").exchange().expectStatus().isOk();
    }

    @Test
    @DisplayName("AI 用户创建与更新走 HTTP JSON 绑定，邮箱格式非法时返回 400")
    void aiUserEndpointsBindJsonAndValidateEmail() {
        User user = new User();
        user.setId(3L);
        user.setName("ai-user");
        AiUserProfileDTO profile = new AiUserProfileDTO("ai-user", "a@b.com", null, null);
        when(userService.createAiUser(any(AiUserProfileDTO.class))).thenReturn(Mono.just(user));
        when(userService.updateAiUser(eq(3L), any(AiUserProfileDTO.class))).thenReturn(Mono.empty());

        client.post().uri("/users/internal/ai").contentType(MediaType.APPLICATION_JSON).bodyValue(profile)
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data.name").value(equalTo("ai-user"));
        client.put().uri("/users/internal/ai/3").contentType(MediaType.APPLICATION_JSON).bodyValue(profile)
            .exchange().expectStatus().isOk();
        client.post().uri("/users/internal/ai").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"name\":\"ai\",\"email\":\"not-an-email\"}")
            .exchange().expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("新增用户参数缺失返回 400，合法创建与批量删除解析正确")
    void userWriteEndpointsValidateAndBind() {
        User user = new User();
        user.setId(9L);
        when(userService.createUser(any(UserCreateDTO.class))).thenReturn(Mono.just(user));
        when(userService.deleteUserAndStatusById(1L)).thenReturn(Mono.empty());
        when(userService.deleteUsersAndStatusByIds(List.of(1L, 2L))).thenReturn(Mono.empty());

        UserCreateDTO createDto = new UserCreateDTO();
        createDto.setName("bob");
        client.post().uri("/users").contentType(MediaType.APPLICATION_JSON).bodyValue(createDto)
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data").value(equalTo(9));
        client.post().uri("/users").contentType(MediaType.APPLICATION_JSON).bodyValue("{}")
            .exchange().expectStatus().isBadRequest();
        client.delete().uri("/users/1").exchange().expectStatus().isOk();
        client.delete().uri("/users/batch/1,2").exchange().expectStatus().isOk();

        verify(userService).deleteUsersAndStatusByIds(List.of(1L, 2L));
    }

    @Test
    @DisplayName("查询用户详情存在与缺失返回 200 与 HTTP 404")
    void getUserByIdHandlesPresentAndMissing() {
        UserVO vo = new UserVO();
        vo.setId(1L);
        when(userService.getUserDetail(1L)).thenReturn(Mono.just(vo));
        when(userService.getUserDetail(2L)).thenReturn(Mono.empty());

        client.get().uri("/users/1").exchange().expectBody().jsonPath("$.data.id").value(equalTo(1));
        client.get().uri("/users/internal/1").exchange().expectStatus().isOk();
        client.get().uri("/users/2").exchange().expectStatus().isNotFound().expectBody().jsonPath("$.code")
            .value(equalTo(404));
    }

    @Test
    @DisplayName("更新用户信息与状态通过请求头上下文传入当前用户")
    void updateUserEndpointsUseContextAndQuery() {
        when(userService.updateUserInfo(any(UserUpdateDTO.class), eq(1L))).thenReturn(Mono.empty());
        when(userService.updateUserStatus(1L, "online")).thenReturn(Mono.empty());

        client.put().uri("/users").header(HeaderNames.USER_ID, "1")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"id\":1,\"name\":\"alice\"}")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));

        client.put().uri("/users/status/1?status=online")
            .exchange().expectStatus().isOk();

        verify(userService).updateUserInfo(any(UserUpdateDTO.class), eq(1L));
    }

    @Test
    @DisplayName("获取图形验证码返回下划线字段 JSON")
    void getImageCaptchaReturnsCaptcha() {
        ImageCaptchaVO vo = new ImageCaptchaVO();
        vo.setCaptchaId("captcha");
        when(imageCaptchaService.createCaptcha()).thenReturn(Mono.just(vo));

        client.get().uri("/users/captcha").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.data.captcha_id").value(equalTo("captcha"));
    }

    @Test
    @DisplayName("登录、刷新与 GitHub 票据接口完成 HTTP 反序列化并校验登录参数")
    void tokenEndpointsBindBodiesAndValidate() {
        UserLoginVO login = new UserLoginVO();
        when(userService.login(any(LoginDTO.class))).thenReturn(Mono.just(login));
        when(tokenService.refreshToken("refresh")).thenReturn(Mono.just(new TokenRefreshVO()));
        when(userService.createGithubTokenTicket(any(GithubTokenTicketCreateDTO.class)))
            .thenReturn(Mono.just(new GithubTokenTicketVO()));
        when(userService.exchangeGithubTokenTicket(any(GithubTokenExchangeDTO.class))).thenReturn(Mono.just(login));

        LoginDTO loginDto = new LoginDTO();
        loginDto.setName("alice");
        loginDto.setPassword(DIGEST);
        loginDto.setCaptchaId("c1");
        loginDto.setCaptchaText("1234");
        client.post().uri("/users/login").contentType(MediaType.APPLICATION_JSON).bodyValue(loginDto)
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
        client.post().uri("/users/login").contentType(MediaType.APPLICATION_JSON).bodyValue("{}")
            .exchange().expectStatus().isBadRequest();

        RefreshTokenDTO refreshDto = new RefreshTokenDTO();
        refreshDto.setRefreshToken("refresh");
        client.post().uri("/users/token/refresh").contentType(MediaType.APPLICATION_JSON).bodyValue(refreshDto)
            .exchange().expectStatus().isOk();
        client.post().uri("/users/internal/github/token-ticket").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(new GithubTokenTicketCreateDTO(1L, "alice"))
            .exchange().expectStatus().isOk();
        client.post().uri("/users/github/token").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(new GithubTokenExchangeDTO("ticket"))
            .exchange().expectStatus().isOk();
    }

    @Test
    @DisplayName("网关令牌校验通过时返回身份响应头")
    void validateGatewayAccessTokenReturnsIdentityHeaders() {
        when(tokenService.validateGatewayAccessToken("Bearer token", "access", "/articles"))
            .thenReturn(Mono.just(new AuthIdentityDTO(1L, "alice", "session-1")));

        client.get().uri("/users/auth/validate")
            .header(HttpHeaders.AUTHORIZATION, "Bearer token")
            .header(HeaderNames.ACCESS_TOKEN, "access")
            .header(HeaderNames.FORWARDED_URI, "/articles")
            .exchange()
            .expectStatus().isOk()
            .expectHeader().valueEquals(HeaderNames.USER_ID, "1")
            .expectHeader().valueEquals(HeaderNames.USERNAME, "alice")
            .expectHeader().valueEquals(HeaderNames.SESSION_ID, "session-1");
    }

    @Test
    @DisplayName("登出缺少 Bearer 头返回 HTTP 401，携带头时经上下文解析令牌并清理会话")
    void logoutUsesBearerHeaderFromContext() {
        when(tokenService.removeSessionByAccessToken("token")).thenReturn(Mono.empty());

        client.post().uri("/users/logout").exchange()
            .expectStatus().isUnauthorized().expectBody().jsonPath("$.code").value(equalTo(401));
        client.post().uri("/users/logout").header(HttpHeaders.AUTHORIZATION, "Bearer token").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
    }

    @Test
    @DisplayName("强制下线用户存在与不存在分别返回 200 与 HTTP 404")
    void forceLogoutUserMapsFlag() {
        when(userService.forceLogoutUser(1L)).thenReturn(Mono.just(true));
        when(userService.forceLogoutUser(2L)).thenReturn(Mono.just(false));

        client.post().uri("/users/force-logout/1").exchange().expectStatus().isOk();
        client.post().uri("/users/force-logout/2").exchange().expectStatus().isNotFound();
    }

    @Test
    @DisplayName("踢出其他设备缺上下文返回 HTTP 401，带用户与令牌头返回设备信息")
    void kickOtherDevicesUsesHttpHeaders() {
        when(userService.kickOtherDevices(1L, "token")).thenReturn(Mono.just(new KickOtherDevicesVO()));

        client.post().uri("/users/kick-other-devices").exchange().expectStatus().isUnauthorized();
        client.post().uri("/users/kick-other-devices")
            .header(HeaderNames.USER_ID, "1").header(HttpHeaders.AUTHORIZATION, "Bearer token")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
    }

    @Test
    @DisplayName("注册成功返回用户 ID，验证码缺失返回 400")
    void registerUserValidatesAndReturnsId() {
        User user = new User();
        user.setId(12L);
        when(userService.registerUser(any(UserRegisterDTO.class))).thenReturn(Mono.just(user));

        UserRegisterDTO dto = new UserRegisterDTO();
        dto.setName("bob");
        dto.setVerificationCode("123456");
        client.post().uri("/users/register").contentType(MediaType.APPLICATION_JSON).bodyValue(dto)
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data").value(equalTo(12));
        client.post().uri("/users/register").contentType(MediaType.APPLICATION_JSON).bodyValue("{}")
            .exchange().expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("邮箱验证码接口解析 query 与 body 参数优先级并映射全部业务结果 HTTP 状态")
    void sendVerificationCodeMapsOutcomes() {
        when(userService.sendVerificationCode("body@example.com", "login"))
            .thenReturn(Mono.just(EmailCodeSendOutcome.SENT));
        when(userService.sendVerificationCode("query@example.com", "register"))
            .thenReturn(Mono.just(EmailCodeSendOutcome.INVALID_EMAIL));
        when(userService.sendVerificationCode("ignored@example.com", "reset"))
            .thenReturn(Mono.just(EmailCodeSendOutcome.INVALID_TYPE));
        when(userService.sendVerificationCode("exists@example.com", "register"))
            .thenReturn(Mono.just(EmailCodeSendOutcome.EMAIL_EXISTS));
        when(userService.sendVerificationCode("missing@example.com", "register"))
            .thenReturn(Mono.just(EmailCodeSendOutcome.EMAIL_NOT_FOUND));

        client.post().uri("/users/email/send?email= &type= ")
            .contentType(MediaType.APPLICATION_JSON).bodyValue("{\"email\":\"body@example.com\",\"type\":\"login\"}")
            .exchange().expectStatus().isOk();
        client.post().uri("/users/email/send?email=query@example.com&type=register")
            .exchange().expectStatus().isEqualTo(422);
        client.post().uri("/users/email/send").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"email\":\"ignored@example.com\",\"type\":\"reset\"}")
            .exchange().expectStatus().isBadRequest();
        client.post().uri("/users/email/send?email=exists@example.com")
            .exchange().expectStatus().isEqualTo(409);
        client.post().uri("/users/email/send?email=missing@example.com&type=register")
            .exchange().expectStatus().isNotFound();
    }

    @Test
    @DisplayName("邮箱登录、绑定与重置密码走 HTTP 请求并绑定登录用户")
    void emailEndpointsBindAndUseContext() {
        when(userService.emailLogin(any(EmailLoginDTO.class))).thenReturn(Mono.just(new UserLoginVO()));
        when(userService.bindEmail(1L, "a@b.com", "123456")).thenReturn(Mono.empty());
        when(userService.resetPassword(any(ResetPasswordDTO.class), eq(1L), eq("token"))).thenReturn(Mono.empty());

        EmailLoginDTO login = new EmailLoginDTO();
        login.setEmail("a@b.com");
        login.setVerificationCode("123456");
        login.setCaptchaId("c1");
        login.setCaptchaText("1234");
        client.post().uri("/users/email-login").contentType(MediaType.APPLICATION_JSON).bodyValue(login)
            .exchange().expectStatus().isOk();

        BindEmailDTO bind = new BindEmailDTO();
        bind.setEmail("a@b.com");
        bind.setVerificationCode("123456");
        client.post().uri("/users/email/bind").header(HeaderNames.USER_ID, "1")
            .contentType(MediaType.APPLICATION_JSON).bodyValue(bind).exchange().expectStatus().isOk();

        ResetPasswordDTO reset = new ResetPasswordDTO();
        reset.setEmail("a@b.com");
        reset.setVerificationCode("123456");
        reset.setNewPassword(DIGEST);
        client.post().uri("/users/email/reset-password").header(HeaderNames.USER_ID, "1")
            .header(HttpHeaders.AUTHORIZATION, "Bearer token")
            .contentType(MediaType.APPLICATION_JSON).bodyValue(reset).exchange().expectStatus().isOk();
    }

    @Test
    @DisplayName("短信验证码接口同时覆盖 Bean Validation 400 与业务结果状态映射")
    void sendSmsVerificationCodeValidatesAndMapsOutcomes() {
        when(userService.sendSmsVerificationCode("13800000000", "login"))
            .thenReturn(Mono.just(SmsCodeSendOutcome.SENT));
        when(userService.sendSmsVerificationCode("13800000001", "login"))
            .thenReturn(Mono.just(SmsCodeSendOutcome.INVALID_PHONE));
        when(userService.sendSmsVerificationCode("13800000002", "login"))
            .thenReturn(Mono.just(SmsCodeSendOutcome.INVALID_TYPE));
        when(userService.sendSmsVerificationCode("13800000003", "login"))
            .thenReturn(Mono.just(SmsCodeSendOutcome.PHONE_NOT_FOUND));

        client.post().uri("/users/sms/send").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"phone\":\"123\",\"type\":\"login\"}").exchange().expectStatus().isBadRequest();
        client.post().uri("/users/sms/send").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(smsJson("13800000000")).exchange().expectStatus().isOk();
        client.post().uri("/users/sms/send").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(smsJson("13800000001")).exchange().expectStatus().isEqualTo(422);
        client.post().uri("/users/sms/send").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(smsJson("13800000002")).exchange().expectStatus().isBadRequest();
        client.post().uri("/users/sms/send").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(smsJson("13800000003")).exchange().expectStatus().isNotFound();
    }

    @Test
    @DisplayName("短信登录、绑定与重置密码返回成功")
    void smsPasswordEndpointsReturnSuccess() {
        when(userService.smsLogin(any(SmsLoginDTO.class))).thenReturn(Mono.just(new UserLoginVO()));
        when(userService.bindPhone(1L, "13800000000", "123456")).thenReturn(Mono.empty());
        when(userService.resetPasswordBySms(any(SmsResetPasswordDTO.class), eq(1L), eq("token")))
            .thenReturn(Mono.empty());

        SmsLoginDTO login = new SmsLoginDTO();
        login.setPhone("13800000000");
        login.setVerificationCode("123456");
        login.setCaptchaId("c1");
        login.setCaptchaText("1234");
        client.post().uri("/users/sms-login").contentType(MediaType.APPLICATION_JSON).bodyValue(login)
            .exchange().expectStatus().isOk();

        BindPhoneDTO bind = new BindPhoneDTO();
        bind.setPhone("13800000000");
        bind.setVerificationCode("123456");
        client.post().uri("/users/sms/bind").header(HeaderNames.USER_ID, "1")
            .contentType(MediaType.APPLICATION_JSON).bodyValue(bind).exchange().expectStatus().isOk();

        SmsResetPasswordDTO reset = new SmsResetPasswordDTO();
        reset.setPhone("13800000000");
        reset.setVerificationCode("123456");
        reset.setNewPassword(DIGEST);
        client.post().uri("/users/sms/reset-password").header(HeaderNames.USER_ID, "1")
            .header(HttpHeaders.AUTHORIZATION, "Bearer token")
            .contentType(MediaType.APPLICATION_JSON).bodyValue(reset).exchange().expectStatus().isOk();
    }

    @Test
    @DisplayName("管理员重置密码支持空请求体与摘要校验失败 400")
    void resetPasswordAdminEndpointsValidateAndBindContext() {
        when(userService.resetAllPasswords(eq(1L), eq("token"), any())).thenReturn(Mono.empty());
        when(userService.resetUserPassword(eq(2L), eq(1L), eq("token"), any())).thenReturn(Mono.empty());

        client.post().uri("/users/admin/reset-all-passwords")
            .header(HeaderNames.USER_ID, "1").header(HttpHeaders.AUTHORIZATION, "Bearer token")
            .exchange().expectStatus().isOk();
        client.post().uri("/users/admin/reset-password/2")
            .header(HeaderNames.USER_ID, "1").header(HttpHeaders.AUTHORIZATION, "Bearer token")
            .exchange().expectStatus().isOk();
        client.post().uri("/users/admin/reset-password/2")
            .header(HeaderNames.USER_ID, "1").header(HttpHeaders.AUTHORIZATION, "Bearer token")
            .contentType(MediaType.APPLICATION_JSON).bodyValue("{\"password\":\"short\"}")
            .exchange().expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("内部批量查询、按名查询与统计接口返回列表")
    void internalUserQueriesReturnLists() {
        User user = new User();
        user.setId(1L);
        user.setName("alice");
        when(userService.listByIds(List.of(1L))).thenReturn(Flux.just(user));
        when(userService.listAllUserByUsername("ali")).thenReturn(Flux.just(user));
        when(userService.isAdminUser(1L)).thenReturn(Mono.just(true));
        when(userService.getNeo4jSyncUsers("2026-01-01")).thenReturn(Mono.just(List.of(new UserSyncVO())));

        client.post().uri("/users/internal/batch").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"ids\":[1]}").exchange().expectBody().jsonPath("$.data[0].id").value(equalTo(1));
        client.get().uri("/users/internal/by-name?name=ali")
            .exchange().expectBody().jsonPath("$.data[0].name").value(equalTo("alice"));
        client.get().uri("/users/internal/is-admin/1").exchange().expectBody().jsonPath("$.data").value(equalTo(true));
        client.get().uri("/users/internal/neo4j-sync?updatedAfter=2026-01-01")
            .exchange().expectBody().jsonPath("$.data.length()").value(equalTo(1));
    }

    @Test
    @DisplayName("GitHub、Google 与微信绑定解绑接口使用请求上下文身份")
    void oauthBindUnbindEndpointsUseContext() {
        OAuthIdentityDTO identity = new OAuthIdentityDTO("pid", "login", "name", null, null, null, null);
        OAuthBindDTO bind = new OAuthBindDTO(1L, identity);
        when(userService.bindOAuthAccount(eq(1L), any(String.class), any(OAuthIdentityDTO.class)))
            .thenReturn(Mono.empty());
        when(userService.unbindOAuthAccount(1L, "github")).thenReturn(Mono.empty());
        when(userService.unbindOAuthAccount(1L, "google")).thenReturn(Mono.empty());
        when(userService.unbindOAuthAccount(1L, "wechat_miniprogram")).thenReturn(Mono.empty());
        when(userService.findOrCreateOAuthUser(eq("google"), any())).thenReturn(Mono.just(new User()));
        when(userService.findOrCreateOAuthUser(eq("wechat_miniprogram"), any())).thenReturn(Mono.just(new User()));

        client.post().uri("/users/internal/github/bind").contentType(MediaType.APPLICATION_JSON).bodyValue(bind)
            .exchange().expectStatus().isOk();
        client.post().uri("/users/github/unbind").header(HeaderNames.USER_ID, "1").exchange().expectStatus().isOk();
        client.post().uri("/users/internal/google/bind").contentType(MediaType.APPLICATION_JSON).bodyValue(bind)
            .exchange().expectStatus().isOk();
        client.post().uri("/users/google/unbind").header(HeaderNames.USER_ID, "1").exchange().expectStatus().isOk();
        client.post().uri("/users/internal/google-user").contentType(MediaType.APPLICATION_JSON).bodyValue(identity)
            .exchange().expectStatus().isOk();
        client.post().uri("/users/internal/wechat-miniprogram-user").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(identity).exchange().expectStatus().isOk();
        client.post().uri("/users/internal/wechat-miniprogram/bind").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(bind).exchange().expectStatus().isOk();
        client.post().uri("/users/wechat-miniprogram/unbind").header(HeaderNames.USER_ID, "1").exchange().expectStatus()
            .isOk();
    }

    @Test
    @DisplayName("OAuth 票据、授权列表与异常 HTTP 映射返回对应状态")
    void oauthTicketAndExceptionMapOverHttp() {
        GithubTokenTicketVO ticket = new GithubTokenTicketVO();
        UserLoginVO login = new UserLoginVO();
        AuthorizationListVO auth = new AuthorizationListVO(List.of(),
            new AuthorizationListVO.CanUnbind(true, true, true));
        when(userService.createOAuthTokenTicket(eq("google"), any())).thenReturn(Mono.just(ticket));
        when(userService.exchangeOAuthTokenTicket(eq("google"), any())).thenReturn(Mono.just(login));
        when(userService.createOAuthTokenTicket(eq("wechat_miniprogram"), any())).thenReturn(Mono.just(ticket));
        when(userService.exchangeOAuthTokenTicket(eq("wechat_miniprogram"), any())).thenReturn(Mono.just(login));
        when(userService.listAuthorizations(1L)).thenReturn(Mono.just(auth));
        when(userService.listAuthorizations(2L)).thenReturn(Mono.error(new IllegalStateException("boom")));

        GithubTokenTicketCreateDTO create = new GithubTokenTicketCreateDTO(1L, "alice");
        GithubTokenExchangeDTO exchange = new GithubTokenExchangeDTO("ticket");
        client.post().uri("/users/internal/google/token-ticket").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(create).exchange().expectStatus().isOk();
        client.post().uri("/users/google/token").contentType(MediaType.APPLICATION_JSON).bodyValue(exchange).exchange()
            .expectStatus().isOk();
        client.post().uri("/users/internal/wechat-miniprogram/token-ticket").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(create).exchange().expectStatus().isOk();
        client.post().uri("/users/wechat-miniprogram/token").contentType(MediaType.APPLICATION_JSON).bodyValue(exchange)
            .exchange().expectStatus().isOk();
        client.post().uri("/users/internal/wechat-miniprogram/token").contentType(MediaType.APPLICATION_JSON)
            .bodyValue(exchange).exchange().expectStatus().isOk();
        client.get().uri("/users/me/authorizations").header(HeaderNames.USER_ID, "1")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));

        client.get().uri("/users/me/authorizations").header(HeaderNames.USER_ID, "2")
            .exchange().expectStatus().isEqualTo(500).expectBody().jsonPath("$.code").value(equalTo(500));
    }

    private static String smsJson(String phone) {
        return "{\"phone\":\"" + phone + "\",\"type\":\"login\"}";
    }

}
