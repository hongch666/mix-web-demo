package com.hcsy.spring.web.controller;

import java.util.Arrays;
import java.util.List;
import java.util.stream.Collectors;

import org.springdoc.core.annotations.ParameterObject;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.ImageCaptchaService;
import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HeaderNames;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.ParamSource;
import com.hcsy.spring.common.constants.SyncChangeType;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.dto.AdminResetPasswordDTO;
import com.hcsy.spring.entity.dto.AiUserProfileDTO;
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
import com.hcsy.spring.entity.vo.AuthorizationListVO;
import com.hcsy.spring.entity.vo.GithubTokenTicketVO;
import com.hcsy.spring.entity.vo.ImageCaptchaVO;
import com.hcsy.spring.entity.vo.KickOtherDevicesVO;
import com.hcsy.spring.entity.vo.TokenRefreshVO;
import com.hcsy.spring.entity.vo.UserListVO;
import com.hcsy.spring.entity.vo.UserLoginVO;
import com.hcsy.spring.entity.vo.UserSyncVO;
import com.hcsy.spring.entity.vo.UserVO;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.security.annotation.RequireInternalToken;
import com.hcsy.spring.web.security.annotation.RequirePermission;
import com.hcsy.spring.web.swagger.annotation.ApiErrorCode;
import com.hcsy.spring.web.sync.annotation.DataSync;

import cn.hutool.core.bean.BeanUtil;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.headers.Header;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 用户控制器，聚合 /users 下的注册登录（含邮箱、GitHub与票据兑换）、验证码、用户增删改查、令牌刷新与多设备管理等接口
 */
@RestController
@RequestMapping("/users")
@RequiredArgsConstructor
@Tag(name = "用户模块", description = "用户管理功能相关API，包括用户注册、登录、信息管理、验证码等")
public class UserController {
    private final UserService userService;
    private final TokenService tokenService;
    private final ImageCaptchaService imageCaptchaService;

