package com.hcsy.spring.web.exception;

import java.util.LinkedHashMap;
import java.util.Map;

import org.springframework.graphql.data.method.annotation.GraphQlExceptionHandler;
import org.springframework.web.bind.annotation.ControllerAdvice;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;

import graphql.GraphQLError;
import graphql.GraphqlErrorBuilder;
import graphql.schema.DataFetchingEnvironment;
import io.opentelemetry.api.trace.Span;
import lombok.extern.slf4j.Slf4j;

/** 映射业务异常并脱敏系统异常，保留失败字段的 GraphQL 路径 */
@Slf4j
@ControllerAdvice(basePackages = "com.hcsy.spring.web.graphql")
public class GraphQlExceptionAdvice {
    @GraphQlExceptionHandler
    public GraphQLError resolve(BusinessException error, DataFetchingEnvironment environment) {
        if (error.getHttpStatus() >= 500) {
            log.error(Messages.GRAPHQL_FIELD_EXECUTION_FAILED, environment.getExecutionStepInfo().getPath(), error);
        }
        return buildError(environment, error.getHttpStatus(), error.getHttpStatus() >= 500
            ? Messages.INTERNAL_SERVER_ERROR_DESCRIPTION
            : error.getErrorMessage(), "BUSINESS_ERROR", error.getErrorCode());
    }

    @GraphQlExceptionHandler
    public GraphQLError resolveUnexpected(Exception error, DataFetchingEnvironment environment) {
        log.error(Messages.GRAPHQL_FIELD_EXECUTION_FAILED, environment.getExecutionStepInfo().getPath(), error);
        return buildError(environment, 500, Messages.INTERNAL_SERVER_ERROR_DESCRIPTION,
            "INTERNAL_SERVER_ERROR", "INTERNAL_SERVER_ERROR");
    }

    private GraphQLError buildError(DataFetchingEnvironment environment, int status, String message, String code,
        String errorId) {
        Map<String, Object> extensions = new LinkedHashMap<>(Map.of(
            "code", code, "httpStatus", status, "msg", message, "errorId", errorId, "service", "spring"));
        var context = Span.current().getSpanContext();
        if (context.isValid()) {
            extensions.put("traceId", context.getTraceId());
        }
        return GraphqlErrorBuilder.newError(environment).message(message).extensions(extensions).build();
    }
}
