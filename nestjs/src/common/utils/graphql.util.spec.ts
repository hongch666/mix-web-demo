import type { FastifyRequest } from "fastify";
import { GraphQLError } from "graphql";
import {
  ErrorIds,
  HeaderNames,
  HttpCode,
  Messages,
} from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { authenticateSubgraph, formatSubgraphError } from "./graphql.util";
import type { InternalTokenUtil } from "./internalToken.util";

/** 构造最小 Fastify 请求替身，只包含 GraphQL 认证读取的字段 */
function createRequest(
  method: string,
  headers: Record<string, string> = {},
): FastifyRequest {
  return { method, headers } as unknown as FastifyRequest;
}

/** 构造内部令牌校验替身，可预置校验结果或抛出异常 */
function createTokens(
  claims: Record<string, unknown> = {
    tokenType: "internal",
    serviceName: "graphql-gateway",
    userId: 42,
    exp: 4_102_444_800,
  },
  error?: Error,
): InternalTokenUtil {
  return {
    validateInternalToken: jest.fn(async () => {
      if (error) {
        throw error;
      }
      return claims;
    }),
  } as unknown as InternalTokenUtil;
}

/** 构造 GraphQL 顶层错误，保留 originalError 供脱敏逻辑解包 */
function createGraphQLError(
  message: string,
  originalError?: unknown,
  extensions: Record<string, unknown> = {},
): GraphQLError {
  return new GraphQLError(message, {
    originalError: originalError as Error | undefined,
    path: ["field"],
    extensions,
  });
}

