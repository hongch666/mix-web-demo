package com.hcsy.spring.application.service.impl;

import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.UUID;

import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RedisKeys;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.JwtUtil;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.RedisUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.dto.AuthIdentityDTO;
import com.hcsy.spring.entity.vo.TokenRefreshVO;
import com.hcsy.spring.entity.vo.UserLoginVO;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * TokenService 的实现，基于 JWT 与 Redis 会话哈希维护登录会话，校验令牌签名与反向索引，支持刷新令牌轮换、多设备管理与过期会话清理
 */
@Service
@RequiredArgsConstructor
public class TokenServiceImpl implements TokenService {
    private static final String BEARER_PREFIX = Defaults.BEARER_PREFIX;
    /** 允许从 query 读取 token 的路径：仅浏览器无法设置自定义请求头的 WebSocket / SSE 长连接 */
    private static final List<String> QUERY_TOKEN_PATHS = List.of("/ws", "/sse");
    /** 原子创建会话及其索引的脚本 */
    private static final RedisScript<Long> CREATE_SESSION_SCRIPT = RedisScript.of(Scripts.REDIS_CREATE_SESSION,
        Long.class);
    /** 原子轮换访问与刷新令牌的脚本 */
    private static final RedisScript<Long> ROTATE_SESSION_SCRIPT = RedisScript.of(Scripts.REDIS_ROTATE_SESSION,
        Long.class);
    /** 原子移除除当前会话外全部会话的脚本 */
    private static final RedisScript<Long> KICK_OTHER_SESSIONS_SCRIPT = RedisScript.of(
        Scripts.REDIS_KICK_OTHER_SESSIONS, Long.class);
    /** 原子移除单个会话的脚本 */
    private static final RedisScript<Long> REMOVE_SESSION_SCRIPT = RedisScript.of(Scripts.REDIS_REMOVE_SESSION,
        Long.class);
    /** 原子移除用户全部会话的脚本 */
    private static final RedisScript<Long> REMOVE_ALL_SESSIONS_SCRIPT = RedisScript.of(
        Scripts.REDIS_REMOVE_ALL_SESSIONS, Long.class);

    private final RedisUtil redisUtil;
    private final RedisDistributedLock distributedLock;
    private final JwtUtil jwtUtil;
    private final SimpleLogger logger;

    /**
     * 校验访问令牌的JWT签名及Redis反向索引、会话记录与用户在线状态，通过后返回用户身份的Mono结果
     */
    @Override
    public Mono<AuthIdentityDTO> validateAccessToken(String accessToken) {
        return Mono.defer(() -> {
            jwtUtil.validateAccessToken(accessToken);

            Long userId = jwtUtil.extractUserId(accessToken);
            String sessionId = jwtUtil.extractSessionId(accessToken);
            String sessionKey = RedisKeys.userSession(userId, sessionId);
            String expectedValue = userId + ":" + sessionId;

            Mono<String> accessIndex = redisUtil.get(RedisKeys.userAccess(accessToken)).defaultIfEmpty("");
            Mono<String> storedAccessToken = redisUtil.getHash(sessionKey, RedisKeys.SESSION_HASH_ACCESS_TOKEN)
                .defaultIfEmpty("");
            Mono<String> sessionUsername = redisUtil.getHash(sessionKey, RedisKeys.SESSION_HASH_USERNAME)
                .defaultIfEmpty("");
            Mono<String> userStatus = redisUtil.get(RedisKeys.userStatus(userId)).defaultIfEmpty("");

            return Mono.zip(accessIndex, storedAccessToken, sessionUsername, userStatus)
                .flatMap(values -> {
                    if (!expectedValue.equals(values.getT1())
                        || !accessToken.equals(values.getT2())
                        || "0".equals(values.getT4())) {
                        logger.warning(Messages.USER_NOT_LOGIN);
                        return Mono.error(unauthorized(Messages.USER_NOT_LOGIN));
                    }

                    String username = values.getT3().isEmpty()
                        ? jwtUtil.extractUsername(accessToken)
                        : values.getT3();
                    logger.debug(Messages.AUTH_IDENTITY_RESOLVED, userId, sessionId);
                    return Mono.just(new AuthIdentityDTO(userId, username, sessionId));
                });
        });
    }

    /**
     * 从Authorization头、令牌参数或转发URI查询参数中提取访问令牌并复用统一校验逻辑，返回用户身份
     */
    @Override
    public Mono<AuthIdentityDTO> validateGatewayAccessToken(
        String authorization, String accessToken, String forwardedUri) {
        String token = extractGatewayAccessToken(authorization, accessToken, forwardedUri);
        if (token == null) {
            return Mono.error(unauthorized(Messages.USER_NOT_LOGIN));
        }
        return validateAccessToken(token);
    }

