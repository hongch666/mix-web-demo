package com.hcsy.spring.rpc;

import java.util.concurrent.CompletionException;
import java.util.concurrent.ExecutionException;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.springframework.web.server.ServerWebInputException;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;

import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import jakarta.validation.ConstraintViolationException;

/**
 * 统一维护 HTTP 状态码、gRPC 状态码与 [status] 详情格式之间的映射
 */
public final class GrpcStatusMapper {

    private static final Pattern DETAIL_PATTERN = Pattern.compile("^\\[(\\d{3})\\]\\s*(.*)$", Pattern.DOTALL);

    /** 禁止实例化工具类 */
    private GrpcStatusMapper() {
    }

    /**
     * 按 HTTP 状态码与业务消息构造带 [status] 前缀详情的 StatusRuntimeException
     */
    public static StatusRuntimeException fromHttpStatus(int httpStatus, String message) {
        String safeMessage = message == null || message.isBlank() ? Messages.SYSTEM_EXCEPTION_BACK : message;
        Status status = statusForHttp(httpStatus);
        return new StatusRuntimeException(status.withDescription("[" + httpStatus + "] " + safeMessage));
    }

    /**
     * 将业务或框架异常映射为 StatusRuntimeException，未预期异常统一映射 INTERNAL
     */
    public static StatusRuntimeException fromThrowable(Throwable error) {
        Throwable cause = unwrap(error);
        if (cause instanceof StatusRuntimeException statusError) {
            return statusError;
        }
        if (cause instanceof BusinessException businessError) {
            return fromHttpStatus(businessError.getHttpStatus(), businessError.getErrorMessage());
        }
        if (cause instanceof ConstraintViolationException constraintError) {
            String message = constraintError.getConstraintViolations().stream()
                .map(violation -> violation.getMessage())
                .filter(text -> text != null && !text.isBlank())
                .findFirst()
                .orElse(Messages.REQUEST_BODY_INVALID);
            return fromHttpStatus(HttpCode.BAD_REQUEST, message);
        }
        if (cause instanceof ServerWebInputException inputError) {
            String reason = inputError.getReason() == null ? Messages.REQUEST_BODY_INVALID : inputError.getReason();
            return fromHttpStatus(inputError.getStatusCode().value(), reason);
        }
        String message = cause.getMessage();
        return new StatusRuntimeException(Status.INTERNAL.withDescription(
            "[" + HttpCode.INTERNAL_SERVER_ERROR + "] "
                + (message == null || message.isBlank() ? Messages.SYSTEM_EXCEPTION_BACK : message)));
    }

    /**
     * 从客户端收到的 gRPC 错误解析原 HTTP 状态码（优先详情 [status] 前缀）
     */
    public static int toHttpStatus(StatusRuntimeException error) {
        Integer embedded = embeddedStatus(error.getStatus().getDescription());
        if (embedded != null) {
            return embedded;
        }
        Status.Code code = error.getStatus().getCode();
        return switch (code) {
            case INVALID_ARGUMENT -> HttpCode.BAD_REQUEST;
            case UNAUTHENTICATED -> HttpCode.UNAUTHORIZED;
            case PERMISSION_DENIED -> HttpCode.FORBIDDEN;
            case NOT_FOUND -> HttpCode.NOT_FOUND;
            case ALREADY_EXISTS -> HttpCode.CONFLICT;
            case FAILED_PRECONDITION -> HttpCode.UNPROCESSABLE_ENTITY;
            case RESOURCE_EXHAUSTED -> 429;
            case UNAVAILABLE, DEADLINE_EXCEEDED -> HttpCode.SERVICE_UNAVAILABLE;
            default -> HttpCode.INTERNAL_SERVER_ERROR;
        };
    }

    /**
     * 从客户端收到的 gRPC 错误提取去掉 [status] 前缀后的业务消息
     */
    public static String extractMessage(StatusRuntimeException error) {
        String description = error.getStatus().getDescription();
        if (description != null) {
            Matcher matcher = DETAIL_PATTERN.matcher(description);
            if (matcher.matches()) {
                return matcher.group(2);
            }
            if (!description.isBlank()) {
                return description;
            }
        }
        String message = error.getMessage();
        return message == null || message.isBlank() ? Messages.SYSTEM_EXCEPTION_BACK : message;
    }

    /**
     * HTTP 状态码映射到契约约定的 gRPC 状态码（业务 502 映射 INTERNAL 避免无意义回退）
     */
    public static Status statusForHttp(int httpStatus) {
        return switch (httpStatus) {
            case HttpCode.BAD_REQUEST -> Status.INVALID_ARGUMENT;
            case HttpCode.UNAUTHORIZED -> Status.UNAUTHENTICATED;
            case HttpCode.FORBIDDEN -> Status.PERMISSION_DENIED;
            case HttpCode.NOT_FOUND -> Status.NOT_FOUND;
            case HttpCode.CONFLICT -> Status.ALREADY_EXISTS;
            case HttpCode.UNPROCESSABLE_ENTITY -> Status.FAILED_PRECONDITION;
            case 429 -> Status.RESOURCE_EXHAUSTED;
            case HttpCode.SERVICE_UNAVAILABLE -> Status.UNAVAILABLE;
            default -> Status.INTERNAL;
        };
    }

    /** 从 [status] 前缀详情中解析内嵌 HTTP 状态码 */
    private static Integer embeddedStatus(String description) {
        if (description == null) {
            return null;
        }
        Matcher matcher = DETAIL_PATTERN.matcher(description);
        if (matcher.matches()) {
            return Integer.parseInt(matcher.group(1));
        }
        return null;
    }

    /** 解开 CompletionException 与 ExecutionException 包装 */
    private static Throwable unwrap(Throwable error) {
        Throwable current = error;
        while ((current instanceof CompletionException || current instanceof ExecutionException)
            && current.getCause() != null) {
            current = current.getCause();
        }
        return current;
    }
}
