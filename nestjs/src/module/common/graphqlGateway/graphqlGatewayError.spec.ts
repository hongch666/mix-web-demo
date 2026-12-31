import { ErrorIds, Messages } from "src/common/constants";
import { formatGatewayError } from "./graphqlGatewayError";

describe("GraphQL gateway error formatting", () => {
  it("preserves subgraph rate limits for the caller", () => {
    const result = formatGatewayError({
      message: Messages.GRAPHQL_RATE_LIMITED,
      extensions: {
        code: ErrorIds.RATE_LIMITED,
        httpStatus: 429,
        msg: Messages.GRAPHQL_RATE_LIMITED,
        service: "fastapi",
      },
    });
    expect(result).toMatchObject({
      message: Messages.GRAPHQL_RATE_LIMITED,
      extensions: {
        code: ErrorIds.RATE_LIMITED,
        errorId: ErrorIds.RATE_LIMITED,
        httpStatus: 429,
        msg: Messages.GRAPHQL_RATE_LIMITED,
        service: "fastapi",
      },
    });
  });

  it("hides details of unexpected failures", () => {
    const result = formatGatewayError({
      message: "database connection string",
      extensions: {},
    });
    expect(result.message).toBe(Messages.GRAPHQL_SUBGRAPH_UNAVAILABLE);
    expect(result.extensions).toMatchObject({
      code: ErrorIds.INTERNAL_SERVER_ERROR,
      httpStatus: 500,
      service: "graphql-gateway",
    });
  });
});
