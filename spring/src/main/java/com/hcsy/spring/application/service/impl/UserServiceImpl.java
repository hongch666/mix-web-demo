package com.hcsy.spring.application.service.impl;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.UUID;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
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
import com.hcsy.spring.entity.vo.GithubTokenTicketVO;
import com.hcsy.spring.entity.vo.KickOtherDevicesVO;
import com.hcsy.spring.entity.vo.UserListVO;
import com.hcsy.spring.entity.vo.UserLoginVO;
import com.hcsy.spring.entity.vo.UserSyncVO;
import com.hcsy.spring.entity.vo.UserVO;
import com.hcsy.spring.infra.repository.AuthorizationRepository;
import com.hcsy.spring.infra.repository.UserRepository;
import com.hcsy.spring.observability.MetricsRecorder;

import cn.hutool.core.bean.BeanUtil;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;

/**
 * UserService 的实现，聚合密码加密、验证码校验、令牌会话与多级缓存，实现用户注册登录、资料维护、多设备踢出与用户统计等能力
 */
@Service
@RequiredArgsConstructor
public class UserServiceImpl implements UserService {
    private static final CacheUtil.CacheOptions<UserListVO> ALL_USERS_CACHE = CacheUtil.CacheOptions.fixed(
        RedisKeys.allUsersCacheName(), RedisKeys.userCacheInvalidationChannel(), 1);
    private static final CacheUtil.CacheOptions<Map<Long, String>> USER_NAMES_CACHE = CacheUtil.CacheOptions.fixed(
        RedisKeys.userNamesCacheName(), RedisKeys.userCacheInvalidationChannel(), 1);

    private final UserRepository userRepository;
    private final RedisUtil redisUtil;
    private final TokenService tokenService;
    private final PasswordEncryptor passwordEncryptor;
    private final UserPasswordProperties userPasswordProperties;
    private final EmailVerificationService emailVerificationService;
    private final SmsVerificationService smsVerificationService;
    private final ImageCaptchaService imageCaptchaService;
    private final ObjectMapper objectMapper;
    private final TransactionalOperator transactionalOperator;
    private final CacheUtil cacheUtil;
    private final MetricsRecorder metricsRecorder;
    private final AuthorizationRepository authorizationRepository;

    /**
     * 根据ID查询用户并组装登录状态与在线设备数返回用户详情
     */
    @Override
    public Mono<UserVO> getUserDetail(Long id) {
        return Mono.deferContextual(ctx -> getById(id).flatMap(user -> {
            Mono<List<AuthorizationVO>> bindings = id.equals(UserContext.getUserId(ctx))
                ? authorizationRepository.findByUserIdOrderByProvider(id).map(this::toAuthorizationVO).collectList()
                : Mono.just(List.of());
            return Mono.zip(getUserLoginStatus(id), tokenService.getUserOnlineDeviceCount(id), bindings)
                .map(status -> {
                    UserVO vo = BeanUtil.copyProperties(user, UserVO.class);
                    vo.setLoginStatus(status.getT1());
                    vo.setOnlineDeviceCount(status.getT2());
                    vo.setAuthorizations(status.getT3());
                    return vo;
                });
        }));
    }

    /**
     * 调用令牌服务移除当前会话外的其他设备会话，返回移除数与剩余在线设备数
     */
    @Override
    public Mono<KickOtherDevicesVO> kickOtherDevices(Long userId, String accessToken) {
        return tokenService.removeOtherSessions(userId, accessToken)
            .flatMap(removed -> tokenService.getUserOnlineDeviceCount(userId)
                .map(remaining -> KickOtherDevicesVO.builder()
                    .userId(userId)
                    .removedSessionCount(removed)
                    .onlineDeviceCount(remaining)
                    .build()));
    }

    /**
     * 用户存在时强制其下线并返回true，用户不存在时返回false
     */
    @Override
    public Mono<Boolean> forceLogoutUser(Long userId) {
        return getById(userId)
            .flatMap(user -> tokenService.forceLogoutUser(userId).thenReturn(true))
            .defaultIfEmpty(false);
    }

    /**
     * 校验邮箱格式与用途类型，并按注册登录重置场景检查邮箱存在性后发送验证码，返回发送结果
     */
    @Override
    public Mono<EmailCodeSendOutcome> sendVerificationCode(String email, String type) {
        if (email == null || !email.matches("^[A-Za-z0-9+_.-]+@(.+)$")) {
            return Mono.just(EmailCodeSendOutcome.INVALID_EMAIL);
        }
        if ("bind".equals(type)) {
            return emailVerificationService.sendVerificationCode(email, type).thenReturn(EmailCodeSendOutcome.SENT);
        }
        if (!"register".equals(type) && !"login".equals(type) && !"reset".equals(type)) {
            return Mono.just(EmailCodeSendOutcome.INVALID_TYPE);
        }
        return findByEmail(email).hasElement().flatMap(exists -> {
            if ("register".equals(type) && exists) {
                return Mono.just(EmailCodeSendOutcome.EMAIL_EXISTS);
            }
            if (!"register".equals(type) && !exists) {
                return Mono.just(EmailCodeSendOutcome.EMAIL_NOT_FOUND);
            }
            return emailVerificationService.sendVerificationCode(email, type)
                .thenReturn(EmailCodeSendOutcome.SENT);
        });
    }

    /**
     * 校验手机号格式与用途类型后发送验证码，login场景不校验手机号是否存在以支持登录即注册
     */
    @Override
    public Mono<SmsCodeSendOutcome> sendSmsVerificationCode(String phone, String type) {
        if (phone == null || !phone.matches(Defaults.PHONE_PATTERN)) {
            return Mono.just(SmsCodeSendOutcome.INVALID_PHONE);
        }
        if (!"login".equals(type) && !"reset".equals(type) && !"bind".equals(type)) {
            return Mono.just(SmsCodeSendOutcome.INVALID_TYPE);
        }
        if ("login".equals(type) || "bind".equals(type)) {
            return smsVerificationService.sendVerificationCode(phone, type)
                .thenReturn(SmsCodeSendOutcome.SENT);
        }
        return findByPhone(phone).hasElement().flatMap(exists -> exists
            ? smsVerificationService.sendVerificationCode(phone, type)
                .thenReturn(SmsCodeSendOutcome.SENT)
            : Mono.just(SmsCodeSendOutcome.PHONE_NOT_FOUND));
    }

