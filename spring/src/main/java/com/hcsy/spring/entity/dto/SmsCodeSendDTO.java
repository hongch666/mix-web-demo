package com.hcsy.spring.entity.dto;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Messages;

import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 发送手机验证码请求，携带接收手机号及 login、reset 或 bind 使用场景
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
@Schema(description = "发送手机验证码请求")
public class SmsCodeSendDTO {
    @Schema(description = "接收短信的手机号")
    @NotBlank(message = Messages.PHONE_NOT_EMPTY)
    @Pattern(regexp = Defaults.PHONE_PATTERN, message = Messages.PHONE)
    private String phone;

    @Schema(description = "验证码场景，login、reset 或 bind")
    @NotBlank(message = Messages.VERIFY_CODE_TYPE_NOT_EMPTY)
    @Pattern(regexp = "^(login|reset|bind)$", message = Messages.SMS_VERIFY_CODE_UNSUPPORT)
    private String type;
}
