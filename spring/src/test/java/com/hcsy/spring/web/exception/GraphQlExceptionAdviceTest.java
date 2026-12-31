package com.hcsy.spring.web.exception;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.util.Map;

import org.junit.jupiter.api.Test;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;

import graphql.Scalars;
import graphql.execution.ExecutionStepInfo;
import graphql.language.Field;
import graphql.schema.DataFetchingEnvironment;

class GraphQlExceptionAdviceTest {
    @Test
    void preservesBusinessErrorIdentifier() {
        var advice = new GraphQlExceptionAdvice();
        var error = new BusinessException(429, "TOO_MANY_REQUESTS", "请求过于频繁，请稍后再试");

        var environment = environmentFor("article");
        var result = advice.resolve(error, environment);

        assertThat(result.getExtensions()).containsAllEntriesOf(Map.of(
            "code", "BUSINESS_ERROR", "errorId", "TOO_MANY_REQUESTS",
            "httpStatus", 429, "msg", "请求过于频繁，请稍后再试", "service", "spring"));
    }

    @Test
    void masksServerBusinessErrorMessage() {
        var advice = new GraphQlExceptionAdvice();
        var error = new BusinessException(500, "DB_FAILED", "database connection details");

        var result = advice.resolve(error, environmentFor("article"));

        assertThat(result.getMessage()).isEqualTo(Messages.INTERNAL_SERVER_ERROR_DESCRIPTION);
        assertThat(result.getExtensions()).containsAllEntriesOf(Map.of(
            "code", "BUSINESS_ERROR", "errorId", "DB_FAILED",
            "httpStatus", 500, "msg", Messages.INTERNAL_SERVER_ERROR_DESCRIPTION, "service", "spring"));
    }

    @Test
    void masksUnexpectedExceptionAsInternalServerError() {
        var advice = new GraphQlExceptionAdvice();
        var error = new IllegalStateException("sensitive stack detail");

        var result = advice.resolveUnexpected(error, environmentFor("article"));

        assertThat(result.getMessage()).isEqualTo(Messages.INTERNAL_SERVER_ERROR_DESCRIPTION);
        assertThat(result.getExtensions()).containsAllEntriesOf(Map.of(
            "code", "INTERNAL_SERVER_ERROR", "errorId", "INTERNAL_SERVER_ERROR",
            "httpStatus", 500, "msg", Messages.INTERNAL_SERVER_ERROR_DESCRIPTION, "service", "spring"));
    }

    private DataFetchingEnvironment environmentFor(String fieldName) {
        var environment = mock(DataFetchingEnvironment.class);
        when(environment.getField()).thenReturn(Field.newField(fieldName).build());
        when(environment.getExecutionStepInfo())
            .thenReturn(ExecutionStepInfo.newExecutionStepInfo()
                .type(Scalars.GraphQLString).build());
        return environment;
    }
}