    /**
     * 查询非AI用户并批量读取登录状态，按在线优先与ID排序后内存分页组装用户列表
     */
    @Override
    public Mono<UserListVO> listUsersWithFilter(long page, long size, String username) {
        Flux<User> query = hasText(username)
            ? userRepository.findByRoleNotAndNameContainingOrderByIdAsc(Defaults.AI_ROLE, username)
            : userRepository.findByRoleNotOrderByIdAsc(Defaults.AI_ROLE);

        return query.collectList().flatMap(users -> {
            if (users.isEmpty()) {
                return Mono.just(userList(List.of(), 0));
            }
            List<String> statusKeys = users.stream().map(user -> RedisKeys.userStatus(user.getId())).toList();
            return redisUtil.batchGet(statusKeys)
                .onErrorReturn(List.of())
                .flatMap(statuses -> toPagedUserList(users, statuses, page, size));
        });
    }

    /**
     * 事务删除指定用户后清理其登录状态、角色缓存与全量用户缓存
     */
    @Override
    public Mono<Void> deleteUserAndStatusById(Long id) {
        Mono<Void> databaseOperation = userRepository.findByIdForUpdate(id)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)))
            .flatMap(user -> authorizationRepository.markDeletedByUserIds(List.of(id))
                .then(userRepository.delete(user)));
        return transactionalOperator.transactional(databaseOperation)
            .then(Mono.when(evictAllUsersCache(), evictUserNamesCache(),
                redisUtil.delete(RedisKeys.userStatus(id)), evictUserRoleCache(id)));
    }

    /**
     * 校验全部用户存在后事务批量删除，并并发清理各用户的登录状态与角色缓存
     */
    @Override
    public Mono<Void> deleteUsersAndStatusByIds(List<Long> ids) {
        List<Long> distinctIds = normalizeIds(ids);
        if (distinctIds.isEmpty()) {
            return Mono.empty();
        }
        Mono<Void> databaseOperation = userRepository.findAllById(distinctIds)
            .count()
            .filter(count -> count == distinctIds.size())
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USERS)))
            .thenMany(Flux.fromIterable(distinctIds.stream().sorted().toList())
                .concatMap(userRepository::findByIdForUpdate))
            .then(Mono.defer(() -> authorizationRepository.markDeletedByUserIds(distinctIds)))
            .then(userRepository.deleteAllById(distinctIds));
        Mono<Void> clearStatuses = Flux.fromIterable(distinctIds)
            .flatMap(id -> redisUtil.delete(RedisKeys.userStatus(id)), 8)
            .then();
        Mono<Void> clearRoles = Flux.fromIterable(distinctIds)
            .flatMap(this::evictUserRoleCache, 8)
            .then();
        return transactionalOperator.transactional(databaseOperation)
            .then(Mono.when(evictAllUsersCache(), evictUserNamesCache(), clearStatuses, clearRoles));
    }

    /**
     * 用户名非空时按名称精确查询用户，否则返回空的Mono
     */
    @Override
    public Mono<User> findByUsername(String username) {
        return hasText(username) ? userRepository.findByName(username) : Mono.empty();
    }

    /**
     * 邮箱非空时按邮箱精确查询用户，否则返回空的Mono
     */
    @Override
    public Mono<User> findByEmail(String email) {
        return hasText(email) ? userRepository.findByEmail(email) : Mono.empty();
    }

    /**
     * 手机号非空时按手机号精确查询用户，否则返回空的Mono
     */
    @Override
    public Mono<User> findByPhone(String phone) {
        return hasText(phone) ? userRepository.findByPhone(phone) : Mono.empty();
    }

    /**
     * 用户名非空时模糊匹配查询用户，否则返回全部用户的Flux流
     */
    @Override
    public Flux<User> listAllUserByUsername(String username) {
        return hasText(username) ? userRepository.findByNameContaining(username) : userRepository.findAll();
    }

    /**
     * 校验图形验证码、用户存在性与密码匹配后创建登录会话并清除验证码，记录登录成败指标
     */
    @Override
    public Mono<UserLoginVO> login(LoginDTO loginDTO) {
        return validateLoginCaptcha(loginDTO.getCaptchaId(), loginDTO.getCaptchaText())
            .then(findByUsername(loginDTO.getName())
                .switchIfEmpty(Mono.error(unauthorized(Messages.LOGIN))))
            .flatMap(user -> validatePassword(loginDTO.getPassword(), user).then(loginUser(user)))
            .flatMap(login -> imageCaptchaService.deleteCaptcha(loginDTO.getCaptchaId()).thenReturn(login))
            .doOnSuccess(ignored -> metricsRecorder.increment(
                MetricNames.USER_LOGIN, "result", Defaults.METRIC_STATUS_SUCCESS))
            .doOnError(ignored -> metricsRecorder.increment(
                MetricNames.USER_LOGIN, "result", Defaults.METRIC_STATUS_FAILURE));
    }

    /**
     * 同时校验图形验证码与邮箱验证码后按邮箱查找用户并创建登录会话
     */
    @Override
    public Mono<UserLoginVO> emailLogin(EmailLoginDTO dto) {
        Mono<Boolean> captchaValid = imageCaptchaService.verifyCaptcha(dto.getCaptchaId(), dto.getCaptchaText());
        Mono<Boolean> emailCodeValid = emailVerificationService.verifyCode(dto.getEmail(), dto.getVerificationCode(),
            "login");
        return Mono.zip(captchaValid, emailCodeValid)
            .flatMap(valid -> {
                if (!valid.getT1()) {
                    return Mono.error(unauthorized(Messages.IMAGE_CAPTCHA_INVALID));
                }
                if (!valid.getT2()) {
                    return Mono.error(unauthorized(Messages.VERIFY_CODE));
                }
                return findByEmail(dto.getEmail())
                    .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER_REGISTER)));
            })
            .flatMap(this::loginUser)
            .flatMap(login -> imageCaptchaService.deleteCaptcha(dto.getCaptchaId()).thenReturn(login));
    }

    /**
     * 并行校验图形验证码与短信验证码后按手机号查找或创建用户并创建登录会话
     */
    @Override
    public Mono<UserLoginVO> smsLogin(SmsLoginDTO dto) {
        Mono<Boolean> captchaValid = imageCaptchaService.verifyCaptcha(dto.getCaptchaId(), dto.getCaptchaText());
        Mono<Boolean> smsCodeValid = smsVerificationService.verifyCode(dto.getPhone(), dto.getVerificationCode(),
            "login");
        return Mono.zip(captchaValid, smsCodeValid)
            .flatMap(valid -> {
                if (!valid.getT1()) {
                    return Mono.error(unauthorized(Messages.IMAGE_CAPTCHA_INVALID));
                }
                if (!valid.getT2()) {
                    return Mono.error(unauthorized(Messages.SMS_VERIFY_CODE));
                }
                return findOrCreatePhoneUser(dto.getPhone());
            })
            .flatMap(this::loginUser)
            .flatMap(login -> imageCaptchaService.deleteCaptcha(dto.getCaptchaId()).thenReturn(login));
    }

    /**
     * 校验用户存在后创建登录会话，将登录凭证JSON以随机票据键缓存进Redis，缓存失败时回收会话并报错
     */
    @Override
    public Mono<GithubTokenTicketVO> createGithubTokenTicket(GithubTokenTicketCreateDTO dto) {
        return createOAuthTokenTicket("github", dto);
    }

    /** 为已完成 OAuth 回调的用户签发当前平台的票据 */
    @Override
    public Mono<GithubTokenTicketVO> createOAuthTokenTicket(String provider, GithubTokenTicketCreateDTO dto) {
        return userRepository.findById(dto.getUserId().longValue())
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)))
            .flatMap(user -> tokenService.createLoginSession(user.getId(), user.getName()))
            .flatMap(login -> {
                String ticket = UUID.randomUUID().toString().replace("-", "");
                return Mono.fromCallable(() -> objectMapper.writeValueAsString(login))
                    .subscribeOn(Schedulers.boundedElastic())
                    .flatMap(json -> redisUtil.set(RedisKeys.oauthTokenTicket(provider, ticket), json,
                        Defaults.GITHUB_TOKEN_TICKET_TTL_SECONDS))
                    .onErrorResume(error -> tokenService.removeSessionByAccessToken(login.getAccessToken())
                        .then(Mono.error(BusinessException.builder()
                            .httpStatus(HttpCode.INTERNAL_SERVER_ERROR)
                            .errorMessage(Messages.GITHUB_LOGIN_TICKET_CACHE_FAILED)
                            .cause(error).build())))
                    .then(evictAllUsersCache())
                    .thenReturn(GithubTokenTicketVO.builder()
                        .ticket(ticket)
                        .expiresIn(Defaults.GITHUB_TOKEN_TICKET_TTL_SECONDS)
                        .build());
            });
    }

    /**
     * 一次性兑换GitHub登录票据，读取并删除Redis中的凭证JSON后反序列化返回，票据过期或解析失败转为业务异常
     */
    @Override
    public Mono<UserLoginVO> exchangeGithubTokenTicket(GithubTokenExchangeDTO dto) {
        return exchangeOAuthTokenTicket("github", dto);
    }

    /** 兑换指定平台的短期票据 */
    @Override
    public Mono<UserLoginVO> exchangeOAuthTokenTicket(String provider, GithubTokenExchangeDTO dto) {
        String ticket = dto.getTicket() == null ? "" : dto.getTicket().trim();
        if (ticket.isEmpty()) {
            return Mono.error(BusinessException.builder().httpStatus(HttpCode.BAD_REQUEST)
                .errorMessage(Messages.GITHUB_TOKEN_TICKET_EMPTY).build());
        }
        String key = RedisKeys.oauthTokenTicket(provider, ticket);
        Mono<UserLoginVO> exchange = redisUtil.getAndDelete(key)
            .switchIfEmpty(Mono.error(unauthorized(Messages.GITHUB_TOKEN_TICKET_EXPIRED)))
            .flatMap(json -> Mono.fromCallable(() -> objectMapper.readValue(json, UserLoginVO.class))
                .subscribeOn(Schedulers.boundedElastic()))
            .onErrorMap(error -> error instanceof BusinessException
                ? error
                : BusinessException.builder()
                    .httpStatus(HttpCode.INTERNAL_SERVER_ERROR)
                    .errorMessage(Messages.GITHUB_TOKEN_TICKET_PARSE_FAILED)
                    .cause(error).build());
        if ("wechat_miniprogram".equals(provider)) {
            return exchange
                .doOnNext(ignored -> metricsRecorder.increment(MetricNames.WECHAT_EVENTS, "stage", "exchange",
                    "result", "success"))
                .doOnError(ignored -> metricsRecorder.increment(MetricNames.WECHAT_EVENTS, "stage", "exchange",
                    "result", "failure"));
        }
        return exchange;
    }

    /**
     * 有邮箱时校验未注册与验证码，密码缺省时使用默认密码创建本地用户并记录注册指标
     */
    @Override
    public Mono<User> registerUser(UserRegisterDTO dto) {
        boolean hasEmail = hasText(dto.getEmail());
        Mono<Boolean> emailValid = hasEmail
            ? Mono.zip(findByEmail(dto.getEmail()).hasElement().map(exists -> !exists),
                emailVerificationService.verifyCode(dto.getEmail(), dto.getVerificationCode(), "register"))
                .flatMap(valid -> {
                    if (!valid.getT1()) {
                        return Mono.error(conflict(Messages.EMAIL_REGISTER));
                    }
                    if (!valid.getT2()) {
                        return Mono.error(unauthorized(Messages.VERIFY_CODE));
                    }
                    return Mono.just(true);
                })
            : Mono.just(true);
        return emailValid
            .flatMap(ignored -> {
                User user = BeanUtil.copyProperties(dto, User.class);
                user.setRole("user");
                user.setAuthProvider("local");
                Mono<String> password = hasText(user.getPassword())
                    ? encryptRequestPassword(user.getPassword())
                    : encryptServerPassword(userPasswordProperties.defaultPassword());
                return password.flatMap(encoded -> {
                    user.setPassword(encoded);
                    return saveUserAndStatus(user);
                });
            })
            // 返回注册用户，便于上层把新增主键用于精确同步
            .flatMap(user -> hasEmail
                ? emailVerificationService.markEmailAsVerified(dto.getEmail()).thenReturn(user)
                : Mono.just(user))
            .doOnSuccess(ignored -> metricsRecorder.increment(
                MetricNames.USER_REGISTER, "result", Defaults.METRIC_STATUS_SUCCESS))
            .doOnError(ignored -> metricsRecorder.increment(
                MetricNames.USER_REGISTER, "result", Defaults.METRIC_STATUS_FAILURE));
    }

    /**
     * 无用户名过滤时从多级缓存读取全量非AI用户列表，否则按名称过滤查询
     */
    @Override
    public Mono<UserListVO> getAllUsers(String username) {
        if (!hasText(username)) {
            return getAllUsersFromCache();
        }
        return loadUsersByUsername(username);
    }

    /**
     * 按ID集合读取用户名称映射，走本地与Redis两级缓存，未命中时加载全量ID与名称快照
     */
    @Override
    public Mono<Map<Long, String>> getUserNamesByIds(Collection<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            return Mono.just(Map.of());
        }
        return cacheUtil.get(USER_NAMES_CACHE, RedisKeys.userNames(), RedisKeys.userNames(),
            new TypeReference<Map<Long, String>>() {
            }, this::loadUserNames);
    }

    /**
     * 查询全部AI角色用户并转换为VO组装为列表结果
     */
    @Override
    public Mono<UserListVO> getAllAiUsers() {
        return userRepository.findByRoleOrderByIdAsc(Defaults.AI_ROLE)
            .map(user -> BeanUtil.copyProperties(user, UserVO.class))
            .collectList()
            .map(records -> userList(records, records.size()));
    }

    /**
     * 事务保存用户，未加密的密码先加密，随后初始化登录状态并失效全量用户缓存
     */
    @Override
    public Mono<User> saveUserAndStatus(User user) {
        if (!hasText(user.getAuthProvider())) {
            user.setAuthProvider("local");
        }
        Mono<String> password = isEncoded(user.getPassword())
            ? Mono.justOrEmpty(user.getPassword())
            : encryptServerPassword(user.getPassword());
        return password.defaultIfEmpty("")
            .flatMap(encoded -> {
                if (!encoded.isEmpty()) {
                    user.setPassword(encoded);
                }
                return transactionalOperator.transactional(userRepository.save(user));
            })
            .flatMap(saved -> Mono.when(
                redisUtil.set(RedisKeys.userStatus(saved.getId()), "0"),
                evictAllUsersCache(), evictUserNamesCache()).thenReturn(saved));
    }

    /**
     * 从Redis读取用户状态键并转换为1在线0离线的登录状态
     */
    @Override
    public Mono<Integer> getUserLoginStatus(Long userId) {
        return redisUtil.get(RedisKeys.userStatus(userId)).map(status -> "1".equals(status) ? 1 : 0).defaultIfEmpty(0);
    }

    /**
     * 写入用户登录状态并失效全量用户列表缓存
     */
    @Override
    public Mono<Void> updateUserStatus(Long userId, String status) {
        return redisUtil.set(RedisKeys.userStatus(userId), status).then(evictAllUsersCache());
    }

    /**
     * 管理端创建本地用户，密码缺省时使用配置的默认密码并加密保存
     */
    @Override
    public Mono<User> createUser(UserCreateDTO dto) {
        User user = BeanUtil.copyProperties(dto, User.class);
        user.setRole("user");
        user.setAuthProvider("local");
        Mono<String> encoded = hasText(user.getPassword())
            ? encryptRequestPassword(user.getPassword())
            : encryptServerPassword(userPasswordProperties.defaultPassword());
        // 返回保存后的用户，便于上层把新增主键用于精确同步
        return encoded
            .flatMap(password -> {
                user.setPassword(password);
                return saveUserAndStatus(user);
            })
            .onErrorMap(DuplicateKeyException.class, error -> conflict(Messages.USER_PROFILE_CONFLICT));
    }

    /**
     * 更新用户资料并保留GitHub信息与注册时间等受保护字段，填写新密码时重新加密，成功后失效相关缓存
     */
    @Override
    public Mono<Void> updateUserInfo(UserUpdateDTO dto, Long currentUserId) {
        Long id = dto.getId().longValue();
        return userRepository.findById(id)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)))
            .flatMap(user -> authorizeProfileUpdate(dto, user, currentUserId))
            .flatMap(admin -> {
                Mono<String> password = hasText(dto.getPassword())
                    ? encryptRequestPassword(dto.getPassword())
                    : Mono.just("");
                boolean emailProvided = dto.getEmail() != null && dto.getEmail().isPresent();
                boolean phoneProvided = dto.getPhone() != null && dto.getPhone().isPresent();
                return password.flatMap(encoded -> userRepository.updateProfile(id, dto.getName(),
                    dto.getAge(), admin ? dto.getRole() : null, dto.getImg(), dto.getSignature(), encoded,
                    emailProvided ? dto.getEmail().get() : null, phoneProvided ? dto.getPhone().get() : null,
                    emailProvided, phoneProvided));
            })
            .onErrorMap(DuplicateKeyException.class, error -> conflict(Messages.USER_PROFILE_CONFLICT))
            .then(Mono.when(evictAllUsersCache(), evictUserNamesCache(),
                evictUserRoleCache(id)));
    }

    /** 校验验证码并为用户绑定邮箱 */
    @Override
    public Mono<Void> bindEmail(Long userId, String email, String code) {
        return requireBindingUser(userId)
            .then(Mono.defer(() -> ensureContactAvailable(findByEmail(email), userId, Messages.EMAIL_REGISTER)))
            .then(Mono.defer(() -> emailVerificationService.verifyCode(email, code, "bind")))
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(unauthorized(Messages.VERIFY_CODE)))
            .flatMap(valid -> saveBoundContact(userRepository.updateEmail(userId, email), Messages.EMAIL_REGISTER));
    }

    /** 校验验证码并为用户绑定手机号 */
    @Override
    public Mono<Void> bindPhone(Long userId, String phone, String code) {
        return requireBindingUser(userId)
            .then(Mono.defer(() -> ensureContactAvailable(findByPhone(phone), userId, Messages.PHONE_ALREADY_BOUND)))
            .then(Mono.defer(() -> smsVerificationService.verifyCode(phone, code, "bind")))
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(unauthorized(Messages.SMS_VERIFY_CODE)))
            .flatMap(
                valid -> saveBoundContact(userRepository.updatePhone(userId, phone), Messages.PHONE_ALREADY_BOUND));
    }

    /**
     * 校验邮箱验证码后按邮箱定位用户并加密保存新密码，成功后使该用户旧会话失效
     */
    @Override
    public Mono<Void> resetPassword(ResetPasswordDTO dto, Long currentUserId, String currentToken) {
        return emailVerificationService.verifyCode(dto.getEmail(), dto.getVerificationCode(), "reset")
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(unauthorized(Messages.VERIFY_CODE)))
            .then(findByEmail(dto.getEmail()).switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER))))
            .flatMap(user -> saveResetPassword(user, dto.getNewPassword(), currentUserId, currentToken));
    }

    /** 确认手机号已绑定后消费重置用途的验证码，再更新密码和会话 */
    @Override
    public Mono<Void> resetPasswordBySms(SmsResetPasswordDTO dto, Long currentUserId, String currentToken) {
        return findByPhone(dto.getPhone())
            .switchIfEmpty(Mono.error(notFound(Messages.PHONE_UNREGISTER)))
            .flatMap(user -> smsVerificationService.verifyCode(dto.getPhone(), dto.getVerificationCode(), "reset")
                .filter(Boolean.TRUE::equals)
                .switchIfEmpty(Mono.error(unauthorized(Messages.SMS_VERIFY_CODE)))
                .flatMap(valid -> saveResetPassword(user, dto.getNewPassword(), currentUserId, currentToken)));
    }

    /**
     * 存在用户时将全部用户密码批量更新为指定摘要或配置的默认密码，并使全部用户的旧会话失效
     */
    @Override
    public Mono<Void> resetAllPasswords(Long currentUserId, String currentToken, String passwordDigest) {
        return userRepository.count()
            .filter(count -> count > 0)
            .switchIfEmpty(Mono.error(BusinessException.builder().httpStatus(HttpCode.UNPROCESSABLE_ENTITY)
                .errorMessage(Messages.PASSWORD_NO_USER).build()))
            .then(resolveResetPassword(passwordDigest))
            .flatMap(userRepository::updateAllPasswords)
            .then(userRepository.findAllIdAndName()
                .map(User::getId)
                .collectList()
                .flatMapMany(Flux::fromIterable)
                .flatMap(userId -> invalidateSessionsAfterPasswordReset(userId, currentUserId, currentToken), 8)
                .then());
    }

    /**
     * 定位指定用户后将密码重置为指定摘要或配置的默认密码并事务保存，成功后使该用户旧会话失效
     */
    @Override
    public Mono<Void> resetUserPassword(Long userId, Long currentUserId, String currentToken, String passwordDigest) {
        return userRepository.findById(userId)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)))
            .flatMap(user -> resolveResetPassword(passwordDigest).flatMap(password -> {
                user.setPassword(password);
                return transactionalOperator.transactional(userRepository.save(user));
            }))
            .flatMap(user -> invalidateSessionsAfterPasswordReset(user.getId(), currentUserId, currentToken))
            .then();
    }

    /** 将既有 GitHub 内部请求转换为通用身份资料 */
    @Override
    public Mono<User> findOrCreateGithubUser(GithubUserInternalDTO dto) {
        return findOrCreateOAuthUser("github", new OAuthIdentityDTO(
            dto.getGithubId(), dto.getGithubLogin(), dto.getGithubName(), dto.getGithubUrl(),
            dto.getAvatarUrl(), dto.getEmail(), null));
    }

    /** 优先登录已绑定的用户，首次登录时事务内创建用户及绑定 */
    @Override
    public Mono<User> findOrCreateOAuthUser(String provider, OAuthIdentityDTO identity) {
        return committedOAuthUser(findOAuthUser(provider, identity))
            .switchIfEmpty(Mono.defer(() -> createOAuthUser(provider, identity, 0)));
    }

    /** 绑定指定第三方账号，同一用户的绑定与解绑使用相同的行锁 */
    @Override
    public Mono<Void> bindOAuthAccount(Long userId, String provider, OAuthIdentityDTO identity) {
        Mono<Authorization> binding = lockOAuthUser(userId)
            .flatMap(
                user -> authorizationRepository.findByProviderAndProviderUserId(provider, identity.providerUserId())
                    .flatMap(existing -> existing.getUserId().equals(userId)
                        ? saveAuthorization(existing, identity)
                        : Mono.error(oauthConflict(Messages.OAUTH_BIND_CONFLICT)))
                    .switchIfEmpty(Mono.defer(() -> authorizationRepository.findByUserIdOrderByProvider(userId)
                        .filter(item -> provider.equals(item.getProvider())).next()
                        .defaultIfEmpty(newAuthorization(userId, provider))
                        .flatMap(previous -> saveAuthorization(previous, identity)))));
        return transactionalOperator.transactional(binding)
            .onErrorResume(DuplicateKeyException.class,
                error -> authorizationRepository.findByProviderAndProviderUserId(provider, identity.providerUserId())
                    .filter(existing -> existing.getUserId().equals(userId))
                    .switchIfEmpty(Mono.error(oauthConflict(Messages.OAUTH_BIND_CONFLICT))))
            .then();
    }

    /** 删除绑定前在同一事务内重新核对账号剩余登录方式 */
    @Override
    public Mono<Void> unbindOAuthAccount(Long userId, String provider) {
        return transactionalOperator.transactional(lockOAuthUser(userId)
            .flatMap(user -> authorizationRepository.findByUserIdOrderByProvider(userId).collectList()
                .flatMap(bindings -> {
                    Authorization target = bindings.stream().filter(item -> provider.equals(item.getProvider()))
                        .findFirst().orElse(null);
                    if (target == null) {
                        return Mono.empty();
                    }
                    if (!canUnbind(user, bindings, provider)) {
                        return Mono.error(oauthConflict(Messages.OAUTH_UNBIND_LAST_CREDENTIAL));
                    }
                    target.setDeleted(true);
                    target.setUpdateAt(LocalDateTime.now());
                    return authorizationRepository.save(target).then();
                })));
    }

    /** 返回当前用户的绑定及按相同业务规则计算的解绑权限 */
    @Override
    public Mono<AuthorizationListVO> listAuthorizations(Long userId) {
        if (userId == null || userId <= 0) {
            return Mono.error(unauthorized(Messages.GET_USER_TOKEN_ID));
        }
        return userRepository.findById(userId)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)))
            .flatMap(user -> authorizationRepository.findByUserIdOrderByProvider(userId).collectList()
                .map(bindings -> new AuthorizationListVO(bindings.stream().map(this::toAuthorizationVO).toList(),
                    new AuthorizationListVO.CanUnbind(
                        canUnbind(user, bindings, "github"), canUnbind(user, bindings, "google"),
                        canUnbind(user, bindings, "wechat_miniprogram")))));
    }

    /**
     * 用户角色为admin时判定为管理员，用户不存在时返回false
     */
    @Override
    public Mono<Boolean> isAdminUser(Long userId) {
        if (userId == null) {
            return Mono.just(false);
        }
        return userRepository.findById(userId)
            .map(user -> "admin".equalsIgnoreCase(user.getRole()))
            .defaultIfEmpty(false);
    }

    /**
     * 根据ID从仓储查询用户并返回Mono响应式结果
     */
    @Override
    public Mono<User> getById(Long id) {
        return userRepository.findById(id);
    }

    /**
     * 根据ID集合从仓储批量查询用户并返回Flux响应式流
     */
    @Override
    public Flux<User> listByIds(Collection<Long> ids) {
        return userRepository.findAllById(ids);
    }

    /**
     * 按更新时间增量或全量查询用户并转换为同步VO列表，用于Neo4j数据同步
     */
    @Override
    public Mono<List<UserSyncVO>> getNeo4jSyncUsers(String updatedAfter) {
        if (updatedAfter == null || updatedAfter.isBlank()) {
            return userRepository.findAll()
                .map(this::userToVO)
                .collectList()
                .map(list -> list.isEmpty() ? new ArrayList<>() : list);
        }
        LocalDateTime after = LocalDateTime.parse(updatedAfter);
        return userRepository.findByUpdateAtAfter(after)
            .map(this::userToVO)
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }

    /** 创建 AI 用户资料 */
    @Override
    public Mono<User> createAiUser(AiUserProfileDTO profile) {
        if (!hasText(profile.name())) {
            return Mono.error(new BusinessException(HttpCode.BAD_REQUEST, Messages.AI_USERNAME_REQUIRED));
        }
        User user = new User();
        user.setName(profile.name().strip());
        user.setRole(Defaults.AI_ROLE);
        user.setPassword(UUID.randomUUID().toString());
        user.setEmail(hasText(profile.email()) ? profile.email().strip() : null);
        user.setImg(profile.img());
        user.setSignature(profile.signature());
        return saveUserAndStatus(user)
            .onErrorMap(DuplicateKeyException.class, error -> conflict("用户名或邮箱已被占用"));
    }

    /** 更新指定 AI 用户的资料 */
    @Override
    public Mono<Void> updateAiUser(Long userId, AiUserProfileDTO profile) {
        return transactionalOperator.transactional(userRepository.findByIdForUpdate(userId)
            .filter(user -> Defaults.AI_ROLE.equals(user.getRole()))
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)))
            .flatMap(user -> {
                if (profile.email() != null) {
                    user.setEmail(hasText(profile.email()) ? profile.email().strip() : null);
                }
                if (profile.img() != null) {
                    user.setImg(profile.img());
                }
                if (profile.signature() != null) {
                    user.setSignature(profile.signature());
                }
                user.setUpdateAt(LocalDateTime.now());
                return userRepository.save(user);
            }))
            .onErrorMap(DuplicateKeyException.class, error -> conflict("邮箱已被占用"))
            .then(Mono.defer(this::evictAllUsersCache));
    }

    /**
     * 为用户填充登录状态并按在线优先排序，内存分页后逐个补齐在线设备数组装分页列表VO
     */
    private Mono<UserListVO> toPagedUserList(List<User> users, List<String> statuses, long page, long size) {
        for (int index = 0; index < users.size(); index++) {
            String status = index < statuses.size() ? statuses.get(index) : null;
            users.get(index).setLoginStatus("1".equals(status) ? 1 : 0);
        }
        users.sort(Comparator.comparing(User::getLoginStatus).reversed().thenComparing(User::getId));
        int from = (int) Math.min(users.size(), Math.max(0, page - 1) * Math.max(1, size));
        int to = (int) Math.min(users.size(), from + Math.max(1, size));
        List<User> paged = users.subList(from, to);

        return Flux.fromIterable(paged)
            .flatMapSequential(user -> tokenService.getUserOnlineDeviceCount(user.getId())
                .map(deviceCount -> {
                    UserVO vo = BeanUtil.copyProperties(user, UserVO.class);
                    vo.setLoginStatus(user.getLoginStatus());
                    vo.setOnlineDeviceCount(deviceCount);
                    return vo;
                }), 8)
            .collectList()
            .map(records -> userList(records, users.size()));
    }

    /**
     * 为用户创建令牌登录会话并回写最后登录时间
     */
    private Mono<UserLoginVO> loginUser(User user) {
        if (Defaults.AI_ROLE.equals(user.getRole())) {
            return Mono.error(unauthorized(Messages.LOGIN));
        }
        return tokenService.createLoginSession(user.getId(), user.getName())
            .flatMap(login -> markLastLoginTime(user).thenReturn(login));
    }

    /**
     * 按手机号查找用户，不存在时以手机号生成用户名创建账号并初始化登录状态
     */
    private Mono<User> findOrCreatePhoneUser(String phone) {
        return findByPhone(phone)
            .switchIfEmpty(Mono.defer(() -> {
                User newUser = new User();
                newUser.setPhone(phone);
                newUser.setName(Defaults.PHONE_USER_NAME_PREFIX + phone);
                newUser.setRole("user");
                newUser.setAuthProvider("phone");
                newUser.setLastLoginAt(LocalDateTime.now());
                return encryptServerPassword(userPasswordProperties.defaultPassword())
                    .flatMap(password -> {
                        newUser.setPassword(password);
                        return saveUserAndStatus(newUser);
                    })
                    .flatMap(saved -> evictAllUsersCache().thenReturn(saved));
            }));
    }

    /**
     * 读取全量非AI用户列表的多级缓存，未命中时回源数据库加载
     */
    private Mono<UserListVO> getAllUsersFromCache() {
        return cacheUtil.get(ALL_USERS_CACHE, RedisKeys.allUsersCache(), RedisKeys.allUsersCache(),
            UserListVO.class, this::loadAllUsers);
    }

    /**
     * 从仓储查询全部非AI用户并转换为VO组装为列表结果
     */
    private Mono<UserListVO> loadAllUsers() {
        return userRepository.findByRoleNotOrderByIdAsc(Defaults.AI_ROLE)
            .map(user -> BeanUtil.copyProperties(user, UserVO.class))
            .collectList()
            .map(records -> userList(records, records.size()));
    }

    /**
     * 按用户名模糊查询非AI用户并转换为VO组装为列表结果
     */
    private Mono<UserListVO> loadUsersByUsername(String username) {
        return userRepository.findByRoleNotAndNameContainingOrderByIdAsc(Defaults.AI_ROLE, username)
            .map(user -> BeanUtil.copyProperties(user, UserVO.class))
            .collectList()
            .map(records -> userList(records, records.size()));
    }

    /**
     * 查询全部用户的ID与名称生成名称快照
     */
    private Mono<Map<Long, String>> loadUserNames() {
        return userRepository.findAllIdAndName()
            .collectMap(User::getId, user -> user.getName() == null ? "" : user.getName());
    }

    /** 加密并保存新密码，随后撤销旧会话 */
    private Mono<Void> saveResetPassword(User user, String digest, Long currentUserId, String currentToken) {
        return encryptRequestPassword(digest)
            .flatMap(password -> {
                user.setPassword(password);
                return transactionalOperator.transactional(userRepository.save(user));
            })
            .flatMap(saved -> invalidateSessionsAfterPasswordReset(saved.getId(), currentUserId, currentToken));
    }

    /** 校验资料更新权限，并标记本次是否允许写入管理员专属字段 */
    private Mono<Boolean> authorizeProfileUpdate(UserUpdateDTO dto, User target, Long currentUserId) {
        // AI 用户名作为稳定展示标识，通用资料更新不允许改名
        if (Defaults.AI_ROLE.equals(target.getRole()) && !Objects.equals(target.getName(), dto.getName())) {
            return Mono.error(new BusinessException(HttpCode.FORBIDDEN, Messages.AI_USERNAME_IMMUTABLE));
        }
        boolean emailProvided = dto.getEmail() != null && dto.getEmail().isPresent();
        boolean phoneProvided = dto.getPhone() != null && dto.getPhone().isPresent();
        boolean changesProtectedField = hasText(dto.getPassword()) || emailProvided || phoneProvided
            || (dto.getRole() != null && !dto.getRole().equals(target.getRole()));
        if (target.getId().equals(currentUserId) && !changesProtectedField) {
            return Mono.just(false);
        }
        return isAdminUser(currentUserId)
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.FORBIDDEN, Messages.USER_ADMIN_FIELDS_FORBIDDEN)));
    }

    /** 确认绑定请求对应当前有效用户 */
    private Mono<User> requireBindingUser(Long userId) {
        if (userId == null) {
            return Mono.error(unauthorized(Messages.USER_NOT_LOGIN));
        }
        return userRepository.findById(userId)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)));
    }

    /** 允许再次绑定自己的联系方式，拒绝其他用户已占用的联系方式 */
    private Mono<Void> ensureContactAvailable(Mono<User> owner, Long userId, String conflictMessage) {
        return owner.filter(user -> !userId.equals(user.getId()))
            .flatMap(user -> Mono.<Void>error(conflict(conflictMessage)))
            .then();
    }

    /** 唯一索引处理并发绑定冲突，写入成功后失效用户列表缓存 */
    private Mono<Void> saveBoundContact(Mono<Integer> update, String conflictMessage) {
        return update.onErrorMap(DuplicateKeyException.class, error -> conflict(conflictMessage))
            .then(Mono.defer(this::evictAllUsersCache));
    }

    /** 当前用户重置时保留当前会话，否则撤销目标用户的全部会话 */
    private Mono<Void> invalidateSessionsAfterPasswordReset(Long targetUserId, Long currentUserId,
        String currentToken) {
        if (targetUserId.equals(currentUserId) && currentToken != null) {
            return tokenService.removeOtherSessions(targetUserId, currentToken).then();
        }
        return tokenService.forceLogoutUser(targetUserId);
    }

    /**
     * 事务保存用户的最后登录时间并失效全量用户缓存
     */
    private Mono<Void> markLastLoginTime(User user) {
        user.setLastLoginAt(LocalDateTime.now());
        return transactionalOperator.transactional(userRepository.save(user))
            .then(evictAllUsersCache());
    }

    /**
     * 失效全量用户列表的多级缓存
     */
    private Mono<Void> evictAllUsersCache() {
        return cacheUtil.evict(RedisKeys.allUsersCache(), ALL_USERS_CACHE);
    }

    /**
     * 失效用户名称快照的多级缓存
     */
    private Mono<Void> evictUserNamesCache() {
        return cacheUtil.evict(RedisKeys.userNames(), USER_NAMES_CACHE);
    }

    /**
     * 失效指定用户角色查询的多级缓存
     */
    private Mono<Void> evictUserRoleCache(Long userId) {
        return cacheUtil.evict(RedisKeys.userRole(userId), PermissionCheckerImpl.USER_ROLE_CACHE);
    }

    /** 等待用户及绑定事务完整提交再向调用方交付结果 */
    private Mono<User> committedOAuthUser(Mono<User> operation) {
        return transactionalOperator.transactional(operation.flux()).singleOrEmpty();
    }

    /** 依据绑定查找账号，刷新第三方资料和最后登录时间 */
    private Mono<User> findOAuthUser(String provider, OAuthIdentityDTO identity) {
        return authorizationRepository.findByProviderAndProviderUserId(provider, identity.providerUserId())
            .flatMap(binding -> lockOAuthUser(binding.getUserId())
                .flatMap(user -> authorizationRepository.findActiveByIdForUpdate(binding.getId())
                    .filter(current -> identity.providerUserId().equals(current.getProviderUserId()))
                    .flatMap(current -> saveAuthorization(current, identity))
                    .flatMap(ignored -> {
                        user.setLastLoginAt(LocalDateTime.now());
                        return userRepository.save(user);
                    })));
    }

    /** 创建 OAuth 首次登录的账号，在提交后初始化在线状态和缓存 */
    private Mono<User> createOAuthUser(String provider, OAuthIdentityDTO identity, int attempt) {
        User user = new User();
        String base = hasText(identity.providerName())
            ? identity.providerName()
            : hasText(identity.providerLogin()) ? identity.providerLogin() : provider;
        String suffix = attempt == 0 ? "" : "-" + UUID.randomUUID().toString().substring(0, 8);
        int length = Math.min(base.codePointCount(0, base.length()), 255 - suffix.length());
        user.setName(base.substring(0, base.offsetByCodePoints(0, length)) + suffix);
        user.setEmail(hasText(identity.email()) ? identity.email() : null);
        String avatar = identity.avatarUrl();
        user.setImg(avatar != null && avatar.length() <= 255 ? avatar : null);
        user.setAge(18);
        user.setRole("user");
        user.setAuthProvider(provider);
        user.setLastLoginAt(LocalDateTime.now());
        return encryptServerPassword(userPasswordProperties.defaultPassword())
            .flatMap(password -> {
                user.setPassword(password);
                return committedOAuthUser(userRepository.save(user)
                    .flatMap(saved -> saveAuthorization(newAuthorization(saved.getId(), provider), identity)
                        .thenReturn(saved)));
            })
            .flatMap(saved -> Mono.when(redisUtil.set(RedisKeys.userStatus(saved.getId()), "0"),
                evictAllUsersCache(), evictUserNamesCache()).thenReturn(saved))
            .onErrorResume(DuplicateKeyException.class, error -> committedOAuthUser(findOAuthUser(provider, identity))
                .switchIfEmpty(Mono.defer(() -> {
                    String detail = error.getMostSpecificCause().getMessage();
                    if (detail != null && detail.contains("uk_user_email")) {
                        return Mono.error(oauthConflict(Messages.OAUTH_EMAIL_CONFLICT));
                    }
                    if (attempt < 4 && detail != null && detail.contains("uk_user_name")) {
                        return createOAuthUser(provider, identity, attempt + 1);
                    }
                    return Mono.error(error);
                })));
    }

    /** 锁定当前账号并在身份缺失时拒绝操作 */
    private Mono<User> lockOAuthUser(Long userId) {
        if (userId == null || userId <= 0) {
            return Mono.error(unauthorized(Messages.GET_USER_TOKEN_ID));
        }
        return userRepository.findByIdForUpdate(userId)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_USER)));
    }

    /** 初始化一条尚未保存的授权 */
    private Authorization newAuthorization(Long userId, String provider) {
        Authorization binding = new Authorization();
        binding.setUserId(userId);
        binding.setProvider(provider);
        binding.setCreateAt(LocalDateTime.now());
        return binding;
    }

    /** 写入第三方资料，身份变化时刷新绑定时间 */
    private Mono<Authorization> saveAuthorization(Authorization binding, OAuthIdentityDTO identity) {
        LocalDateTime now = LocalDateTime.now();
        boolean sameIdentity = identity.providerUserId().equals(binding.getProviderUserId());
        if (!sameIdentity) {
            binding.setBoundAt(now);
        }
        binding.setProviderUserId(identity.providerUserId());
        binding.setProviderLogin(identity.providerLogin());
        binding.setProviderName(identity.providerName());
        binding.setProviderUrl(identity.providerUrl());
        binding.setAvatarUrl(identity.avatarUrl());
        binding.setEmail(identity.email());
        // 微信可能只返回 openid，同一绑定保留此前获取的 unionid
        if (!sameIdentity || !"wechat_miniprogram".equals(binding.getProvider()) || identity.providerData() != null) {
            binding.setProviderData(identity.providerData());
        }
        binding.setUpdateAt(now);
        return authorizationRepository.save(binding);
    }

    /** 判断用户是否拥有目标绑定及其他可用的登录方式 */
    private boolean canUnbind(User user, List<Authorization> bindings, String provider) {
        return bindings.stream().anyMatch(item -> provider.equals(item.getProvider()))
            && ((hasText(user.getPassword()) && !Defaults.HIDE_PASSWORD.equals(user.getPassword()))
                || hasText(user.getEmail()) || hasText(user.getPhone()) || bindings.size() > 1);
    }

    /** 构造只向账号所有者展示的绑定资料 */
    private AuthorizationVO toAuthorizationVO(Authorization binding) {
        return new AuthorizationVO(binding.getProvider(), binding.getProviderLogin(),
            binding.getProviderUrl(), binding.getBoundAt());
    }

    /** 将 OAuth 业务冲突映射为 HTTP 409 */
    private BusinessException oauthConflict(String message) {
        return new BusinessException(HttpCode.CONFLICT, message);
    }

    /**
     * 校验登录图形验证码，校验失败时抛出未授权业务异常
     */
    private Mono<Void> validateLoginCaptcha(String captchaId, String captchaText) {
        return imageCaptchaService.verifyCaptcha(captchaId, captchaText)
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(unauthorized(Messages.IMAGE_CAPTCHA_INVALID)))
            .then();
    }

    /**
     * 根据账号保存的摘要校验登录密码，校验失败时抛出未授权业务异常
     */
    private Mono<Void> validatePassword(String digest, User user) {
        return Mono.fromCallable(() -> passwordEncryptor.matchPassword(
            passwordEncryptor.requireSha256Digest(digest), user.getPassword()))
            .subscribeOn(Schedulers.boundedElastic())
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(unauthorized(Messages.LOGIN)))
            .then();
    }

    /**
     * 在弹性调度器上异步BCrypt加密并返回Mono结果
     */
    private Mono<String> encryptPassword(String value) {
        return Mono.fromCallable(() -> passwordEncryptor.encryptPassword(value))
            .subscribeOn(Schedulers.boundedElastic());
    }

    /**
     * 校验前端密码摘要后异步BCrypt加密并返回Mono结果
     */
    private Mono<String> encryptRequestPassword(String digest) {
        return encryptPassword(passwordEncryptor.requireSha256Digest(digest));
    }

    /**
     * 将服务端明文密码计算摘要后异步BCrypt加密并返回Mono结果
     */
    private Mono<String> encryptServerPassword(String rawPassword) {
        return encryptPassword(passwordEncryptor.hashPassword(rawPassword));
    }

    /**
     * 按管理员是否指定摘要选择重置密码：指定时直接用摘要加密，否则用配置的默认密码
     */
    private Mono<String> resolveResetPassword(String passwordDigest) {
        return hasText(passwordDigest)
            ? encryptRequestPassword(passwordDigest)
            : encryptServerPassword(userPasswordProperties.defaultPassword());
    }

    /**
     * 以总数与用户列表构建分页列表VO
     */
    private UserListVO userList(List<UserVO> users, long total) {
        return UserListVO.builder().total(total).list(users).build();
    }

    /**
     * 判断字符串非null且非空白
     */
    private boolean hasText(String value) {
        return value != null && !value.isBlank();
    }

    /**
     * 通过BCrypt密文前缀判断密码是否已经过加密
     */
    private boolean isEncoded(String password) {
        return password != null && (password.startsWith("$2a$") || password.startsWith("$2b$")
            || password.startsWith("$2x$") || password.startsWith("$2y$"));
    }

    /**
     * 过滤null并去重，规范化ID列表
     */
    private List<Long> normalizeIds(List<Long> ids) {
        return ids == null ? List.of() : ids.stream().filter(id -> id != null).distinct().toList();
    }

    /**
     * 构建HTTP 404状态码的业务异常
     */
    private BusinessException notFound(String message) {
        return BusinessException.builder().httpStatus(HttpCode.NOT_FOUND).errorMessage(message).build();
    }

    /**
     * 构建HTTP 401状态码的业务异常
     */
    private BusinessException unauthorized(String message) {
        return BusinessException.builder().httpStatus(HttpCode.UNAUTHORIZED).errorMessage(message).build();
    }

    /**
     * 构建HTTP 409冲突状态码的业务异常
     */
    private BusinessException conflict(String message) {
        return BusinessException.builder().httpStatus(HttpCode.CONFLICT).errorMessage(message).build();
    }

    /**
     * 用户实体转 Map，字段名与数据库列名保持一致，用于 Neo4j 同步
     */
    private UserSyncVO userToVO(User user) {
        return new UserSyncVO(
            user.getId(),
            user.getName(),
            user.getAge(),
            user.getEmail(),
            user.getPhone(),
            user.getRole(),
            user.getImg(),
            user.getSignature(),
            user.getCreateAt(),
            user.getUpdateAt());
    }

}
