package com.hcsy.spring.rpc;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.util.Set;
import java.util.concurrent.CompletionException;
import java.util.concurrent.ExecutionException;

import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ServerWebInputException;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;

import io.grpc.Status;
import io.grpc.StatusRuntimeException;
import jakarta.validation.ConstraintViolation;
import jakarta.validation.ConstraintViolationException;

class GrpcStatusMapperTest {

    @Test
    void mapsHttpStatusCodesToExpectedGrpcStatusesAndDetails() {
        assertThat(GrpcStatusMapper.fromHttpStatus(400, "bad").getStatus().getCode())
            .isEqualTo(Status.Code.INVALID_ARGUMENT);
        assertThat(GrpcStatusMapper.fromHttpStatus(401, "unauth").getStatus().getCode())
            .isEqualTo(Status.Code.UNAUTHENTICATED);
        assertThat(GrpcStatusMapper.fromHttpStatus(403, "forbid").getStatus().getCode())
            .isEqualTo(Status.Code.PERMISSION_DENIED);
        assertThat(GrpcStatusMapper.fromHttpStatus(404, "missing").getStatus().getCode())
            .isEqualTo(Status.Code.NOT_FOUND);
        assertThat(GrpcStatusMapper.fromHttpStatus(409, "conflict").getStatus().getCode())
            .isEqualTo(Status.Code.ALREADY_EXISTS);
        assertThat(GrpcStatusMapper.fromHttpStatus(422, "semantic").getStatus().getCode())
            .isEqualTo(Status.Code.FAILED_PRECONDITION);
        assertThat(GrpcStatusMapper.fromHttpStatus(429, "limit").getStatus().getCode())
            .isEqualTo(Status.Code.RESOURCE_EXHAUSTED);
        assertThat(GrpcStatusMapper.fromHttpStatus(502, "bad gateway").getStatus().getCode())
            .isEqualTo(Status.Code.INTERNAL);
        assertThat(GrpcStatusMapper.fromHttpStatus(503, "down").getStatus().getCode())
            .isEqualTo(Status.Code.UNAVAILABLE);

        StatusRuntimeException conflict = GrpcStatusMapper.fromHttpStatus(409, "冲突");
        assertThat(conflict.getStatus().getDescription()).isEqualTo("[409] 冲突");
        assertThat(GrpcStatusMapper.fromHttpStatus(400, null).getStatus().getDescription())
            .isEqualTo("[400] " + Messages.SYSTEM_EXCEPTION_BACK);
        assertThat(GrpcStatusMapper.fromHttpStatus(400, "   ").getStatus().getDescription())
            .isEqualTo("[400] " + Messages.SYSTEM_EXCEPTION_BACK);
    }

    @Test
    void mapsBusinessAndUnexpectedThrowables() {
        assertThat(GrpcStatusMapper.fromThrowable(new BusinessException(404, "not found"))
            .getStatus().getDescription()).isEqualTo("[404] not found");
        assertThat(GrpcStatusMapper.fromThrowable(new IllegalStateException("boom")).getStatus().getCode())
            .isEqualTo(Status.Code.INTERNAL);
        StatusRuntimeException emptyMsg = GrpcStatusMapper.fromHttpStatus(400, "");
        assertThat(emptyMsg.getStatus().getDescription()).isEqualTo("[400] " + Messages.SYSTEM_EXCEPTION_BACK);
    }

