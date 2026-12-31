import type {
  GraphQLDataSource,
  GraphQLDataSourceProcessOptions,
} from "@apollo/gateway";
import { GraphQLError } from "graphql";
import { ErrorIds, Messages, HeaderNames } from "src/common/constants";
import type { InternalTokenUtil } from "src/common/utils";
import type { NacosService } from "src/module/common/nacos";

import type { GraphqlRequestContext } from "./graphqlGateway.interface";

/** 按请求发现健康子图实例，查询失败时切换到下一实例 */
export class NacosSubgraphDataSource
  implements GraphQLDataSource<GraphqlRequestContext>
{
  private next = 0;

  constructor(
    private readonly service: string,
    private readonly discovery: NacosService,
    private readonly tokens: InternalTokenUtil,
  ) {}

  async process(
    options: GraphQLDataSourceProcessOptions<GraphqlRequestContext>,
  ) {
    const caller = options.context as GraphqlRequestContext;
    const signal = AbortSignal.any([AbortSignal.timeout(5000), caller.signal]);
    const instances = await this.discovery.getServiceInstances(this.service);
    if (!instances.length) {
      throw this.unavailable();
    }
    const first = this.next % instances.length;
    this.next = (first + 1) % instances.length;
    const headers = new Headers(caller.headers);
    const token = await this.tokens.generateInternalToken(
      caller.userId,
      "graphql-gateway",
      30_000,
    );
    headers.set(HeaderNames.INTERNAL_TOKEN_LOWER, `Bearer ${token}`);
    headers.set("content-type", "application/json");
    const body = JSON.stringify({
      query: options.request.query,
      variables: options.request.variables,
      operationName: options.request.operationName,
    });
    for (let attempt = 0; attempt < Math.min(instances.length, 2); attempt++) {
      const instance = instances[(first + attempt) % instances.length];
      if (!instance || signal.aborted) {
        break;
      }
      const host = instance.ip.includes(":") ? `[${instance.ip}]` : instance.ip;
      try {
        const response = await fetch(
          `http://${host}:${instance.port}/_graphql`,
          {
            method: "POST",
            headers,
            body,
            signal:
              instances.length > 1
                ? AbortSignal.any([signal, AbortSignal.timeout(2500)])
                : signal,
            redirect: "error",
          },
        );
        if (response.status >= 500) {
          await response.body?.cancel();
          continue;
        }
        const result = await response.json();
        if (
          !result ||
          typeof result !== "object" ||
          (!("data" in result) && !("errors" in result))
        ) {
          throw this.unavailable(response.ok ? 502 : response.status);
        }
        return result;
      } catch (error) {
        if (error instanceof GraphQLError) {
          throw error;
        }
      }
    }
    throw this.unavailable(signal.aborted ? 504 : 503);
  }

  private unavailable(status = 503): GraphQLError {
    const message =
      status === 401
        ? Messages.GRAPHQL_SUBGRAPH_AUTH_FAILED
        : Messages.GRAPHQL_SUBGRAPH_UNAVAILABLE;
    return new GraphQLError(message, {
      extensions: {
        code: ErrorIds.SUBGRAPH_REQUEST_FAILED,
        errorId: ErrorIds.SUBGRAPH_REQUEST_FAILED,
        httpStatus: status,
        service: this.service,
        msg: message,
      },
    });
  }
}
