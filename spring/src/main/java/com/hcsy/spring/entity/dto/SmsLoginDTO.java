package com.hcsy.spring.entity.dto;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Messages;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 手机号验证码登录请求，携带登录手机号、短信验证码及图形验证码信息
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
@Schema(description = "手机号验证码登录请求")
public class SmsLoginDTO {
    @Schema(description = "登录手机号")
    @NotBlank(message = Messages.PHONE_NOT_EMPTY)
    @Pattern(regexp = Defaults.PHONE_PATTERN, message = Messages.PHONE)
    private String phone;

    @Schema(description = "短信验证码")
    @NotBlank(message = "验证码不能为空")
    @Size(min = 6, max = 6, message = "验证码长度必须为6个字符")
    private String verificationCode;

    @Schema(description = "图形验证码ID")
    @NotBlank(message = "图形验证码ID不能为空")
    private String captchaId;

    @Schema(description = "图形验证码文本")
    @NotBlank(message = "图形验证码不能为空")
    @Size(min = 4, max = 4, message = "图形验证码为4位")
    private String captchaText;
}