describe("authenticateSubgraph", () => {
  it("accepts bound internal token for nested viewer", async () => {
    const tokens = createTokens();
    await expect(
      authenticateSubgraph(
        createRequest("POST", {
          [HeaderNames.USER_ID_LOWER]: "42",
          [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
        }),
        tokens,
      ),
    ).resolves.toEqual({ userId: 42 });
    const validate = (tokens as unknown as { validateInternalToken: jest.Mock })
      .validateInternalToken;
    expect(validate).toHaveBeenCalledWith("signed-token");
  });

  it("rejects non-POST method with 405", async () => {
    const tokens = createTokens();
    await expect(
      authenticateSubgraph(
        createRequest("GET", {
          [HeaderNames.USER_ID_LOWER]: "42",
          [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
        }),
        tokens,
      ),
    ).rejects.toMatchObject({
      message: Messages.GRAPHQL_POST_REQUIRED,
      extensions: {
        httpStatus: 405,
        code: ErrorIds.METHOD_NOT_ALLOWED,
      },
    });
    const validate = (tokens as unknown as { validateInternalToken: jest.Mock })
      .validateInternalToken;
    expect(validate).not.toHaveBeenCalled();
  });

  it.each([
    [
      "missing user id header",
      { [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token" },
      undefined,
    ],
    [
      "missing internal token header",
      { [HeaderNames.USER_ID_LOWER]: "42" },
      undefined,
    ],
    [
      "missing bearer prefix",
      {
        [HeaderNames.USER_ID_LOWER]: "42",
        [HeaderNames.INTERNAL_TOKEN_LOWER]: "signed-token",
      },
      undefined,
    ],
    [
      "non numeric user id",
      {
        [HeaderNames.USER_ID_LOWER]: "abc",
        [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
      },
      undefined,
    ],
    [
      "non positive user id",
      {
        [HeaderNames.USER_ID_LOWER]: "0",
        [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
      },
      undefined,
    ],
    [
      "wrong token type",
      {
        [HeaderNames.USER_ID_LOWER]: "42",
        [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
      },
      {
        tokenType: "access",
        serviceName: "graphql-gateway",
        userId: 42,
        exp: 4_102_444_800,
      },
    ],
    [
      "wrong service name",
      {
        [HeaderNames.USER_ID_LOWER]: "42",
        [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
      },
      {
        tokenType: "internal",
        serviceName: "spring",
        userId: 42,
        exp: 4_102_444_800,
      },
    ],
    [
      "mismatched viewer id",
      {
        [HeaderNames.USER_ID_LOWER]: "42",
        [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
      },
      {
        tokenType: "internal",
        serviceName: "graphql-gateway",
        userId: 43,
        exp: 4_102_444_800,
      },
    ],
    [
      "non integer expiration",
      {
        [HeaderNames.USER_ID_LOWER]: "42",
        [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
      },
      {
        tokenType: "internal",
        serviceName: "graphql-gateway",
        userId: 42,
        exp: "never",
      },
    ],
  ])("rejects %s with 401", async (_, headers, claims) => {
    const tokens = createTokens(claims as Record<string, unknown> | undefined);
    await expect(
      authenticateSubgraph(createRequest("POST", headers), tokens),
    ).rejects.toMatchObject({
      message: Messages.INTERNAL_TOKEN_INVALID,
      extensions: {
        httpStatus: HttpCode.UNAUTHORIZED,
        code: ErrorIds.UNAUTHENTICATED,
        errorId: ErrorIds.INTERNAL_TOKEN_INVALID_ERROR,
      },
    });
  });

  it("maps token validation business failure to 401", async () => {
    const tokens = createTokens(
      undefined,
      BusinessException.unauthorized("expired"),
    );
    await expect(
      authenticateSubgraph(
        createRequest("POST", {
          [HeaderNames.USER_ID_LOWER]: "42",
          [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
        }),
        tokens,
      ),
    ).rejects.toMatchObject({
      message: Messages.INTERNAL_TOKEN_INVALID,
      extensions: { httpStatus: HttpCode.UNAUTHORIZED },
    });
  });

  it("rethrows unexpected validation errors", async () => {
    const tokens = createTokens(undefined, new Error("secret backend failure"));
    await expect(
      authenticateSubgraph(
        createRequest("POST", {
          [HeaderNames.USER_ID_LOWER]: "42",
          [HeaderNames.INTERNAL_TOKEN_LOWER]: "Bearer signed-token",
        }),
        tokens,
      ),
    ).rejects.toThrow("secret backend failure");
  });
});

describe("formatSubgraphError", () => {
  it("preserves business error status, message and identifier", () => {
    const cause = BusinessException.forbidden("无权访问", "NO_PERMISSION");
    const formatted = {
      message: "无权访问",
      path: ["tableSettings"],
      extensions: {},
    };
    const logger = { error: jest.fn() };
    const result = formatSubgraphError(
      formatted,
      createGraphQLError("无权访问", cause),
      logger as never,
    );
    expect(result).toMatchObject({
      message: "无权访问",
      path: ["tableSettings"],
      extensions: {
        code: ErrorIds.BUSINESS_ERROR,
        httpStatus: HttpCode.FORBIDDEN,
        msg: "无权访问",
        errorId: "NO_PERMISSION",
        service: "nestjs",
      },
    });
    expect(logger.error).not.toHaveBeenCalled();
  });

  it("masks server business errors and logs original error", () => {
    const cause = new BusinessException(
      "database password leaked",
      HttpCode.INTERNAL_SERVER_ERROR,
      "DB_FAILED",
    );
    const formatted = { message: "database password leaked", extensions: {} };
    const logger = { error: jest.fn() };
    const result = formatSubgraphError(
      formatted,
      createGraphQLError("database password leaked", cause),
      logger as never,
    );
    expect(result).toMatchObject({
      message: Messages.ERROR_DEFAULT_MSG,
      extensions: {
        code: ErrorIds.BUSINESS_ERROR,
        httpStatus: HttpCode.INTERNAL_SERVER_ERROR,
        msg: Messages.ERROR_DEFAULT_MSG,
        errorId: "DB_FAILED",
        service: "nestjs",
      },
    });
    expect(logger.error).toHaveBeenCalledTimes(1);
  });

  it("keeps http status from extensions for unexpected resolver errors", () => {
    const formatted = {
      message: "too many requests",
      extensions: {
        code: ErrorIds.RATE_LIMITED,
        httpStatus: 429,
        errorId: ErrorIds.RATE_LIMITED,
      },
    };
    const logger = { error: jest.fn() };
    const result = formatSubgraphError(
      formatted,
      createGraphQLError(
        "too many requests",
        new Error("rate"),
        formatted.extensions,
      ),
      logger as never,
    );
    expect(result).toMatchObject({
      message: "too many requests",
      extensions: {
        code: ErrorIds.RATE_LIMITED,
        httpStatus: 429,
        msg: "too many requests",
        errorId: ErrorIds.RATE_LIMITED,
        service: "nestjs",
      },
    });
    expect(logger.error).not.toHaveBeenCalled();
  });

  it("masks unexpected server code errors and logs them", () => {
    const cause = new Error("unexpected crash");
    const formatted = {
      message: "unexpected crash",
      extensions: { code: ErrorIds.INTERNAL_SERVER_ERROR, errorId: "E500" },
    };
    const logger = { error: jest.fn() };
    const result = formatSubgraphError(
      formatted,
      createGraphQLError("unexpected crash", cause, formatted.extensions),
      logger as never,
    );
    expect(result).toMatchObject({
      message: Messages.ERROR_DEFAULT_MSG,
      extensions: {
        code: ErrorIds.INTERNAL_SERVER_ERROR,
        httpStatus: HttpCode.INTERNAL_SERVER_ERROR,
        msg: Messages.ERROR_DEFAULT_MSG,
        errorId: "E500",
        service: "nestjs",
      },
    });
    expect(logger.error).toHaveBeenCalledTimes(1);
  });

  it("defaults to 400 argument error when no status extension exists", () => {
    const formatted = { message: "bad field input", extensions: {} };
    const logger = { error: jest.fn() };
    const result = formatSubgraphError(
      formatted,
      createGraphQLError("bad field input", new Error("validation")),
      logger as never,
    );
    expect(result).toMatchObject({
      message: Messages.GRAPHQL_ARGUMENTS_INVALID,
      extensions: {
        httpStatus: HttpCode.BAD_REQUEST,
        msg: Messages.GRAPHQL_ARGUMENTS_INVALID,
        service: "nestjs",
      },
    });
    expect(logger.error).not.toHaveBeenCalled();
  });
});
