package com.hcsy.spring.rpc.server;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.ConstraintViolation;
import jakarta.validation.Validator;
import reactor.core.publisher.Mono;

/**
 * 单次 gRPC 业务适配上下文，封装请求参数、body JsonNode、身份信息与参数转换和 DTO 校验工具
 */
public class GrpcRequestContext {

    private static final DateTimeFormatter SPACE_DATE_TIME = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    private final Map<String, Object> params;
    private final JsonNode bodyNode;
    private final GrpcIdentity identity;
    private final ObjectMapper objectMapper;
    private final Validator validator;

    /** 构造单次 RPC 业务适配上下文 */
    public GrpcRequestContext(Map<String, Object> params, JsonNode bodyNode, GrpcIdentity identity,
        ObjectMapper objectMapper, Validator validator) {
        this.params = params == null ? Map.of() : params;
        this.bodyNode = bodyNode;
        this.identity = identity;
        this.objectMapper = objectMapper;
        this.validator = validator;
    }

    /** 返回鉴权身份 */
    public GrpcIdentity identity() {
        return identity;
    }

    /** 读取必填正整数 Long ID 参数，兼容下划线与驼峰键名，缺失或 proto3 默认 0 均抛 400 */
    public long requireLong(String... keys) {
        Object value = findParam(keys);
        if (value == null) {
            throw new BusinessException(HttpCode.BAD_REQUEST,
                Messages.GRPC_REQUIRED_PARAMETER_MISSING_PREFIX + keys[0]);
        }
        long parsed = toLong(value, keys[0]);
        if (parsed <= 0) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.GRPC_ID_PARAMETER_INVALID_PREFIX + keys[0]);
        }
        return parsed;
    }

    /** 读取带默认值的 Long 参数，兼容下划线与驼峰键名 */
    public long paramLong(long defaultValue, String... keys) {
        Object value = findParam(keys);
        return value == null ? defaultValue : toLong(value, keys[0]);
    }

    /** 读取带默认值的 int 参数，兼容下划线与驼峰键名 */
    public int paramInt(int defaultValue, String... keys) {
        long value = paramLong(defaultValue, keys);
        if (value < Integer.MIN_VALUE || value > Integer.MAX_VALUE) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.GRPC_PARAMETER_OUT_OF_RANGE_PREFIX + keys[0]);
        }
        return (int) value;
    }

    /** 读取可选字符串参数，缺失时返回默认值 */
    public String paramString(String defaultValue, String... keys) {
        Object value = findParam(keys);
        return value == null ? defaultValue : value.toString();
    }

    /** 读取必填非空字符串参数，缺失或空白时抛 400 */
    public String requiredString(String... keys) {
        String value = paramString(null, keys);
        if (value == null || value.isBlank()) {
            throw new BusinessException(HttpCode.BAD_REQUEST,
                Messages.GRPC_REQUIRED_PARAMETER_MISSING_PREFIX + keys[0]);
        }
        return value;
    }

    /** 读取日期时间参数，兼容 ISO 格式与 yyyy-MM-dd HH:mm:ss 格式 */
    public LocalDateTime paramDateTime(LocalDateTime defaultValue, String... keys) {
        String value = paramString(null, keys);
        if (value == null || value.isBlank()) {
            return defaultValue;
        }
        try {
            return LocalDateTime.parse(value);
        } catch (DateTimeParseException ignored) {
            try {
                return LocalDateTime.parse(value, SPACE_DATE_TIME);
            } catch (DateTimeParseException error) {
                throw new BusinessException(HttpCode.BAD_REQUEST, Messages.GRPC_DATETIME_INVALID_PREFIX + keys[0],
                    error);
            }
        }
    }

    /** 读取日期参数，兼容 yyyy-MM-dd 以及日期时间字符串 */
    public LocalDate paramDate(LocalDate defaultValue, String... keys) {
        String value = paramString(null, keys);
        if (value == null || value.isBlank()) {
            return defaultValue;
        }
        try {
            return LocalDate.parse(value);
        } catch (DateTimeParseException ignored) {
            try {
                return LocalDateTime.parse(value).toLocalDate();
            } catch (DateTimeParseException error) {
                throw new BusinessException(HttpCode.BAD_REQUEST, Messages.GRPC_DATE_INVALID_PREFIX + keys[0], error);
            }
        }
    }

    /** 将请求 body 消息对应的 JsonNode 反序列化到指定类型 */
    public <T> T body(Class<T> type) {
        if (bodyNode == null || bodyNode.isNull()) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.REQUEST_BODY_INVALID);
        }
        try {
            T value = objectMapper.treeToValue(bodyNode, type);
            if (value == null) {
                throw new BusinessException(HttpCode.BAD_REQUEST, Messages.REQUEST_BODY_INVALID);
            }
            return value;
        } catch (JsonProcessingException | IllegalArgumentException error) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.REQUEST_BODY_INVALID, error);
        }
    }

    /** 反序列化请求 body 并使用 jakarta Validator 执行字段约束校验 */
    public <T> T validatedBody(Class<T> type) {
        T value = body(type);
        if (validator == null) {
            return value;
        }
        Set<ConstraintViolation<T>> violations = validator.validate(value);
        if (!violations.isEmpty()) {
            String message = violations.stream()
                .map(ConstraintViolation::getMessage)
                .filter(text -> text != null && !text.isBlank())
                .findFirst()
                .orElse(Messages.REQUEST_BODY_INVALID);
            throw new BusinessException(HttpCode.BAD_REQUEST, message);
        }
        return value;
    }

    /** 读取必填日期时间参数，缺失时抛 400 */
    public LocalDateTime requireDateTime(String... keys) {
        LocalDateTime value = paramDateTime(null, keys);
        if (value == null) {
            throw new BusinessException(HttpCode.BAD_REQUEST,
                Messages.GRPC_REQUIRED_PARAMETER_MISSING_PREFIX + keys[0]);
        }
        return value;
    }

    /** 读取必填日期参数，缺失时抛 400 */
    public LocalDate requireDate(String... keys) {
        LocalDate value = paramDate(null, keys);
        if (value == null) {
            throw new BusinessException(HttpCode.BAD_REQUEST,
                Messages.GRPC_REQUIRED_PARAMETER_MISSING_PREFIX + keys[0]);
        }
        return value;
    }

    /** 将 Controller 返回的 Mono<Result<T>> 转换为业务 data 字段 JsonNode Mono */
    public <T> Mono<JsonNode> data(Mono<Result<T>> mono) {
        return GrpcResults.toDataNode(mono, objectMapper);
    }

    /** 按给定键名顺序查找首个非空参数值 */
    private Object findParam(String... keys) {
        for (String key : keys) {
            List<String> candidates = List.copyOf(variants(key));
            for (String candidate : candidates) {
                Object value = params.get(candidate);
                if (value != null) {
                    return value;
                }
            }
        }
        return null;
    }

    /** 生成参数的原始、下划线与驼峰键名候选集合 */
    private Set<String> variants(String key) {
        Set<String> names = new LinkedHashSet<>();
        names.add(key);
        if (key.indexOf('_') >= 0) {
            StringBuilder camel = new StringBuilder();
            boolean upperNext = false;
            for (int index = 0; index < key.length(); index++) {
                char ch = key.charAt(index);
                if (ch == '_') {
                    upperNext = true;
                } else if (upperNext) {
                    camel.append(Character.toUpperCase(ch));
                    upperNext = false;
                } else {
                    camel.append(ch);
                }
            }
            names.add(camel.toString());
        } else {
            StringBuilder snake = new StringBuilder();
            for (int index = 0; index < key.length(); index++) {
                char ch = key.charAt(index);
                if (Character.isUpperCase(ch)) {
                    snake.append('_').append(Character.toLowerCase(ch));
                } else {
                    snake.append(ch);
                }
            }
            names.add(snake.toString());
        }
        return names;
    }

    /** 将数值或字符串参数值转换为 long，失败抛 400 */
    private long toLong(Object value, String key) {
        if (value instanceof Number number) {
            return number.longValue();
        }
        try {
            return Long.parseLong(value.toString().trim());
        } catch (NumberFormatException error) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.GRPC_NUMBER_INVALID_PREFIX + key, error);
        }
    }
}