    /**
     * 生成会话ID与访问刷新双令牌，写入Redis会话哈希、反向索引及会话集合，返回含在线设备数的登录信息
     */
    @Override
    public Mono<UserLoginVO> createLoginSession(Long userId, String username) {
        String sessionId = UUID.randomUUID().toString().replace("-", "");
        String accessToken = jwtUtil.generateAccessToken(userId, username, sessionId);
        String refreshToken = jwtUtil.generateRefreshToken(userId, username, sessionId);
        long accessTtl = jwtUtil.getAccessExpirationSeconds();
        long refreshTtl = jwtUtil.getRefreshExpirationSeconds();
        String sessionKey = RedisKeys.userSession(userId, sessionId);
        String sessionsKey = RedisKeys.userSessions(userId);

        List<String> keys = List.of(sessionKey, RedisKeys.userAccess(accessToken), RedisKeys.userRefresh(refreshToken),
            sessionsKey, RedisKeys.userStatus(userId));
        List<String> args = List.of(userId + ":" + sessionId, accessToken, refreshToken, username,
            Long.toString(accessTtl), Long.toString(refreshTtl), sessionId);
        return executeSessionScript(CREATE_SESSION_SCRIPT, keys, args)
            .map(deviceCount -> {
                logger.info(Messages.LOGIN_SESSION_CREATED, userId, sessionId);
                return UserLoginVO.builder()
                    .accessToken(accessToken)
                    .refreshToken(refreshToken)
                    .tokenType(Defaults.TOKEN_TYPE_BEARER)
                    .expiresIn(accessTtl)
                    .refreshExpiresIn(refreshTtl)
                    .userId(userId)
                    .username(username)
                    .sessionId(sessionId)
                    .onlineDeviceCount(deviceCount)
                    .build();
            });
    }

    /**
     * 在分布式锁保护下校验并轮换刷新令牌，锁被占用时拒绝本次刷新
     */
    @Override
    public Mono<TokenRefreshVO> refreshToken(String refreshToken) {
        return Mono.defer(() -> {
            jwtUtil.validateRefreshToken(refreshToken);
            Long userId = jwtUtil.extractUserId(refreshToken);
            String sessionId = jwtUtil.extractSessionId(refreshToken);
            String lockKey = RedisKeys.lockTokenRefresh(refreshToken);

            return distributedLock.tryLock(lockKey, Defaults.LOCK_TOKEN_REFRESH_EXPIRE)
                .switchIfEmpty(Mono.error(unauthorized(Messages.REFRESH_TOKEN_INVALID)))
                .flatMap(lockValue -> releaseRefreshLockAfter(
                    lockKey,
                    lockValue,
                    refreshTokenLocked(refreshToken, userId, sessionId)));
        });
    }

    /**
     * 通过访问令牌的反向索引解析出用户与会话ID后删除对应会话
     */
    @Override
    public Mono<Void> removeSessionByAccessToken(String accessToken) {
        return redisUtil.get(RedisKeys.userAccess(accessToken))
            .flatMap(value -> {
                String[] parts = value.split(":", 2);
                if (parts.length != 2) {
                    return Mono.empty();
                }
                return removeSession(Long.parseLong(parts[0]), parts[1]);
            })
            .then();
    }

    /**
     * 删除指定会话的令牌反向索引与会话记录并移出会话集合，剩余会话为空时将用户置为离线
     */
    @Override
    public Mono<Void> removeSession(Long userId, String sessionId) {
        return removeSessionAtomically(userId, sessionId, false).then();
    }

    /**
     * 以用户会话集合的大小作为在线设备数量返回
     */
    @Override
    public Mono<Long> getUserOnlineDeviceCount(Long userId) {
        return redisUtil.getSetSize(RedisKeys.userSessions(userId));
    }

    /**
     * 并发删除用户全部会话并将登录状态置为离线，实现强制下线
     */
    @Override
    public Mono<Void> forceLogoutUser(Long userId) {
        List<String> keys = List.of(RedisKeys.userSessions(userId), RedisKeys.userStatus(userId));
        List<String> args = List.of(RedisKeys.userSession(userId, ""), RedisKeys.userAccess(""),
            RedisKeys.userRefresh(""));
        return executeSessionScript(REMOVE_ALL_SESSIONS_SCRIPT, keys, args)
            .doOnNext(count -> logger.info(Messages.ADMIN_SESSION_CLEAN, userId, count)).then();
    }

