package com.hcsy.spring.entity.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

/** 第三方返回的身份资料，由内部服务提交 */
public record OAuthIdentityDTO(
    @Schema(description = "第三方身份 ID") @NotBlank @Size(max = 255) String providerUserId,
    @Schema(description = "第三方登录名") @Size(max = 255) String providerLogin,
    @Schema(description = "第三方展示名") @Size(max = 255) String providerName,
    @Schema(description = "第三方主页") @Size(max = 512) String providerUrl,
    @Schema(description = "第三方头像") @Size(max = 512) String avatarUrl,
    @Schema(description = "第三方邮箱") @Size(max = 255) String email,
    @Schema(description = "第三方扩展资料 JSON") String providerData) {
}
