package com.hcsy.spring.entity.vo;

import java.util.List;

import io.swagger.v3.oas.annotations.media.Schema;

/** 当前账号的绑定列表与各平台解绑状态 */
public record AuthorizationListVO(
    @Schema(description = "第三方绑定列表") List<AuthorizationVO> authorizations,
    @Schema(description = "各平台是否可以解绑") CanUnbind canUnbind) {

    /** 各平台对应的解绑权限 */
    public record CanUnbind(
        @Schema(description = "能否解绑 GitHub") boolean github,
        @Schema(description = "能否解绑 Google") boolean google,
        @Schema(description = "能否解绑微信小程序") boolean wechatMiniprogram) {
    }
}
