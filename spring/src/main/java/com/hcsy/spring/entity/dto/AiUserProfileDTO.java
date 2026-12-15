package com.hcsy.spring.entity.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.Size;

/** AI 用户可编辑资料 */
public record AiUserProfileDTO(
    @Schema(description = "AI 用户名，新建时必填") @Size(max = 50) String name,
    @Schema(description = "邮箱") @Email @Size(max = 255) String email,
    @Schema(description = "头像") @Size(max = 255) String img,
    @Schema(description = "签名") @Size(max = 255) String signature) {
}
