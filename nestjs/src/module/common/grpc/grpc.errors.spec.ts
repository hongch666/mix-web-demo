import * as grpc from "@grpc/grpc-js";
import { HttpCode, Messages } from "src/common/constants";
import {
  GrpcNoAvailableTargetError,
  grpcCodeName,
  grpcCodeToHttpStatus,
  httpStatusToGrpcCode,
  parseGrpcError,
} from "./grpc.errors";

describe("grpc.errors 状态码映射与错误解析", () => {
  it("httpStatusToGrpcCode 覆盖全部映射与默认 INTERNAL", () => {
    expect(httpStatusToGrpcCode(HttpCode.BAD_REQUEST)).toBe(
      grpc.status.INVALID_ARGUMENT,
    );
    expect(httpStatusToGrpcCode(HttpCode.UNAUTHORIZED)).toBe(
      grpc.status.UNAUTHENTICATED,
    );
    expect(httpStatusToGrpcCode(HttpCode.FORBIDDEN)).toBe(
      grpc.status.PERMISSION_DENIED,
    );
    expect(httpStatusToGrpcCode(HttpCode.NOT_FOUND)).toBe(
      grpc.status.NOT_FOUND,
    );
    expect(httpStatusToGrpcCode(HttpCode.CONFLICT)).toBe(
      grpc.status.ALREADY_EXISTS,
    );
    expect(httpStatusToGrpcCode(HttpCode.UNPROCESSABLE_ENTITY)).toBe(
      grpc.status.FAILED_PRECONDITION,
    );
    expect(httpStatusToGrpcCode(429)).toBe(grpc.status.RESOURCE_EXHAUSTED);
    expect(httpStatusToGrpcCode(HttpCode.SERVICE_UNAVAILABLE)).toBe(
      grpc.status.UNAVAILABLE,
    );
    expect(httpStatusToGrpcCode(500)).toBe(grpc.status.INTERNAL);
  });

  it("grpcCodeToHttpStatus 覆盖全部映射与默认 BAD_GATEWAY", () => {
    expect(grpcCodeToHttpStatus(grpc.status.INVALID_ARGUMENT)).toBe(
      HttpCode.BAD_REQUEST,
    );
    expect(grpcCodeToHttpStatus(grpc.status.UNAUTHENTICATED)).toBe(
      HttpCode.UNAUTHORIZED,
    );
    expect(grpcCodeToHttpStatus(grpc.status.PERMISSION_DENIED)).toBe(
      HttpCode.FORBIDDEN,
    );
    expect(grpcCodeToHttpStatus(grpc.status.NOT_FOUND)).toBe(
      HttpCode.NOT_FOUND,
    );
    expect(grpcCodeToHttpStatus(grpc.status.ALREADY_EXISTS)).toBe(
      HttpCode.CONFLICT,
    );
    expect(grpcCodeToHttpStatus(grpc.status.FAILED_PRECONDITION)).toBe(
      HttpCode.UNPROCESSABLE_ENTITY,
    );
    expect(grpcCodeToHttpStatus(grpc.status.RESOURCE_EXHAUSTED)).toBe(429);
    expect(grpcCodeToHttpStatus(grpc.status.UNAVAILABLE)).toBe(
      HttpCode.SERVICE_UNAVAILABLE,
    );
    expect(grpcCodeToHttpStatus(grpc.status.DEADLINE_EXCEEDED)).toBe(
      HttpCode.GATEWAY_TIMEOUT,
    );
    expect(grpcCodeToHttpStatus(grpc.status.INTERNAL)).toBe(
      HttpCode.BAD_GATEWAY,
    );
  });

  it("grpcCodeName 对已知码返回枚举名、未知码返回数字字符串", () => {
    expect(grpcCodeName(grpc.status.OK)).toBe("OK");
    expect(grpcCodeName(grpc.status.UNAVAILABLE)).toBe("UNAVAILABLE");
    expect(grpcCodeName(987654)).toBe("987654");
  });

  it("GrpcNoAvailableTargetError 保留自定义名称与消息", () => {
    const err = new GrpcNoAvailableTargetError("no target");
    expect(err).toBeInstanceOf(Error);
    expect(err.name).toBe("GrpcNoAvailableTargetError");
    expect(err.message).toBe("no target");
  });

  it("parseGrpcError 解析 [status] 业务前缀消息并标记 isBusinessError", () => {
    const parsed = parseGrpcError(
      { code: grpc.status.NOT_FOUND, details: "[404] 文章不存在" },
      grpc.status.INTERNAL,
      "安全文案",
    );
    expect(parsed).toEqual({
      code: grpc.status.NOT_FOUND,
      httpStatus: 404,
      message: "文章不存在",
      details: "[404] 文章不存在",
      isBusinessError: true,
    });
  });

  it("parseGrpcError 对非业务传输错误使用安全文案但保留原始 details", () => {
    const parsed = parseGrpcError(
      {
        code: grpc.status.UNAVAILABLE,
        details: "14 UNAVAILABLE: connect ECONNREFUSED 10.1.2.3:18081",
      },
      grpc.status.INTERNAL,
      Messages.SERVICE_CALL_FAILED_RETRY_LATER("spring"),
    );
    expect(parsed.isBusinessError).toBe(false);
    expect(parsed.message).toBe("调用 spring 失败，请稍后重试");
    expect(parsed.message).not.toContain("10.1.2.3");
    expect(parsed.message).not.toContain("ECONNREFUSED");
    expect(parsed.details).toContain("ECONNREFUSED");
    expect(parsed.httpStatus).toBe(HttpCode.SERVICE_UNAVAILABLE);
  });

  it("parseGrpcError 覆盖无 details、字符串 error、空 error 与剥离 code 前缀分支", () => {
    const fromMsg = parseGrpcError(
      new Error("4 DEADLINE_EXCEEDED: deadline exceeded"),
    );
    expect(fromMsg.message).toBe("deadline exceeded");
    expect(fromMsg.httpStatus).toBe(HttpCode.BAD_GATEWAY);

    const withCode = parseGrpcError({
      code: grpc.status.DEADLINE_EXCEEDED,
      message: "4 DEADLINE_EXCEEDED: deadline exceeded",
    });
    expect(withCode.httpStatus).toBe(HttpCode.GATEWAY_TIMEOUT);

    const fromString = parseGrpcError("plain string failure");
    expect(fromString.message).toBe("plain string failure");
    expect(fromString.code).toBe(grpc.status.INTERNAL);

    const empty = parseGrpcError(null);
    expect(empty.message).toBe(Messages.UNKNOWN_ERROR);
    expect(empty.details).toBe(Messages.UNKNOWN_ERROR);

    const emptyDetails = parseGrpcError({ details: "" });
    expect(emptyDetails.details).toBe(Messages.UNKNOWN_ERROR);
  });
});
