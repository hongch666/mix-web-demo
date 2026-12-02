package com.hcsy.spring.entity.dto;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Messages;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/** 通过短信验证码重置密码的请求 */
@Data
@AllArgsConstructor
@NoArgsConstructor
@Schema(description = "手机号重置密码请求")
public class SmsResetPasswordDTO {
    @Schema(description = "已绑定的手机号")
    @NotBlank(message = Messages.PHONE_NOT_EMPTY)
    @Pattern(regexp = Defaults.PHONE_PATTERN, message = Messages.PHONE)
    private String phone;

    @Schema(description = "短信验证码")
    @NotBlank(message = "验证码不能为空")
    @Pattern(regexp = "^[0-9]{6}$", message = "短信验证码必须为6位数字")
    private String verificationCode;

    @Schema(description = "新密码，前端SHA256摘要（64位十六进制）")
    @NotBlank(message = "新密码不能为空")
    @Pattern(regexp = "^[a-fA-F0-9]{64}$", message = "密码必须为64位SHA256摘要")
    private String newPassword;
}