    @Test
    void mapsValidationInputAndWrappedExceptionsWithFallbackMessages() {
        StatusRuntimeException passthrough = new StatusRuntimeException(Status.ABORTED);
        assertThat(GrpcStatusMapper.fromThrowable(passthrough)).isSameAs(passthrough);

        Throwable wrapped = new CompletionException(new ExecutionException(
            new BusinessException(409, "wrapped")));
        assertThat(GrpcStatusMapper.fromThrowable(wrapped).getStatus().getCode())
            .isEqualTo(Status.Code.ALREADY_EXISTS);

        ConstraintViolation<?> blankViolation = mock(ConstraintViolation.class);
        when(blankViolation.getMessage()).thenReturn("  ");
        ConstraintViolationException emptyViolations = new ConstraintViolationException(Set.of());
        assertThat(GrpcStatusMapper.fromThrowable(emptyViolations).getStatus().getDescription())
            .isEqualTo("[400] " + Messages.REQUEST_BODY_INVALID);
        ConstraintViolationException withViolations = new ConstraintViolationException(
            Set.of(blankViolation));
        assertThat(GrpcStatusMapper.fromThrowable(withViolations).getStatus().getDescription())
            .isEqualTo("[400] " + Messages.REQUEST_BODY_INVALID);

        ConstraintViolation<?> goodViolation = mock(ConstraintViolation.class);
        when(goodViolation.getMessage()).thenReturn("字段不合法");
        assertThat(GrpcStatusMapper.fromThrowable(new ConstraintViolationException(
            Set.of(blankViolation, goodViolation))).getStatus().getDescription())
            .isEqualTo("[400] 字段不合法");

        ServerWebInputException inputError = new ServerWebInputException("bad json");
        assertThat(GrpcStatusMapper.fromThrowable(inputError).getStatus().getCode())
            .isEqualTo(Status.Code.INVALID_ARGUMENT);
        ServerWebInputException nullReason = mock(ServerWebInputException.class);
        when(nullReason.getReason()).thenReturn(null);
        when(nullReason.getStatusCode()).thenReturn(HttpStatus.UNPROCESSABLE_ENTITY);
        assertThat(GrpcStatusMapper.fromThrowable(nullReason).getStatus().getDescription())
            .isEqualTo("[422] " + Messages.REQUEST_BODY_INVALID);

        assertThat(GrpcStatusMapper.fromThrowable(new IllegalStateException((String) null))
            .getStatus().getDescription()).contains(Messages.SYSTEM_EXCEPTION_BACK);
        assertThat(GrpcStatusMapper.fromThrowable(new IllegalStateException("  "))
            .getStatus().getDescription()).contains(Messages.SYSTEM_EXCEPTION_BACK);
    }

    @Test
    void parsesClientGrpcErrorsBackToHttpStatusAndMessage() {
        StatusRuntimeException alreadyExists = new StatusRuntimeException(
            Status.ALREADY_EXISTS.withDescription("[409] already bound"));
        assertThat(GrpcStatusMapper.toHttpStatus(alreadyExists)).isEqualTo(409);
        assertThat(GrpcStatusMapper.extractMessage(alreadyExists)).isEqualTo("already bound");

        assertThat(GrpcStatusMapper.toHttpStatus(Status.NOT_FOUND.asRuntimeException())).isEqualTo(404);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.UNAVAILABLE.asRuntimeException())).isEqualTo(503);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.DEADLINE_EXCEEDED.asRuntimeException())).isEqualTo(503);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.FAILED_PRECONDITION.asRuntimeException())).isEqualTo(422);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.INTERNAL.asRuntimeException())).isEqualTo(500);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.INVALID_ARGUMENT.asRuntimeException())).isEqualTo(400);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.UNAUTHENTICATED.asRuntimeException())).isEqualTo(401);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.PERMISSION_DENIED.asRuntimeException())).isEqualTo(403);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.RESOURCE_EXHAUSTED.asRuntimeException())).isEqualTo(429);
        assertThat(GrpcStatusMapper.toHttpStatus(Status.CANCELLED.asRuntimeException())).isEqualTo(500);

        StatusRuntimeException badDetail = Status.INTERNAL.withDescription("[abc] broken").asRuntimeException();
        assertThat(GrpcStatusMapper.toHttpStatus(badDetail)).isEqualTo(500);
        assertThat(GrpcStatusMapper.extractMessage(badDetail)).isEqualTo("[abc] broken");
        assertThat(GrpcStatusMapper.extractMessage(Status.NOT_FOUND.withDescription(" ").asRuntimeException()))
            .contains("NOT_FOUND");
        assertThat(GrpcStatusMapper.toHttpStatus(Status.NOT_FOUND.withDescription("plain-text").asRuntimeException()))
            .isEqualTo(404);
        StatusRuntimeException mockNull = mock(StatusRuntimeException.class);
        when(mockNull.getStatus()).thenReturn(Status.INTERNAL.withDescription(null));
        assertThat(GrpcStatusMapper.toHttpStatus(mockNull)).isEqualTo(500);
        assertThat(GrpcStatusMapper.extractMessage(mockNull)).isNotBlank();

        StatusRuntimeException noDescBlankMsg = mock(StatusRuntimeException.class);
        when(noDescBlankMsg.getStatus()).thenReturn(Status.INTERNAL);
        when(noDescBlankMsg.getMessage()).thenReturn(" ");
        assertThat(GrpcStatusMapper.extractMessage(noDescBlankMsg))
            .isEqualTo(Messages.SYSTEM_EXCEPTION_BACK);
    }
}
