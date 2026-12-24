package com.hcsy.spring.rpc.server;

import java.net.SocketAddress;
import java.util.Locale;

import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.InternalTokenUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.rpc.GrpcPaths;

import io.grpc.Grpc;
import io.grpc.Metadata;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.ServerInterceptor;
import io.grpc.Status;
import lombok.RequiredArgsConstructor;

/**
 * gRPC 服务端统一鉴权拦截器：校验内部令牌并透传身份上下文，失败返回 UNAUTHENTICATED 并记录 L12 日志
 */
@Component
@RequiredArgsConstructor
public class GrpcAuthServerInterceptor implements ServerInterceptor {

    private static final String UNAUTHENTICATED_MESSAGE = "内部令牌缺失或无效";
    private static final Metadata.Key<String> INTERNAL_TOKEN_KEY = Metadata.Key.of("internal-token",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> X_INTERNAL_TOKEN_KEY = Metadata.Key.of("x-internal-token",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> USER_ID_KEY = Metadata.Key.of("x-user-id",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> USERNAME_KEY = Metadata.Key.of("x-username",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> SESSION_ID_KEY = Metadata.Key.of("x-session-id",
        Metadata.ASCII_STRING_MARSHALLER);
    private static final Metadata.Key<String> AUTHORIZATION_KEY = Metadata.Key.of("authorization",
        Metadata.ASCII_STRING_MARSHALLER);

    private final InternalTokenUtil internalTokenUtil;
    private final SimpleLogger logger;

    /** 校验入站内部令牌并构造身份上下文，鉴权失败直接关闭调用并返回空 listener */
    @Override
    public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
        ServerCall<ReqT, RespT> serverCall,
        Metadata headers,
        ServerCallHandler<ReqT, RespT> next) {
        String rpcPath = GrpcPaths.normalize(serverCall.getMethodDescriptor().getFullMethodName());
        String peer = peerOf(serverCall);
        String bearer = firstNonBlank(headers.get(INTERNAL_TOKEN_KEY), headers.get(X_INTERNAL_TOKEN_KEY));
        String rawToken = stripBearer(bearer);
        if (rawToken == null || rawToken.isBlank()) {
            return reject(serverCall, rpcPath, peer, "missing");
        }

        try {
            boolean valid = internalTokenUtil.validateInternalToken(rawToken);
            if (!valid) {
                return reject(serverCall, rpcPath, peer, "invalid");
            }
        } catch (BusinessException error) {
            return reject(serverCall, rpcPath, peer, isExpired(error) ? "expired" : "invalid");
        } catch (Exception error) {
            return reject(serverCall, rpcPath, peer, "invalid");
        }

        Long claimUserId = safeExtractUserId(rawToken);
        Long headerUserId = parseLong(headers.get(USER_ID_KEY));
        Long userId = positiveId(headerUserId != null ? headerUserId : claimUserId);
        String userToken = stripBearer(headers.get(AUTHORIZATION_KEY));
        GrpcIdentity identity = new GrpcIdentity(rawToken, userId, headers.get(USERNAME_KEY),
            headers.get(SESSION_ID_KEY), userToken);
        return GrpcCallContexts.interceptWithIdentity(identity, serverCall, headers, next);
    }

    private <ReqT, RespT> ServerCall.Listener<ReqT> reject(ServerCall<ReqT, RespT> serverCall,
        String rpcPath, String peer, String category) {
        logger.warning("[gRPC] auth failed rpcPath=" + rpcPath + " peer=" + peer
            + " category=" + category + " code=UNAUTHENTICATED");
        serverCall.close(Status.UNAUTHENTICATED.withDescription(UNAUTHENTICATED_MESSAGE), new Metadata());
        return new ServerCall.Listener<>() {
        };
    }

    /** 优先返回第一个非空白字符串，否则返回第二个 */
    private String firstNonBlank(String first, String second) {
        return first != null && !first.isBlank() ? first : second;
    }

    /** 剥离令牌字符串开头的 Bearer 前缀并去除首尾空白 */
    private String stripBearer(String value) {
        if (value == null) {
            return null;
        }
        String trimmed = value.trim();
        if (trimmed.regionMatches(true, 0, Defaults.BEARER_PREFIX, 0, Defaults.BEARER_PREFIX.length())) {
            return trimmed.substring(Defaults.BEARER_PREFIX.length()).trim();
        }
        return trimmed;
    }

    /** 判断令牌校验业务异常是否属于令牌过期 */
    private boolean isExpired(BusinessException error) {
        return Messages.INTERNAL_TOKEN_EXPIRED.equals(error.getErrorMessage())
            || (error.getMessage() != null && error.getMessage().contains("过期"));
    }

    /** 从已验证的内部令牌提取 userId claim，解析失败返回 null */
    private Long safeExtractUserId(String token) {
        try {
            return internalTokenUtil.extractUserId(token);
        } catch (RuntimeException error) {
            return null;
        }
    }

    /** 安全解析字符串为 Long，失败返回 null */
    private Long parseLong(String text) {
        if (text == null || text.isBlank()) {
            return null;
        }
        try {
            return Long.parseLong(text.trim());
        } catch (NumberFormatException error) {
            return null;
        }
    }

    /** 仅保留正整数用户 ID，非正数视为系统调用返回 null */
    private Long positiveId(Long value) {
        return value != null && value > 0 ? value : null;
    }

    /** 提取服务端对端网络地址或 authority 用于日志 */
    private String peerOf(ServerCall<?, ?> serverCall) {
        SocketAddress remote = serverCall.getAttributes().get(Grpc.TRANSPORT_ATTR_REMOTE_ADDR);
        if (remote != null) {
            return remote.toString();
        }
        String authority = serverCall.getAuthority();
        return authority == null ? "unknown" : authority.toLowerCase(Locale.ROOT);
    }
}
