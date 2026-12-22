package com.hcsy.spring.common.utils;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 统一响应结果封装（泛型版本）
 */
@Data
@NoArgsConstructor
@AllArgsConstructor
@Schema(description = "统一响应")
public class Result<T> {
    @Schema(description = "响应码", requiredMode = Schema.RequiredMode.REQUIRED)
    private Integer code;

    @Schema(description = "响应信息", requiredMode = Schema.RequiredMode.REQUIRED)
    private String msg;

    @Schema(description = "返回数据")
    private T data;

    // 增删改 成功响应
    /** 构建不含数据的成功响应 */
    public static <T> Result<T> success() {
        return new Result<>(HttpCode.OK, Defaults.METRIC_STATUS_SUCCESS, null);
    }

    // 查询 成功响应
    /** 构建包含数据的成功响应 */
    public static <T> Result<T> success(T data) {
        return new Result<>(HttpCode.OK, Defaults.METRIC_STATUS_SUCCESS, data);
    }

    // 失败响应（默认500）
    /** 根据错误消息构建失败响应 */
    public static <T> Result<T> error(String msg) {
        return new Result<>(HttpCode.INTERNAL_SERVER_ERROR, msg, null);
    }

    // 失败响应（指定HTTP状态码）
    /** 根据状态码和错误消息构建失败响应 */
    public static <T> Result<T> error(int code, String msg) {
        return new Result<>(code, msg, null);
    }
}
