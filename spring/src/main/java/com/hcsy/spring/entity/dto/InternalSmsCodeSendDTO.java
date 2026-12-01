package com.hcsy.spring.entity.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * NestJS 内部短信发送 DTO
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "内部发送验证码短信请求")
public class InternalSmsCodeSendDTO {

    /** 接收手机号 */
    @Schema(description = "接收手机号")
    private String phone;

    /** 验证码，传给阿里云作为自定义 Code */
    @Schema(description = "验证码")
    private String code;

    /** 验证码场景（login/reset） */
    @Schema(description = "验证码场景，login 或 reset")
    private String type;

    /** 过期时间（分钟），默认 5 */
    @Schema(description = "验证码过期时间，单位分钟")
    private Integer expireMinutes;
}
