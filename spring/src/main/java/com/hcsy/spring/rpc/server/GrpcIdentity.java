package com.hcsy.spring.rpc.server;

/**
 * gRPC 鉴权通过后写入请求上下文的内部令牌与用户身份信息
 *
 * @param internalToken 剥离 Bearer 前缀的内部令牌原文
 * @param userId 有效正整数用户 ID，系统调用为 null
 * @param username 透传的用户名
 * @param sessionId 透传的会话 ID
 * @param token 剥离 Bearer 前缀的用户访问令牌
 */
public record GrpcIdentity(String internalToken, Long userId, String username, String sessionId, String token) {
}
