import * as grpc from "@grpc/grpc-js";
import { HttpCode, Messages } from "src/common/constants";

/**
 * Nacos 中找不到带合法 grpc_port 的健康实例时抛出的寻址失败错误
 */
export class GrpcNoAvailableTargetError extends Error {
  /**
   * 构造寻址失败错误
   */
  constructor(message: string) {
    super(message);
    this.name = "GrpcNoAvailableTargetError";
  }
}

/**
 * 把原 HTTP 业务状态码映射为 gRPC 状态码，未识别 5xx 统一映射 INTERNAL
 */
export function httpStatusToGrpcCode(httpStatus: number): grpc.status {
  switch (httpStatus) {
    case HttpCode.BAD_REQUEST:
      return grpc.status.INVALID_ARGUMENT;
    case HttpCode.UNAUTHORIZED:
      return grpc.status.UNAUTHENTICATED;
    case HttpCode.FORBIDDEN:
      return grpc.status.PERMISSION_DENIED;
    case HttpCode.NOT_FOUND:
      return grpc.status.NOT_FOUND;
    case HttpCode.CONFLICT:
      return grpc.status.ALREADY_EXISTS;
    case HttpCode.UNPROCESSABLE_ENTITY:
      return grpc.status.FAILED_PRECONDITION;
    case 429:
      return grpc.status.RESOURCE_EXHAUSTED;
    case HttpCode.SERVICE_UNAVAILABLE:
      return grpc.status.UNAVAILABLE;
    default:
      return grpc.status.INTERNAL;
  }
}

/**
 * 把 gRPC 状态码映射回 HTTP 状态码，供未带 [status] 前缀的错误兜底使用
 */
export function grpcCodeToHttpStatus(code: grpc.status): number {
  switch (code) {
    case grpc.status.INVALID_ARGUMENT:
      return HttpCode.BAD_REQUEST;
    case grpc.status.UNAUTHENTICATED:
      return HttpCode.UNAUTHORIZED;
    case grpc.status.PERMISSION_DENIED:
      return HttpCode.FORBIDDEN;
    case grpc.status.NOT_FOUND:
      return HttpCode.NOT_FOUND;
    case grpc.status.ALREADY_EXISTS:
      return HttpCode.CONFLICT;
    case grpc.status.FAILED_PRECONDITION:
      return HttpCode.UNPROCESSABLE_ENTITY;
    case grpc.status.RESOURCE_EXHAUSTED:
      return 429;
    case grpc.status.UNAVAILABLE:
      return HttpCode.SERVICE_UNAVAILABLE;
    case grpc.status.DEADLINE_EXCEEDED:
      return HttpCode.GATEWAY_TIMEOUT;
    default:
      return HttpCode.BAD_GATEWAY;
  }
}

/**
 * 获取 gRPC 数字状态码对应的可读枚举名称，未知状态码返回数字字符串
 */
export function grpcCodeName(code: number): string {
  const table = grpc.status as unknown as Record<number, string | undefined>;
  return table[code] ?? String(code);
}

/**
 * 解析下游 gRPC 错误中的 details（形如 "[status] msg"），业务消息原样返回，传输层错误使用对外安全文案
 * details 字段始终保留原始错误详情供服务端内部日志排查，禁止直接回传给上层 HTTP 客户端
 */
export function parseGrpcError(
  error: unknown,
  defaultCode: grpc.status = grpc.status.INTERNAL,
  safeFallbackMessage?: string,
): {
  code: grpc.status;
  httpStatus: number;
  message: string;
  details: string;
  isBusinessError: boolean;
} {
  const obj = (error ?? {}) as {
    code?: unknown;
    details?: unknown;
    message?: unknown;
  };
  const code: grpc.status =
    typeof obj.code === "number" ? (obj.code as grpc.status) : defaultCode;
  const rawDetails: string =
    typeof obj.details === "string" && obj.details.length > 0
      ? obj.details
      : typeof obj.message === "string"
        ? obj.message.replace(/^\d+\s+[A-Z_]+:\s*/, "")
        : error instanceof Error
          ? error.message
          : typeof error === "string" && error.length > 0
            ? error
            : Messages.UNKNOWN_ERROR;
  const matched = /^\[(\d+)\]\s*([\s\S]*)$/.exec(rawDetails);
  if (matched && matched[1] && matched[2] !== undefined) {
    return {
      code,
      httpStatus: Number(matched[1]),
      message: matched[2],
      details: rawDetails,
      isBusinessError: true,
    };
  }
  return {
    code,
    httpStatus: grpcCodeToHttpStatus(code),
    message: safeFallbackMessage || rawDetails || Messages.UNKNOWN_ERROR,
    details: rawDetails,
    isBusinessError: false,
  };
}
