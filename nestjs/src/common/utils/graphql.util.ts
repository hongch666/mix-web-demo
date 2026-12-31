import { unwrapResolverError } from "@apollo/server/errors";
import { trace } from "@opentelemetry/api";
import type { FastifyRequest } from "fastify";
import { GraphQLError } from "graphql";
import type { GraphQLFormattedError } from "graphql";
import {
  ErrorIds,
  HeaderNames,
  HttpCode,
  Messages,
} from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import type { LoggerService } from "src/module/common/logger";
import type { InternalTokenUtil } from "./internalToken.util";

/** 验证内部令牌并将请求头中的身份与签名声明绑定 */
export async function authenticateSubgraph(
  request: FastifyRequest,
  tokens: InternalTokenUtil,
): Promise<{ userId: number }> {
  if (request.method !== "POST") {
    throw new GraphQLError(Messages.GRAPHQL_POST_REQUIRED, {
      extensions: {
        http: { status: 405 },
        httpStatus: 405,
        code: ErrorIds.METHOD_NOT_ALLOWED,
      },
    });
  }
  const user = request.headers[HeaderNames.USER_ID_LOWER];
  const userId = typeof user === "string" ? Number(user) : NaN;
  const header = request.headers[HeaderNames.INTERNAL_TOKEN_LOWER];
  if (
    typeof header === "string" &&
    header.startsWith(HeaderNames.BEARER_PREFIX) &&
    Number.isSafeInteger(userId) &&
    userId > 0
  ) {
    try {
      const claims = await tokens.validateInternalToken(
        header.slice(HeaderNames.BEARER_PREFIX.length),
      );
      if (
        claims.tokenType === "internal" &&
        claims.serviceName === "graphql-gateway" &&
        claims.userId === userId &&
        Number.isSafeInteger(claims.exp)
      ) {
        return { userId };
      }
    } catch (error) {
      if (!(error instanceof BusinessException)) {
        throw error;
      }
    }
  }
  throw new GraphQLError(Messages.INTERNAL_TOKEN_INVALID, {
    extensions: {
      http: { status: HttpCode.UNAUTHORIZED },
      httpStatus: HttpCode.UNAUTHORIZED,
      code: ErrorIds.UNAUTHENTICATED,
      errorId: ErrorIds.INTERNAL_TOKEN_INVALID_ERROR,
    },
  });
}

/** 统一 GraphQL 错误字段并记录未知异常 */
export function formatSubgraphError(
  formatted: GraphQLFormattedError,
  error: unknown,
  logger: LoggerService,
): GraphQLFormattedError {
  const cause = unwrapResolverError(error);
  const extensions = formatted.extensions ?? {};
  const status =
    cause instanceof BusinessException
      ? cause.getStatus()
      : typeof extensions.httpStatus === "number"
        ? extensions.httpStatus
        : extensions.code === ErrorIds.INTERNAL_SERVER_ERROR
          ? HttpCode.INTERNAL_SERVER_ERROR
          : HttpCode.BAD_REQUEST;
  const message =
    status >= 500
      ? Messages.ERROR_DEFAULT_MSG
      : status === HttpCode.BAD_REQUEST &&
          typeof extensions.httpStatus !== "number"
        ? Messages.GRAPHQL_ARGUMENTS_INVALID
        : formatted.message;
  if (status >= 500) {
    logger.error(
      cause instanceof Error ? cause.stack || cause.message : String(cause),
    );
  }
  return {
    message,
    path: formatted.path,
    locations: formatted.locations,
    extensions: {
      code:
        cause instanceof BusinessException
          ? ErrorIds.BUSINESS_ERROR
          : extensions.code,
      httpStatus: status,
      msg: message,
      errorId:
        cause instanceof BusinessException
          ? cause.getErrorIdentifier()
          : (extensions.errorId ?? extensions.code),
      service: "nestjs",
      traceId: trace.getActiveSpan()?.spanContext().traceId,
    },
  };
}
