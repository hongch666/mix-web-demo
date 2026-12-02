package com.hcsy.spring.entity.dto;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Messages;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import lombok.Data;

/** 绑定手机号请求 */
@Data
@Schema(description = "绑定手机号请求")
public class BindPhoneDTO {
    @Schema(description = "待绑定的手机号")
    @NotBlank
    @Pattern(regexp = Defaults.PHONE_PATTERN, message = Messages.PHONE)
    private String phone;

    @Schema(description = "绑定用途的验证码")
    @NotBlank
    @Pattern(regexp = "^[0-9]{6}$", message = "验证码必须为6位数字")
    private String verificationCode;
}
