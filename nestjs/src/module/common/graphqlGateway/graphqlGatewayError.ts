import type { GraphQLFormattedError } from "graphql";
import { ErrorIds, Messages } from "src/common/constants";

/** 保留子图业务错误语义，只脱敏未知系统异常 */
export function formatGatewayError(
  formatted: GraphQLFormattedError,
): GraphQLFormattedError {
  const extensions = formatted.extensions ?? {};
  const originalStatus = Number(extensions.httpStatus);
  const status =
    Number.isInteger(originalStatus) &&
    originalStatus >= 400 &&
    originalStatus <= 599
      ? originalStatus
      : 500;
  const code =
    typeof extensions.code === "string"
      ? extensions.code
      : status === 429
        ? ErrorIds.RATE_LIMITED
        : status >= 500
          ? ErrorIds.INTERNAL_SERVER_ERROR
          : ErrorIds.BUSINESS_ERROR;
  const errorId =
    typeof extensions.errorId === "string" ? extensions.errorId : code;
  const trustedBusinessError =
    typeof extensions.service === "string" &&
    typeof extensions.msg === "string" &&
    extensions.msg.length > 0;
  const message =
    status >= 500 && !trustedBusinessError
      ? Messages.GRAPHQL_SUBGRAPH_UNAVAILABLE
      : formatted.message || Messages.GRAPHQL_SUBGRAPH_UNAVAILABLE;
  return {
    message,
    path: formatted.path,
    locations: formatted.locations,
    extensions: {
      code,
      errorId,
      httpStatus: status,
      msg:
        typeof extensions.msg === "string" && status < 500
          ? extensions.msg
          : message,
      service:
        typeof extensions.service === "string"
          ? extensions.service
          : "graphql-gateway",
      traceId: extensions.traceId,
    },
  };
}
