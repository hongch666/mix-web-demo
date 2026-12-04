package com.hcsy.spring.entity.dto;

import org.openapitools.jackson.nullable.JsonNullable;

import com.hcsy.spring.common.constants.Defaults;

import com.fasterxml.jackson.annotation.JsonIgnore;
import io.swagger.v3.oas.annotations.media.Schema;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 更新用户资料请求
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
@Schema(description = "更新用户请求")
public class UserUpdateDTO {
    @Schema(description = "用户ID")
    @NotNull(message = "id不能为空")
    @Min(value = 0, message = "id不能小于0")
    private Integer id;

    @Schema(description = "角色，admin 或 user")
    @Pattern(regexp = "admin|user", message = "角色只能是admin或user")
    private String role;

    @Schema(implementation = String.class, description = "邮箱，仅管理员可修改，不传保留原值，显式 null 置空")
    private JsonNullable<String> email = JsonNullable.undefined();

    @Schema(implementation = String.class, description = "手机号，仅管理员可修改，不传保留原值，显式 null 置空")
    private JsonNullable<String> phone = JsonNullable.undefined();

    @Schema(description = "登录密码，仅管理员可修改，前端SHA256摘要，留空表示保留原密码")
    @Pattern(regexp = "^$|^[a-fA-F0-9]{64}$", message = "密码必须为64位SHA256摘要")
    private String password;

    @Schema(description = "用户名")
    @NotBlank(message = "用户名不能为空")
    private String name;

    @Schema(description = "年龄")
    @Min(value = 0, message = "年龄不能小于0岁")
    @Max(value = 150, message = "年龄不能大于150岁")
    private Integer age;

    @Schema(description = "头像地址")
    @Size(max = 255, message = "头像链接长度不能超过255个字符")
    private String img;

    @Schema(description = "个性签名")
    @Size(max = 255, message = "个性签名长度不能超过255个字符")
    private String signature;

    /** 读取邮箱实际值供校验使用，未传时返回 null 跳过格式校验 */
    @JsonIgnore
    @Email(message = "邮箱格式不正确")
    @Size(max = 255, message = "邮箱长度不能超过255个字符")
    public String getEmailValue() {
        return email != null && email.isPresent() ? email.get() : null;
    }

    /** 读取手机号实际值供校验使用，未传时返回 null 跳过格式校验 */
    @JsonIgnore
    @Pattern(regexp = Defaults.PHONE_PATTERN, message = "手机号格式不正确")
    public String getPhoneValue() {
        return phone != null && phone.isPresent() ? phone.get() : null;
    }
}