    /**
     * 删除除当前访问令牌对应会话外的其他全部会话，返回移除数量并按需刷新会话集合过期时间
     */
    @Override
    public Mono<Integer> removeOtherSessions(Long userId, String currentAccessToken) {
        String currentSessionId = jwtUtil.extractSessionId(currentAccessToken);
        List<String> keys = List.of(RedisKeys.userSessions(userId), RedisKeys.userSession(userId, currentSessionId),
            RedisKeys.userAccess(currentAccessToken), RedisKeys.userStatus(userId));
        List<String> args = List.of(userId + ":" + currentSessionId, currentAccessToken, currentSessionId,
            RedisKeys.userSession(userId, ""), RedisKeys.userAccess(""), RedisKeys.userRefresh(""));
        return executeSessionScript(KICK_OTHER_SESSIONS_SCRIPT, keys, args)
            .flatMap(count -> count < 0
                ? Mono.error(unauthorized(Messages.USER_NOT_LOGIN))
                : Mono.just(Math.toIntExact(count)));
    }

    /**
     * 扫描所有用户会话键并清理其中已失效的会话，记录清理总数
     */
    @Override
    public Mono<Void> cleanupExpiredTokens() {
        return redisUtil.getKeys(RedisKeys.userSessionsPattern())
            .flatMap(this::cleanupUserSessions, 4)
            .reduce(0, Integer::sum)
            .doOnNext(cleaned -> logger.info(Messages.TOTAL_SESSION_CLEAN, 0, cleaned))
            .then();
    }
    /**
     * 持锁后校验刷新令牌的反向索引与会话记录，校验通过则执行令牌轮换
     */
    private Mono<TokenRefreshVO> refreshTokenLocked(String refreshToken, Long userId, String sessionId) {
        String sessionKey = RedisKeys.userSession(userId, sessionId);
        String expectedValue = userId + ":" + sessionId;

        Mono<String> reverseValue = redisUtil.get(RedisKeys.userRefresh(refreshToken)).defaultIfEmpty("");
        Mono<String> storedRefreshToken = redisUtil.getHash(sessionKey, RedisKeys.SESSION_HASH_REFRESH_TOKEN)
            .defaultIfEmpty("");
        Mono<String> username = redisUtil.getHash(sessionKey, RedisKeys.SESSION_HASH_USERNAME).defaultIfEmpty("");
        return Mono.zip(reverseValue, storedRefreshToken, username)
            .flatMap(values -> {
                if (!expectedValue.equals(values.getT1()) || !refreshToken.equals(values.getT2())) {
                    return Mono.error(unauthorized(Messages.REFRESH_TOKEN_INVALID));
                }
                if (values.getT3().isEmpty()) {
                    return Mono.error(unauthorized(Messages.SESSION_NOT_FOUND));
                }
                return rotateTokens(userId, sessionId, values.getT3(), refreshToken);
            });
    }

    /**
     * 在操作完成或失败后释放刷新令牌的分布式锁并透传原结果或异常
     */
    private <T> Mono<T> releaseRefreshLockAfter(String lockKey, String lockValue, Mono<T> operation) {
        return operation
            .flatMap(result -> distributedLock.unlock(lockKey, lockValue).thenReturn(result))
            .onErrorResume(error -> distributedLock.unlock(lockKey, lockValue)
                .onErrorResume(unlockError -> Mono.empty())
                .then(Mono.error(error)));
    }

    /**
     * 轮换令牌对，生成新的访问与刷新令牌并更新会话哈希与反向索引，删除旧令牌索引后返回刷新结果
     */
    private Mono<TokenRefreshVO> rotateTokens(
        Long userId, String sessionId, String username, String oldRefreshToken) {
        String newAccessToken = jwtUtil.generateAccessToken(userId, username, sessionId);
        String newRefreshToken = jwtUtil.generateRefreshToken(userId, username, sessionId);
        long accessTtl = jwtUtil.getAccessExpirationSeconds();
        long refreshTtl = jwtUtil.getRefreshExpirationSeconds();
        String sessionKey = RedisKeys.userSession(userId, sessionId);

        List<String> keys = List.of(sessionKey, RedisKeys.userRefresh(oldRefreshToken),
            RedisKeys.userAccess(newAccessToken), RedisKeys.userRefresh(newRefreshToken),
            RedisKeys.userSessions(userId), RedisKeys.userStatus(userId));
        List<String> args = List.of(userId + ":" + sessionId, oldRefreshToken, sessionId, newAccessToken,
            newRefreshToken, Long.toString(accessTtl), Long.toString(refreshTtl), RedisKeys.userAccess(""));
        return executeSessionScript(ROTATE_SESSION_SCRIPT, keys, args)
            .map(result -> result == 1L)
            .filter(Boolean.TRUE::equals)
            .switchIfEmpty(Mono.error(unauthorized(Messages.REFRESH_TOKEN_INVALID)))
            .map(ignored -> {
                logger.info(Messages.REFRESH_TOKEN_SUCCESS);
                return TokenRefreshVO.builder()
                    .accessToken(newAccessToken)
                    .refreshToken(newRefreshToken)
                    .tokenType(Defaults.TOKEN_TYPE_BEARER)
                    .expiresIn(accessTtl)
                    .refreshExpiresIn(refreshTtl)
                    .userId(userId)
                    .username(username)
                    .sessionId(sessionId)
                    .build();
            });
    }

