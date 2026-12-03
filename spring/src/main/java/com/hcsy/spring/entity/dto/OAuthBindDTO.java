package com.hcsy.spring.entity.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Positive;

/** OAuth 回调提交本站用户及本次授权所确认的身份 */
public record OAuthBindDTO(
    @Schema(description = "本站用户 ID") @NotNull @Positive Long userId,
    @Schema(description = "已确认的第三方身份") @NotNull @Valid OAuthIdentityDTO identity) {
}
