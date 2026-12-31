package com.hcsy.spring.common.utils;

import java.nio.charset.StandardCharsets;
import java.security.Key;
import java.util.Date;
import java.util.HashMap;
import java.util.Map;

import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.config.properties.InternalTokenProperties;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.ExpiredJwtException;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.SignatureAlgorithm;
import io.jsonwebtoken.security.Keys;
import jakarta.annotation.PostConstruct;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

/**
 * 封装内部服务令牌的生成、校验与用户ID解析，用于微服务间请求的身份互信
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class InternalTokenUtil {
    private final InternalTokenProperties internalTokenProperties;
    private final SimpleLogger logger;
    private Key key;

    /**
     * 启动时校验并初始化内部服务令牌的 HMAC 签名密钥
     */
    @PostConstruct
    public void initKey() {
        if (internalTokenProperties.secret() == null || internalTokenProperties.secret().isEmpty()) {
            throw BusinessException.builder().httpStatus(HttpCode.INTERNAL_SERVER_ERROR)
                .errorMessage(Messages.INTERNAL_TOKEN_NOT_NULL).build();
        }
        key = Keys.hmacShaKeyFor(internalTokenProperties.secret().getBytes(StandardCharsets.UTF_8));
        log.info(Messages.INTERNAL_TOKEN_INIT);
    }

    /**
     * 生成内部服务令牌（短有效期）
     */
    public String generateInternalToken(Long userId, String serviceName) {
        Map<String, Object> claims = new HashMap<>();
        claims.put("userId", userId);
        claims.put("serviceName", serviceName);
        claims.put("tokenType", "internal");

        return Jwts
            .builder()
            .setClaims(claims)
            .setSubject("internal_service_token")
            .setIssuedAt(new Date())
            .setExpiration(new Date(System.currentTimeMillis() + internalTokenProperties.expiration()))
            .signWith(key, SignatureAlgorithm.HS256)
            .compact();
    }

    /**
     * 验证内部令牌有效性
     */
    public boolean validateInternalToken(String token) {
        try {
            Jwts
                .parserBuilder()
                .setSigningKey(key)
                .build()
                .parseClaimsJws(token);
            logger.debug(Messages.INTERNAL_TOKEN_VALIDATE_SUCCESS);
            return true;
        } catch (ExpiredJwtException e) {
            logger.warning(Messages.INTERNAL_TOKEN_EXPIRED);
            throw BusinessException.builder().httpStatus(HttpCode.UNAUTHORIZED)
                .errorMessage(Messages.INTERNAL_TOKEN_EXPIRED).build();
        } catch (JwtException | IllegalArgumentException e) {
            logger.warning(Messages.INTERNAL_TOKEN_INVALID + e.getMessage());
            throw BusinessException.builder().httpStatus(HttpCode.UNAUTHORIZED)
                .errorMessage(Messages.INTERNAL_TOKEN_INVALID).build();
        }
    }

    /**
     * 从令牌中提取用户ID
     */
    public Long extractUserId(String token) {
        return getClaims(token).get("userId", Long.class);
    }

    /** 验证子图的调用方、有效期和签名用户 */
    public boolean isGraphqlGatewayToken(String token, String userId) {
        try {
            long viewer = userId == null ? -1L : Long.parseLong(userId);
            Claims claims = getClaims(token);
            return claims.getExpiration() != null
                && "internal".equals(claims.get("tokenType", String.class))
                && "graphql-gateway".equals(claims.get("serviceName", String.class))
                && Long.valueOf(viewer > 0 ? viewer : -1L).equals(claims.get("userId", Long.class));
        } catch (JwtException | IllegalArgumentException e) {
            return false;
        }
    }

    /**
     * 获取令牌剩余有效期（毫秒）
     */
    public long getRemainingTime(String token) {
        Date expiration = getClaims(token).getExpiration();
        return expiration.getTime() - System.currentTimeMillis();
    }
    /**
     * 私有方法：解析令牌获取Claims
     */
    private Claims getClaims(String token) {
        return Jwts
            .parserBuilder()
            .setSigningKey(key)
            .build()
            .parseClaimsJws(token)
            .getBody();
    }
}