    /**
     * 清理单个用户会话集合下已失效的会话，返回清理数量并容忍键解析异常
     */
    private Mono<Integer> cleanupUserSessions(String key) {
        Long userId;
        try {
            userId = Long.parseLong(key.substring(RedisKeys.userSessionsPattern().length() - 1));
        } catch (RuntimeException error) {
            logger.error(Messages.EXPIRED_USER_FAIL + key, error);
            return Mono.just(0);
        }

        return redisUtil.getSet(key)
            .flatMapMany(Flux::fromIterable)
            .flatMap(sessionId -> removeSessionAtomically(userId, sessionId, true).map(Math::toIntExact), 8)
            .reduce(0, Integer::sum)
            .doOnNext(cleaned -> {
                if (cleaned > 0) {
                    logger.info(Messages.SESSION_CLEAN_LOG, key, cleaned);
                }
            })
            .onErrorResume(error -> {
                logger.error(Messages.EXPIRED_USER_FAIL + key, error);
                return Mono.just(0);
            });
    }

    /**
     * 通过会话内刷新令牌的反向索引判断该会话是否仍然有效
     */
    private Mono<Long> removeSessionAtomically(Long userId, String sessionId, boolean expiredOnly) {
        List<String> keys = List.of(RedisKeys.userSession(userId, sessionId), RedisKeys.userSessions(userId),
            RedisKeys.userStatus(userId));
        List<String> args = List.of(sessionId, RedisKeys.userAccess(""), RedisKeys.userRefresh(""),
            userId + ":" + sessionId, expiredOnly ? "expired" : "always");
        return executeSessionScript(REMOVE_SESSION_SCRIPT, keys, args);
    }

    /**
     * 执行会话脚本并返回首个结果，脚本未返回结果时以状态异常中断
     */
    private Mono<Long> executeSessionScript(RedisScript<Long> script, List<String> keys, List<String> args) {
        return redisUtil.executeScript(script, keys, args).next()
            .switchIfEmpty(Mono.error(new IllegalStateException(Messages.REDIS_SCRIPT_NO_RESULT)));
    }

    /**
     * 依次从Authorization头、令牌参数及转发URI的token查询参数中提取并解码访问令牌
     * query token 仅对 /ws、/sse 长连接路径生效，其他路径必须携带请求头，否则返回 null 由调用方拒绝
     */
    private String extractGatewayAccessToken(String authorization, String accessToken, String forwardedUri) {
        if (authorization != null && !authorization.isBlank()) {
            return authorization.startsWith(BEARER_PREFIX)
                ? authorization.substring(BEARER_PREFIX.length()).trim()
                : authorization.trim();
        }
        if (accessToken != null && !accessToken.isBlank()) {
            return accessToken.trim();
        }
        if (forwardedUri == null || !allowsQueryToken(extractPath(forwardedUri))) {
            return null;
        }

        int queryStart = forwardedUri.indexOf('?');
        if (queryStart < 0 || queryStart == forwardedUri.length() - 1) {
            return null;
        }
        String query = forwardedUri.substring(queryStart + 1);
        int fragmentStart = query.indexOf('#');
        if (fragmentStart >= 0) {
            query = query.substring(0, fragmentStart);
        }
        for (String pair : query.split("&")) {
            int separator = pair.indexOf('=');
            if (separator > 0 && Defaults.QUERY_PARAM_TOKEN.equals(pair.substring(0, separator))) {
                return URLDecoder.decode(pair.substring(separator + 1), StandardCharsets.UTF_8);
            }
        }
        return null;
    }

    /**
     * 从转发URI中提取不含查询串与片段的path，path 为空时返回空字符串
     */
    private String extractPath(String forwardedUri) {
        String withoutQuery = forwardedUri;
        int queryStart = withoutQuery.indexOf('?');
        if (queryStart >= 0) {
            withoutQuery = withoutQuery.substring(0, queryStart);
        }
        int fragmentStart = withoutQuery.indexOf('#');
        if (fragmentStart >= 0) {
            withoutQuery = withoutQuery.substring(0, fragmentStart);
        }
        return withoutQuery;
    }

    /**
     * 判断path是否属于允许从query读取token的长连接路径
     */
    private boolean allowsQueryToken(String path) {
        return QUERY_TOKEN_PATHS.stream().anyMatch(allowed -> path.equals(allowed) || path.startsWith(allowed + "/"));
    }

    /**
     * 构建HTTP 401未授权状态码的业务异常
     */
    private BusinessException unauthorized(String message) {
        return BusinessException.builder().httpStatus(HttpCode.UNAUTHORIZED).errorMessage(message).build();
    }

}
