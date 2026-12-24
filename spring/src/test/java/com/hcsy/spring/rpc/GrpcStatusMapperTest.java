package com.hcsy.spring.rpc;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;

import io.grpc.Status;
import io.grpc.StatusRuntimeException;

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
    }
}
