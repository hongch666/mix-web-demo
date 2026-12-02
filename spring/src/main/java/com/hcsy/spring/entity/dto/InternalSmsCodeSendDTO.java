package com.hcsy.spring.entity.dto;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * NestJS 内部短信发送 DTO，验证码由阿里云平台生成并回传，这里只传手机号与场景
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "内部发送验证码短信请求")
public class InternalSmsCodeSendDTO {

    /** 接收手机号 */
    @Schema(description = "接收手机号")
    private String phone;

    /** 验证码场景（login/reset/bind） */
    @Schema(description = "验证码场景，login、reset 或 bind")
    private String type;
}