    /** 分页返回用户列表并支持用户名模糊查询，实时附带登录状态与设备数，仅管理员可用 */
    @GetMapping()
    @Operation(summary = "获取用户信息", description = "分页获取用户信息列表，并支持用户名模糊查询，实时返回用户登录状态和设备数")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.USER, paramSource = ParamSource.QUERY)
    @ApiLog("获取用户信息")
    public Mono<Result<UserListVO>> listUsers(@ParameterObject @ModelAttribute UserQueryDTO queryDTO) {
        return userService.listUsersWithFilter(queryDTO.getPage(), queryDTO.getSize(), queryDTO.getUsername())
            .map(Result::success);
    }

    /** 不分页返回全部用户列表 */
    @GetMapping("/all")
    @Operation(summary = "获取所有用户", description = "获取所有用户列表（不分页）")
    @ApiLog("获取所有用户")
    public Mono<Result<UserListVO>> getAllUsers() {
        return userService.getAllUsers(null).map(Result::success);
    }

    /** 不分页返回 role 为 ai 的AI用户列表 */
    @GetMapping("/ai")
    @Operation(summary = "获取所有AI用户", description = "获取 role 为 ai 的用户列表，不分页")
    @ApiLog("获取所有AI用户")
    public Mono<Result<UserListVO>> getAllAiUsers() {
        return userService.getAllAiUsers().map(Result::success);
    }

    /** 内部接口，返回 role 为 ai 的用户列表，供内部服务按用户名解析 AI 评论作者 */
    @GetMapping("/internal/ai")
    @Operation(summary = "获取所有AI用户（内部）", description = "获取 role 为 ai 的用户列表，供内部服务按用户名解析 AI 评论作者")
    @RequireInternalToken
    @ApiLog(value = "内部获取所有AI用户", skipMq = true)
    public Mono<Result<UserListVO>> getAllAiUsersInternal() {
        return userService.getAllAiUsers().map(Result::success);
    }

    /** 创建 AI 用户资料 */
    @PostMapping("/internal/ai")
    @Operation(summary = "创建 AI 用户（内部）")
    @RequireInternalToken
    @ApiLog(value = "内部创建 AI 用户", skipMq = true, excludeFields = { "email" })
    public Mono<Result<UserVO>> createAiUser(@Valid @RequestBody AiUserProfileDTO profile) {
        return userService.createAiUser(profile)
            .map(user -> Result.success(BeanUtil.copyProperties(user, UserVO.class)));
    }

    /** 更新指定 AI 用户的资料 */
    @PutMapping("/internal/ai/{id}")
    @Operation(summary = "更新 AI 用户资料（内部）")
    @RequireInternalToken
    @ApiLog(value = "内部更新 AI 用户资料", skipMq = true, excludeFields = { "email" })
    public Mono<Result<Void>> updateAiUser(@PathVariable Long id, @Valid @RequestBody AiUserProfileDTO profile) {
        return userService.updateAiUser(id, profile).thenReturn(Result.<Void>success());
    }

    /** 管理员创建新用户并返回新用户ID，未传密码时使用配置中的默认密码 */
    @PostMapping
    @Operation(summary = "新增用户", description = "管理员填写邮箱并可选填写手机号，不传密码时使用配置中的默认密码")
    @ApiErrorCode(code = "409", description = "用户名、邮箱或手机号已被占用")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.USER, paramSource = ParamSource.BODY,
        paramName = "id")
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.INSERT, description = "新增用户后同步图谱与数仓")
    @ApiLog(value = "新增用户", excludeFields = { "password", "email", "phone" })
    public Mono<Result<Long>> addUser(@Valid @RequestBody UserCreateDTO userDto) {
        return userService.createUser(userDto).map(user -> Result.success(user.getId()));
    }

    /** 按ID删除用户及其登录状态记录，仅管理员可用 */
    @DeleteMapping("/{id}")
    @Operation(summary = "删除用户", description = "根据id删除用户")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.USER, paramSource = ParamSource.PATH_SINGLE,
        paramName = "id")
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.DELETE, description = "删除用户后同步图谱与数仓")
    @ApiLog("删除用户")
    public Mono<Result<Void>> deleteUser(@PathVariable Long id) {
        return userService.deleteUserAndStatusById(id).thenReturn(Result.<Void>success());
    }

    /** 按逗号分隔的ID列表批量删除用户及其登录状态，仅管理员可用 */
    @DeleteMapping("/batch/{ids}")
    @Operation(summary = "批量删除用户", description = "根据id数组批量删除用户，多个id用英文逗号分隔")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.USER, paramSource = ParamSource.PATH_SINGLE,
        paramName = "ids")
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.DELETE, description = "批量删除用户后同步图谱与数仓")
    @ApiLog("批量删除用户")
    public Mono<Result<Void>> deleteUsers(@PathVariable String ids) {
        List<Long> idList = Arrays.stream(ids.split(","))
            .map(String::trim)
            .filter(s -> !s.isEmpty())
            .map(Long::valueOf)
            .toList();
        return userService.deleteUsersAndStatusByIds(idList).thenReturn(Result.<Void>success());
    }

    /** 按ID返回用户详情及其登录状态与在线设备数，不存在时返回404 */
    @GetMapping("/{id}")
    @Operation(summary = "查询用户", description = "根据id查询用户，返回用户信息及其登录状态和设备数")
    @ApiErrorCode(code = "404", description = "用户不存在")
    @ApiLog("查询用户")
    public Mono<Result<UserVO>> getUserById(@PathVariable Long id) {
        return findUserDetail(id);
    }

    /** 供内部服务查询用户详情 */
    @GetMapping("/internal/{id}")
    @Operation(summary = "查询用户（内部）", description = "根据ID查询用户信息及其登录状态和设备数")
    @ApiErrorCode(code = "404", description = "用户不存在")
    @RequireInternalToken
    @ApiLog(value = "内部查询用户", skipMq = true)
    public Mono<Result<UserVO>> getInternalUserById(@PathVariable Long id) {
        return findUserDetail(id);
    }

    /** 根据更新DTO修改用户信息，需管理员或本人权限 */
    @PutMapping
    @Operation(summary = "修改用户", description = "管理员可选填密码、邮箱和手机号，普通用户通过验证码接口修改这些字段")
    @ApiErrorCode(code = "403", description = "只有管理员可以直接修改角色、密码、邮箱或手机号")
    @ApiErrorCode(code = "409", description = "用户名、邮箱或手机号已被占用")
    @RequirePermission(roles = {
        "admin" }, allowSelf = true, businessType = BusinessType.USER, paramSource = ParamSource.BODY, paramName = "id")
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.UPDATE, description = "修改用户后同步图谱与数仓")
    @ApiLog(value = "修改用户", excludeFields = { "password", "email", "phone" })
    public Mono<Result<Void>> updateUser(@Valid @RequestBody UserUpdateDTO userDto) {
        return Mono.deferContextual(ctx -> userService.updateUserInfo(userDto, UserContext.getUserId(ctx)))
            .thenReturn(Result.<Void>success());
    }

    /** 按用户ID修改存储在Redis中的用户状态 */
    @PutMapping("/status/{id}")
    @Operation(summary = "修改用户状态", description = "根据用户ID修改用户状态（存储在Redis中）")
    @RequirePermission(roles = {
        "admin" }, allowSelf = true, businessType = BusinessType.USER, paramSource = ParamSource.PATH_SINGLE,
        paramName = "id")
    @ApiLog("修改用户状态")
    public Mono<Result<Void>> updateUserStatus(@PathVariable Long id, @RequestParam String status) {
        return userService.updateUserStatus(id, status).thenReturn(Result.<Void>success());
    }

    /** 生成图形验证码，返回验证码ID与base64图片数据，验证码缓存5分钟后过期 */
    @GetMapping("/captcha")
    @Operation(summary = "获取图形验证码", description = "生成图形验证码，返回验证码ID和base64图片数据，验证码缓存到Redis并在5分钟后过期")
    @ApiLog("获取图形验证码")
    public Mono<Result<ImageCaptchaVO>> getImageCaptcha() {
        return imageCaptchaService.createCaptcha().map(Result::success);
    }

    /** 用户名密码登录，校验图形验证码后返回JWT令牌并将会话写入Redis */
    @PostMapping("/login")
    @Operation(summary = "用户登录", description = "根据用户名和密码进行登录，成功后返回JWT令牌，Token保存到Redis")
    @ApiLog(value = "用户登录", excludeFields = { "password" })
    public Mono<Result<UserLoginVO>> login(@Valid @RequestBody LoginDTO loginDTO) {
        return userService.login(loginDTO).map(Result::success);
    }

    /** 供网关校验访问令牌，校验通过后以 X-User-Id、X-Username、X-Session-Id 响应头返回用户身份 */
    @GetMapping("/auth/validate")
    @Operation(summary = "校验网关访问令牌", description = "校验访问令牌并返回用户身份请求头")
    @ApiResponses({
        @ApiResponse(responseCode = "200", description = "校验通过，用户身份通过响应头返回，响应体为空", headers = {
            @Header(name = "X-User-Id", description = "用户ID", schema = @Schema(implementation = String.class)),
            @Header(name = "X-Username", description = "用户名", schema = @Schema(implementation = String.class)),
            @Header(name = "X-Session-Id", description = "会话ID", schema = @Schema(implementation = String.class)) }) })
    @ApiLog(value = "校验网关访问令牌", skipMq = true)
    public Mono<ResponseEntity<Void>> validateGatewayAccessToken(
        @RequestHeader(value = HttpHeaders.AUTHORIZATION, required = false) String authorization,
        @RequestHeader(value = HeaderNames.ACCESS_TOKEN, required = false) String accessToken,
        @RequestHeader(value = HeaderNames.FORWARDED_URI, required = false) String forwardedUri) {
        return tokenService.validateGatewayAccessToken(authorization, accessToken, forwardedUri)
            .map(identity -> ResponseEntity.ok()
                .header(HeaderNames.USER_ID, String.valueOf(identity.getUserId()))
                .header(HeaderNames.USERNAME, identity.getUsername())
                .header(HeaderNames.SESSION_ID, identity.getSessionId())
                .build());
    }

    /** 内部接口，GitHub回调成功后生成本站一次性登录票据 */
    @PostMapping("/internal/github/token-ticket")
    @Operation(summary = "生成 GitHub 登录票据", description = "在 GitHub 回调成功后生成本站登录票据")
    @RequireInternalToken
    @ApiLog(value = "生成 GitHub 登录票据", skipMq = true)
    public Mono<Result<GithubTokenTicketVO>> createGithubTokenTicket(
        @Valid @RequestBody GithubTokenTicketCreateDTO dto) {
        return userService.createGithubTokenTicket(dto).map(Result::success);
    }

    /** 前端使用一次性ticket换取本站登录Token，成功后立即删除ticket防止重放 */
    @PostMapping("/github/token")
    @Operation(summary = "获取 GitHub 登录 Token", description = "前端使用一次性 ticket 换取本站登录 token，成功后立即删除 ticket")
    @ApiLog(value = "获取 GitHub 登录 Token", excludeFields = { "ticket" })
    public Mono<Result<UserLoginVO>> exchangeGithubToken(@Valid @RequestBody GithubTokenExchangeDTO dto) {
        return userService.exchangeGithubTokenTicket(dto).map(Result::success);
    }

    /** 从上下文中的access token解析会话并从Redis清除，实现当前设备登出 */
    @PostMapping("/logout")
    @Operation(summary = "用户登出", description = "用户登出，从当前 access token 解析 session 并清除")
    @ApiLog("用户登出")
    public Mono<Result<Void>> logout() {
        return Mono.deferContextual(ctx -> {
            String accessToken = UserContext.getToken(ctx);
            if (accessToken == null) {
                return Mono.error(new BusinessException(HttpCode.UNAUTHORIZED, Messages.GET_USER_TOKEN_ID));
            }
            return tokenService.removeSessionByAccessToken(accessToken).thenReturn(Result.<Void>success());
        });
    }

    /** 使用refresh token轮换生成新的access token与refresh token */
    @PostMapping("/token/refresh")
    @Operation(summary = "刷新 Token", description = "使用 refresh token 刷新 access token 和 refresh token，支持 token 轮换")
    @ApiLog(value = "刷新 Token", excludeFields = { "refreshToken" })
    public Mono<Result<TokenRefreshVO>> refreshToken(@Valid @RequestBody RefreshTokenDTO refreshTokenDTO) {
        return tokenService.refreshToken(refreshTokenDTO.getRefreshToken()).map(Result::success);
    }

    /**
     * 管理员手动下线用户
     */
    @PostMapping("/force-logout/{user_id}")
    @Operation(summary = "手动下线用户", description = "管理员操作：将指定用户的所有登录会话强制下线")
    @ApiErrorCode(code = "404", description = "用户不存在")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.USER, paramSource = ParamSource.PATH_SINGLE,
        paramName = "user_id")
    @ApiLog("手动下线用户")
    public Mono<Result<Void>> forceLogoutUser(@PathVariable("user_id") Long userId) {
        return userService.forceLogoutUser(userId)
            .flatMap(exists -> exists
                ? Mono.just(Result.<Void>success())
                : Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_USER)));
    }

    /** 清除当前用户除本次请求令牌外的所有其他设备会话并返回被踢出的设备信息 */
    @PostMapping("/kick-other-devices")
    @Operation(summary = "踢出其他设备", description = "清除当前用户除本次请求携带的 access token 之外的所有 session（保留当前设备）")
    @ApiLog("踢出其他设备")
    public Mono<Result<KickOtherDevicesVO>> kickOtherDevices() {
        return Mono.deferContextual(ctx -> {
            String token = UserContext.getToken(ctx);
            Long userId = UserContext.getUserId(ctx);

            if (token == null || userId == null) {
                return Mono.error(new BusinessException(HttpCode.UNAUTHORIZED, Messages.GET_USER_TOKEN_ID));
            }

            return userService.kickOtherDevices(userId, token).map(Result::success);
        });
    }

    /** 通过邮箱验证码校验身份后注册新用户并返回新用户ID */
    @PostMapping("/register")
    @Operation(summary = "用户注册", description = "注册新用户，需要提供邮箱验证码")
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.INSERT, description = "用户注册后同步图谱与数仓")
    @ApiLog(value = "用户注册", excludeFields = { "password", "verificationCode" })
    public Mono<Result<Long>> registerUser(@Valid @RequestBody UserRegisterDTO registerDto) {
        return userService.registerUser(registerDto).map(user -> Result.success(user.getId()));
    }

    /**
     * 向指定邮箱发送验证码
     */
    @PostMapping("/email/send")
    @Operation(summary = "发送邮箱验证码", description = "支持 register、login、reset 和 bind 用途")
    @ApiErrorCode(code = "422", description = "邮箱格式不正确")
    @ApiErrorCode(code = "400", description = "不支持的类型，请使用 register、login、reset 或 bind")
    @ApiErrorCode(code = "409", description = "邮箱已被注册")
    @ApiErrorCode(code = "404", description = "邮箱未注册")
    @ApiLog("发送邮箱验证码")
    public Mono<Result<Void>> sendVerificationCode(@RequestParam(required = false) String email,
        @RequestParam(required = false) String type,
        @RequestBody(required = false) EmailCodeSendDTO body) {
        String resolvedEmail = email;
        String resolvedType = type;
        if (body != null) {
            resolvedEmail = resolvedEmail == null || resolvedEmail.isBlank() ? body.getEmail() : resolvedEmail;
            resolvedType = resolvedType == null || resolvedType.isBlank() ? body.getType() : resolvedType;
        }
        resolvedType = resolvedType == null || resolvedType.isBlank() ? "register" : resolvedType;
        return userService.sendVerificationCode(resolvedEmail, resolvedType)
            .flatMap(outcome -> switch (outcome) {
                case SENT -> Mono.just(Result.<Void>success());
                case INVALID_EMAIL -> Mono
                    .error(new BusinessException(HttpCode.UNPROCESSABLE_ENTITY, Messages.EMAIL));
                case INVALID_TYPE -> Mono
                    .error(new BusinessException(HttpCode.BAD_REQUEST, Messages.VERIFY_CODE_UNSUPPORT));
                case EMAIL_EXISTS -> Mono.error(new BusinessException(HttpCode.CONFLICT, Messages.EMAIL_REGISTER));
                case EMAIL_NOT_FOUND -> Mono
                    .error(new BusinessException(HttpCode.NOT_FOUND, Messages.EMAIL_UNREGISTER));
            });
    }

    /** 通过邮箱与验证码登录，成功后返回JWT令牌并将会话写入Redis */
    @PostMapping("/email-login")
    @Operation(summary = "邮箱验证码登录", description = "通过邮箱和验证码进行登录，成功后返回JWT令牌，Token保存到Redis")
    @ApiLog(value = "邮箱验证码登录", excludeFields = { "verificationCode" })
    public Mono<Result<UserLoginVO>> emailLogin(@Valid @RequestBody EmailLoginDTO emailLoginDTO) {
        return userService.emailLogin(emailLoginDTO).map(Result::success);
    }

    /** 为当前登录用户绑定邮箱 */
    @PostMapping("/email/bind")
    @Operation(summary = "绑定邮箱", description = "使用 bind 用途的邮箱验证码绑定或更换当前用户的邮箱")
    @ApiErrorCode(code = "401", description = "未登录或验证码无效")
    @ApiErrorCode(code = "409", description = "邮箱已被其他用户绑定")
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.UPDATE, currentUserAsTarget = true,
        description = "绑定邮箱后同步用户资料")
    @ApiLog(value = "绑定邮箱", excludeFields = { "email", "verificationCode" })
    public Mono<Result<Void>> bindEmail(@Valid @RequestBody BindEmailDTO dto) {
        return Mono.deferContextual(ctx -> userService.bindEmail(UserContext.getUserId(ctx), dto.getEmail(),
            dto.getVerificationCode())).thenReturn(Result.<Void>success());
    }

    /** 用户通过邮箱验证码验证身份后重置密码，并使其其他设备会话失效 */
    @PostMapping("/email/reset-password")
    @Operation(summary = "通过邮箱验证码重置密码", description = "用户通过邮箱验证码验证身份后重置密码")
    @ApiLog(value = "重置密码", excludeFields = { "newPassword", "verificationCode" })
    public Mono<Result<Void>> resetPassword(@Valid @RequestBody ResetPasswordDTO resetPasswordDTO) {
        return Mono.deferContextual(ctx -> userService
            .resetPassword(resetPasswordDTO, UserContext.getUserId(ctx), UserContext.getToken(ctx))
            .thenReturn(Result.<Void>success()));
    }

    /**
     * 向指定手机号发送验证码
     */
    @PostMapping("/sms/send")
    @Operation(summary = "发送手机号验证码",
        description = "异步受理短信发送，支持 login、reset 和 bind 用途，其中 reset 要求手机号已绑定；受理成功不代表发送成功")
    @ApiErrorCode(code = "422", description = "手机号格式不正确")
    @ApiErrorCode(code = "400", description = "不支持的类型，请使用 login、reset 或 bind")
    @ApiErrorCode(code = "404", description = "手机号未绑定")
    @ApiLog(value = "发送手机号验证码", excludeFields = { "phone" })
    public Mono<Result<Void>> sendSmsVerificationCode(@Valid @RequestBody SmsCodeSendDTO smsCodeSendDTO) {
        return userService.sendSmsVerificationCode(smsCodeSendDTO.getPhone(), smsCodeSendDTO.getType())
            .flatMap(outcome -> switch (outcome) {
                case SENT -> Mono.just(Result.<Void>success());
                case INVALID_PHONE -> Mono
                    .error(new BusinessException(HttpCode.UNPROCESSABLE_ENTITY, Messages.PHONE));
                case INVALID_TYPE -> Mono
                    .error(new BusinessException(HttpCode.BAD_REQUEST, Messages.SMS_VERIFY_CODE_UNSUPPORT));
                case PHONE_NOT_FOUND -> Mono
                    .error(new BusinessException(HttpCode.NOT_FOUND, Messages.PHONE_UNREGISTER));
            });
    }

    /** 通过手机号与验证码登录，手机号未注册时自动创建账号后登录 */
    @PostMapping("/sms-login")
    @Operation(summary = "手机号验证码登录",
        description = "通过手机号和验证码登录，手机号未注册时自动创建账号，成功后返回JWT令牌，Token保存到Redis")
    @ApiLog(value = "手机号验证码登录", excludeFields = { "verificationCode", "phone" })
    public Mono<Result<UserLoginVO>> smsLogin(@Valid @RequestBody SmsLoginDTO smsLoginDTO) {
        return userService.smsLogin(smsLoginDTO).map(Result::success);
    }

    /** 为当前登录用户绑定手机号 */
    @PostMapping("/sms/bind")
    @Operation(summary = "绑定手机号", description = "使用 bind 用途的短信验证码绑定或更换当前用户的手机号")
    @ApiErrorCode(code = "401", description = "未登录或验证码无效")
    @ApiErrorCode(code = "409", description = "手机号已被其他用户绑定")
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.UPDATE, currentUserAsTarget = true,
        description = "绑定手机号后同步用户资料")
    @ApiLog(value = "绑定手机号", excludeFields = { "phone", "verificationCode" })
    public Mono<Result<Void>> bindPhone(@Valid @RequestBody BindPhoneDTO dto) {
        return Mono.deferContextual(ctx -> userService.bindPhone(UserContext.getUserId(ctx), dto.getPhone(),
            dto.getVerificationCode())).thenReturn(Result.<Void>success());
    }

    /** 通过已绑定的手机号与短信验证码重置密码 */
    @PostMapping("/sms/reset-password")
    @Operation(summary = "通过短信验证码重置密码",
        description = "使用已绑定的手机号和 reset 用途的短信验证码重置密码")
    @ApiErrorCode(code = "401", description = "短信验证码无效或已过期")
    @ApiErrorCode(code = "404", description = "手机号未绑定")
    @ApiLog(value = "手机号验证码重置密码", excludeFields = { "phone", "newPassword", "verificationCode" })
    public Mono<Result<Void>> resetPasswordBySms(@Valid @RequestBody SmsResetPasswordDTO dto) {
        return Mono.deferContextual(ctx -> userService
            .resetPasswordBySms(dto, UserContext.getUserId(ctx), UserContext.getToken(ctx))
            .thenReturn(Result.<Void>success()));
    }

    /** 管理员将所有用户密码批量重置为指定摘要或默认密码，并使全部旧会话失效 */
    @PostMapping("/admin/reset-all-passwords")
    @Operation(summary = "管理员重置所有用户密码",
        description = "管理员操作：将所有用户密码重置为请求体指定的SHA256摘要，不传则使用USER_DEFAULT_PASSWORD配置的默认密码")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.USER, paramSource = ParamSource.BODY,
        paramName = "id")
    @ApiLog(value = "重置所有用户密码", excludeFields = { "password" })
    public Mono<Result<Void>> resetAllPasswords(@RequestBody(required = false) @Valid AdminResetPasswordDTO dto) {
        String digest = dto == null ? null : dto.getPassword();
        return Mono.deferContextual(ctx -> userService
            .resetAllPasswords(UserContext.getUserId(ctx), UserContext.getToken(ctx), digest)
            .thenReturn(Result.<Void>success()));
    }

    /** 管理员将指定用户密码重置为指定摘要或默认密码，并使其旧会话失效 */
    @PostMapping("/admin/reset-password/{user_id}")
    @Operation(summary = "管理员重置指定用户密码",
        description = "管理员操作：将指定用户密码重置为请求体指定的SHA256摘要，不传则使用USER_DEFAULT_PASSWORD配置的默认密码")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.USER, paramSource = ParamSource.PATH_SINGLE,
        paramName = "user_id")
    @ApiLog(value = "重置指定用户密码", excludeFields = { "password" })
    public Mono<Result<Void>> resetUserPassword(@PathVariable("user_id") Long userId,
        @RequestBody(required = false) @Valid AdminResetPasswordDTO dto) {
        String digest = dto == null ? null : dto.getPassword();
        return Mono.deferContextual(ctx -> userService
            .resetUserPassword(userId, UserContext.getUserId(ctx), UserContext.getToken(ctx), digest)
            .thenReturn(Result.<Void>success()));
    }

    /** 内部接口，按ID列表批量返回用户信息 */
    @PostMapping("/internal/batch")
    @Operation(summary = "批量查询用户（内部）", description = "根据ID列表批量查询用户，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部批量查询用户", skipMq = true)
    public Mono<Result<List<UserVO>>> getUserByIds(@Valid @RequestBody BatchIdsDTO dto) {
        return userService.listByIds(dto.getIds())
            .collectList()
            .map(users -> users.stream()
                .map(user -> BeanUtil.copyProperties(user, UserVO.class))
                .collect(Collectors.toList()))
            .map(Result::success);
    }

    /** 内部接口，按用户名或GitHub登录名模糊搜索用户 */
    @GetMapping("/internal/by-name")
    @Operation(summary = "根据用户名模糊搜索用户（内部）", description = "根据用户名或GitHub登录名模糊搜索，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部搜索用户", skipMq = true)
    public Mono<Result<List<UserVO>>> getUsersByName(@RequestParam String name) {
        return userService.listAllUserByUsername(name)
            .collectList()
            .map(users -> users.stream()
                .map(user -> BeanUtil.copyProperties(user, UserVO.class))
                .collect(Collectors.toList()))
            .map(Result::success);
    }

    /** 内部接口，GitHub OAuth登录后创建或更新用户并返回用户信息 */
    @PostMapping("/internal/github-user")
    @Operation(summary = "创建或更新GitHub用户（内部）", description = "GitHub OAuth登录后创建或更新用户，供内部服务远程调用")
    @RequireInternalToken
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.INSERT, description = "创建或更新GitHub用户后同步图谱与数仓")
    @ApiLog(value = "内部创建或更新GitHub用户", skipMq = true)
    public Mono<Result<UserVO>> findOrCreateGithubUser(@Valid @RequestBody GithubUserInternalDTO dto) {
        return userService.findOrCreateGithubUser(dto)
            .map(user -> {
                UserVO vo = BeanUtil.copyProperties(user, UserVO.class);
                return Result.success(vo);
            });
    }

    /** 在已认证的 OAuth 回调后绑定 GitHub 账号 */
    @PostMapping("/internal/github/bind")
    @Operation(summary = "绑定 GitHub 账号（内部）")
    @RequireInternalToken
    @ApiLog(value = "绑定 GitHub 账号", skipMq = true)
    public Mono<Result<Void>> bindGithubAccount(@Valid @RequestBody OAuthBindDTO dto) {
        return userService.bindOAuthAccount(dto.userId(), "github", dto.identity()).thenReturn(Result.success());
    }

    /** 解绑当前用户的 GitHub 账号 */
    @PostMapping("/github/unbind")
    @Operation(summary = "解绑 GitHub 账号")
    @ApiLog("解绑 GitHub 账号")
    public Mono<Result<Void>> unbindGithubAccount() {
        return Mono.deferContextual(ctx -> userService.unbindOAuthAccount(UserContext.getUserId(ctx), "github"))
            .thenReturn(Result.success());
    }

    /** 在已认证的 OAuth 回调后绑定 Google 账号 */
    @PostMapping("/internal/google/bind")
    @Operation(summary = "绑定 Google 账号（内部）")
    @RequireInternalToken
    @ApiLog(value = "绑定 Google 账号", skipMq = true)
    public Mono<Result<Void>> bindGoogleAccount(@Valid @RequestBody OAuthBindDTO dto) {
        return userService.bindOAuthAccount(dto.userId(), "google", dto.identity()).thenReturn(Result.success());
    }

    /** 解绑当前用户的 Google 账号 */
    @PostMapping("/google/unbind")
    @Operation(summary = "解绑 Google 账号")
    @ApiLog("解绑 Google 账号")
    public Mono<Result<Void>> unbindGoogleAccount() {
        return Mono.deferContextual(ctx -> userService.unbindOAuthAccount(UserContext.getUserId(ctx), "google"))
            .thenReturn(Result.success());
    }

    /** 创建或更新 Google 登录对应的本站用户 */
    @PostMapping("/internal/google-user")
    @Operation(summary = "创建或更新 Google 用户（内部）")
    @RequireInternalToken
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.INSERT, description = "同步 Google 登录用户")
    @ApiLog(value = "内部创建或更新 Google 用户", skipMq = true)
    public Mono<Result<UserVO>> findOrCreateGoogleUser(@Valid @RequestBody OAuthIdentityDTO dto) {
        return userService.findOrCreateOAuthUser("google", dto)
            .map(user -> Result.success(BeanUtil.copyProperties(user, UserVO.class)));
    }

    /** 为 Google 登录签发短期票据 */
    @PostMapping("/internal/google/token-ticket")
    @Operation(summary = "生成 Google 登录票据（内部）")
    @RequireInternalToken
    @ApiLog(value = "生成 Google 登录票据", skipMq = true)
    public Mono<Result<GithubTokenTicketVO>> createGoogleTokenTicket(
        @Valid @RequestBody GithubTokenTicketCreateDTO dto) {
        return userService.createOAuthTokenTicket("google", dto).map(Result::success);
    }

    /** 兑换 Google 登录票据 */
    @PostMapping("/google/token")
    @Operation(summary = "获取 Google 登录 Token")
    @ApiLog(value = "获取 Google 登录 Token", excludeFields = { "ticket" })
    public Mono<Result<UserLoginVO>> exchangeGoogleToken(@Valid @RequestBody GithubTokenExchangeDTO dto) {
        return userService.exchangeOAuthTokenTicket("google", dto).map(Result::success);
    }

    /** 创建或更新 微信小程序 登录对应的本站用户 */
    @PostMapping("/internal/wechat-miniprogram-user")
    @Operation(summary = "创建或更新 微信小程序 用户（内部）")
    @RequireInternalToken
    @DataSync(resource = SyncResource.USER, changeType = SyncChangeType.INSERT, description = "同步 微信小程序 登录用户")
    @ApiLog(value = "内部创建或更新 微信小程序 用户", skipMq = true)
    public Mono<Result<UserVO>> findOrCreateWechatUser(@Valid @RequestBody OAuthIdentityDTO dto) {
        return userService.findOrCreateOAuthUser("wechat_miniprogram", dto)
            .map(user -> Result.success(BeanUtil.copyProperties(user, UserVO.class)));
    }

    /** 为 微信小程序 登录签发短期票据 */
    @PostMapping("/internal/wechat-miniprogram/token-ticket")
    @Operation(summary = "生成 微信小程序 登录票据（内部）")
    @RequireInternalToken
    @ApiLog(value = "生成 微信小程序 登录票据", skipMq = true)
    public Mono<Result<GithubTokenTicketVO>> createWechatTokenTicket(
        @Valid @RequestBody GithubTokenTicketCreateDTO dto) {
        return userService.createOAuthTokenTicket("wechat_miniprogram", dto).map(Result::success);
    }

    /** 兑换 微信小程序 登录票据 */
    @PostMapping("/wechat-miniprogram/token")
    @Operation(summary = "获取 微信小程序 登录 Token")
    @ApiLog(value = "获取 微信小程序 登录 Token", excludeFields = { "ticket" })
    public Mono<Result<UserLoginVO>> exchangeWechatToken(@Valid @RequestBody GithubTokenExchangeDTO dto) {
        return userService.exchangeOAuthTokenTicket("wechat_miniprogram", dto).map(Result::success);
    }

    /** 供内部服务兑换微信小程序登录票据 */
    @PostMapping("/internal/wechat-miniprogram/token")
    @Operation(summary = "获取微信小程序登录 Token（内部）")
    @RequireInternalToken
    @ApiLog(value = "内部获取微信小程序登录 Token", skipMq = true, excludeFields = { "ticket" })
    public Mono<Result<UserLoginVO>> exchangeInternalWechatToken(@Valid @RequestBody GithubTokenExchangeDTO dto) {
        return userService.exchangeOAuthTokenTicket("wechat_miniprogram", dto).map(Result::success);
    }

    /** 把已认证的微信小程序身份绑定到指定账号 */
    @PostMapping("/internal/wechat-miniprogram/bind")
    @Operation(summary = "绑定微信小程序账号（内部）")
    @ApiErrorCode(code = "409", description = "该微信已绑定其他账号")
    @RequireInternalToken
    @ApiLog(value = "绑定微信小程序账号", skipMq = true, excludeFields = { "identity" })
    public Mono<Result<Void>> bindWechatAccount(@Valid @RequestBody OAuthBindDTO dto) {
        return userService.bindOAuthAccount(dto.userId(), "wechat_miniprogram", dto.identity())
            .thenReturn(Result.success());
    }

    /** 解绑当前用户的微信小程序账号 */
    @PostMapping("/wechat-miniprogram/unbind")
    @Operation(summary = "解绑微信小程序账号", description = "账号需保留至少一种可用登录方式")
    @ApiErrorCode(code = "409", description = "微信是当前账号唯一的登录凭证")
    @ApiLog("解绑微信小程序账号")
    public Mono<Result<Void>> unbindWechatAccount() {
        return Mono
            .deferContextual(ctx -> userService.unbindOAuthAccount(UserContext.getUserId(ctx), "wechat_miniprogram"))
            .thenReturn(Result.success());
    }

    /** 查询当前账号的第三方绑定 */
    @GetMapping("/me/authorizations")
    @Operation(summary = "查询当前账号的第三方绑定")
    @ApiLog("查询当前账号的第三方绑定")
    public Mono<Result<AuthorizationListVO>> listAuthorizations() {
        return Mono.deferContextual(ctx -> userService.listAuthorizations(UserContext.getUserId(ctx)))
            .map(Result::success);
    }

    /** 内部接口，判断指定用户是否为管理员并返回布尔结果 */
    @GetMapping("/internal/is-admin/{id}")
    @Operation(summary = "判断用户是否为管理员（内部）", description = "根据用户ID判断是否为管理员，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部判断管理员", skipMq = true)
    public Mono<Result<Boolean>> isAdminUser(@PathVariable Long id) {
        return userService.isAdminUser(id)
            .map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回用户表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/neo4j-sync")
    @Operation(summary = "获取用户表数据用于Neo4j同步（内部）", description = "获取用户表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步用户数据", skipMq = true)
    public Mono<Result<List<UserSyncVO>>> getNeo4jSyncUsers(
        @RequestParam(required = false) String updatedAfter) {
        return userService.getNeo4jSyncUsers(updatedAfter).map(Result::success);
    }

    /** 按 ID 查询用户详情 */
    private Mono<Result<UserVO>> findUserDetail(Long id) {
        return userService.getUserDetail(id)
            .map(Result::success)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_USER)));
    }

}
