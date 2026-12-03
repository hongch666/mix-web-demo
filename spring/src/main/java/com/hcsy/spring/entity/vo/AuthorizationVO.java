package com.hcsy.spring.entity.vo;

import java.time.LocalDateTime;

import io.swagger.v3.oas.annotations.media.Schema;

/** 当前用户可见的第三方绑定资料 */
public record AuthorizationVO(
    @Schema(description = "第三方平台") String provider,
    @Schema(description = "第三方登录名") String providerLogin,
    @Schema(description = "第三方主页") String providerUrl,
    @Schema(description = "绑定时间") LocalDateTime boundAt) {
}
