import { ApolloGateway } from "@apollo/gateway";
import { ApolloServer } from "@apollo/server";
import { ApolloServerPluginLandingPageDisabled } from "@apollo/server/plugin/disabled";
import { fastifyApolloHandler } from "@as-integrations/fastify";
import { Injectable } from "@nestjs/common";
import type { OnModuleDestroy } from "@nestjs/common";
import type { FastifyInstance } from "fastify";
import { GraphQLError } from "graphql";
import { Counter, Histogram } from "prom-client";
import { ErrorIds, Messages, HeaderNames } from "src/common/constants";
import { InternalTokenUtil } from "src/common/utils";
import { NacosService } from "src/module/common/nacos";
import { metricsRegistry } from "src/module/common/telemetry";
import { validateGraphqlRequest } from "./graphqlPolicy";
import { NacosSubgraphDataSource } from "./nacosSubgraphDataSource";
import type { GraphqlRequestContext } from "./graphqlGateway.interface";
import { formatGatewayError } from "./graphqlGatewayError";
import { supergraphSdl, operationRoots } from "./supergraph.generated";

const requests = new Counter({
  name: "mix_graphql_operations_total",
  help: Messages.METRIC_HELP_GRAPHQL_OPERATIONS,
  labelNames: ["operation_name", "outcome"],
  registers: [metricsRegistry],
});

const duration = new Histogram({
  name: "mix_graphql_operation_duration_seconds",
  help: Messages.METRIC_HELP_GRAPHQL_DURATION,
  labelNames: ["operation_name"],
  registers: [metricsRegistry],
});

/** 将标准 GraphQL HTTP 处理挂载到 Fastify，沿用 APISIX 用户上下文 */
@Injectable()
export class GraphqlGatewayService implements OnModuleDestroy {
  private server?: ApolloServer<GraphqlRequestContext>;
  private readonly stopping = new AbortController();
  private readonly expensive = new Map<number, number>();
  private window = 0;

  constructor(
    private readonly discovery: NacosService,
    private readonly tokens: InternalTokenUtil,
  ) {}

  async register(fastify: FastifyInstance): Promise<void> {
    const gateway = new ApolloGateway({
      supergraphSdl,
      buildService: ({ name }) =>
        new NacosSubgraphDataSource(name, this.discovery, this.tokens),
    });
    const server = new ApolloServer<GraphqlRequestContext>({
      gateway,
      introspection: false,
      allowBatchedHttpRequests: false,
      persistedQueries: false,
      formatError: (formatted) => formatGatewayError(formatted),
      includeStacktraceInErrorResponses: false,
      stopOnTerminationSignals: false,
      plugins: [
        ApolloServerPluginLandingPageDisabled(),
        {
          requestDidStart: async ({ request }) => {
            const operation =
              request.operationName &&
              Object.hasOwn(operationRoots, request.operationName)
                ? request.operationName
                : "other";
            const stop = duration.startTimer({ operation_name: operation });
            return {
              willSendResponse: async ({ errors, response }) => {
                stop();
                const body = response.body;
                const partial =
                  body.kind === "single" && body.singleResult.data != null;
                requests
                  .labels(
                    operation,
                    errors?.length
                      ? partial
                        ? "partial"
                        : "error"
                      : "success",
                  )
                  .inc();
              },
            };
          },
        },
      ],
    });
    await server.start();
    this.server = server;
    const serve = fastifyApolloHandler(server, {
      context: async (request, reply) => {
        const headers = new Headers();
        for (const name of [
          HeaderNames.USER_ID_LOWER,
          HeaderNames.USERNAME_LOWER,
          HeaderNames.SESSION_ID_LOWER,
          HeaderNames.AUTHORIZATION_LOWER,
          "traceparent",
          "tracestate",
        ]) {
          const value = request.headers[name];
          if (typeof value === "string") {
            headers.set(name, value);
          }
        }
        const disconnected = new AbortController();
        const onClose = () => {
          if (!reply.raw.writableFinished) {
            disconnected.abort();
          }
        };
        reply.raw.once("close", onClose);
        return {
          userId: Number(headers.get(HeaderNames.USER_ID_LOWER)),
          headers,
          signal: AbortSignal.any([disconnected.signal, this.stopping.signal]),
        };
      },
    });
    fastify.post<{ Reply: string }>(
      "/graphql",
      { bodyLimit: 80 * 1024 },
      async (request, reply) => {
        reply.header("Cache-Control", "no-store");
        let operation = "other";
        try {
          const userId = Number(request.headers[HeaderNames.USER_ID_LOWER]);
          if (!Number.isSafeInteger(userId) || userId <= 0) {
            throw new GraphQLError(Messages.GRAPHQL_LOGIN_REQUIRED, {
              extensions: { httpStatus: 401, code: ErrorIds.UNAUTHENTICATED },
            });
          }
          operation = validateGraphqlRequest(request.body);
          if (
            operation === "WordCloudQuery" ||
            operation === "SiteStatsOverviewQuery"
          ) {
            this.limitStatistics(userId);
          }
        } catch (error) {
          if (!(error instanceof GraphQLError)) {
            throw error;
          }
          requests.labels(operation, "rejected").inc();
          const status =
            typeof error.extensions.httpStatus === "number"
              ? error.extensions.httpStatus
              : 400;
          const message = error.extensions.httpStatus
            ? error.message
            : Messages.GRAPHQL_SYNTAX_INVALID;
          return reply
            .code(status)
            .type("application/json")
            .send(
              JSON.stringify({
                errors: [
                  {
                    message,
                    extensions: {
                      code: error.extensions.code ?? ErrorIds.BAD_USER_INPUT,
                      errorId: error.extensions.code ?? ErrorIds.BAD_USER_INPUT,
                      httpStatus: status,
                      msg: message,
                      service: "graphql-gateway",
                    },
                  },
                ],
              }),
            );
        }
        return serve.call(fastify, request, reply);
      },
    );
  }

  async onModuleDestroy(): Promise<void> {
    this.stopping.abort();
    await this.server?.stop();
  }

  private limitStatistics(userId: number): void {
    const current = Math.floor(Date.now() / 10000);
    if (current !== this.window) {
      this.expensive.clear();
      this.window = current;
    }
    const used = this.expensive.get(userId) ?? 0;
    if (used >= 5 || (used === 0 && this.expensive.size >= 10000)) {
      throw new GraphQLError(Messages.GRAPHQL_RATE_LIMITED, {
        extensions: { httpStatus: 429, code: ErrorIds.RATE_LIMITED },
      });
    }
    this.expensive.set(userId, used + 1);
  }
}
