import { Test } from "@nestjs/testing";
import fastify from "fastify";
import { InternalTokenUtil } from "src/common/utils";
import { NacosService } from "src/module/common/nacos";
import { ErrorIds, Messages } from "src/common/constants";
import { GraphqlGatewayService } from "./graphqlGateway.service";

describe("GraphQL gateway HTTP and federation", () => {
  it("joins categories and search history under the signed viewer context", async () => {
    const server = fastify();
    const getServiceInstances = jest
      .fn()
      .mockImplementation((name: string) =>
        Promise.resolve([
          { ip: "127.0.0.1", port: name === "spring" ? 8081 : 8082 },
        ]),
      );
    const generateInternalToken = jest.fn().mockResolvedValue("signed-viewer");
    const testModule = await Test.createTestingModule({
      providers: [
        GraphqlGatewayService,
        { provide: NacosService, useValue: { getServiceInstances } },
        { provide: InternalTokenUtil, useValue: { generateInternalToken } },
      ],
    }).compile();
    const gateway = testModule.get(GraphqlGatewayService);
    const payload = {
      operationName: "SearchContextQuery",
      query:
        "query SearchContextQuery { searchContext { categories { id } searchHistory } }",
    };
    const downstream = jest
      .spyOn(globalThis, "fetch")
      .mockImplementation(async (url) => {
        const address =
          typeof url === "string"
            ? url
            : url instanceof URL
              ? url.href
              : url.url;
        const searchContext = address.includes(":8081/")
          ? { categories: [{ id: "1" }] }
          : { searchHistory: ["graphql"] };
        return Response.json({
          data: { searchContext },
        });
      });
    try {
      await gateway.register(server);
      const unauthorized = await server.inject({
        method: "POST",
        url: "/graphql",
        payload,
      });
      expect(unauthorized.statusCode).toBe(401);
      expect(downstream).not.toHaveBeenCalled();

      const response = await server.inject({
        method: "POST",
        url: "/graphql",
        headers: { "x-user-id": "42", authorization: "Bearer access-token" },
        payload,
      });
      const calls = downstream.mock.calls;
      expect(calls).toHaveLength(2);
      for (const [, options] of calls) {
        const headers = new Headers(options?.headers);
        expect(headers.get("x-internal-token")).toBe("Bearer signed-viewer");
        expect(headers.get("x-user-id")).toBe("42");
        expect(headers.get("authorization")).toBe("Bearer access-token");
        expect(options?.signal).toBeDefined();
      }
      expect(response.statusCode).toBe(200);
      expect(response.json()).toEqual({
        data: {
          searchContext: {
            categories: [{ id: "1" }],
            searchHistory: ["graphql"],
          },
        },
      });
      expect(getServiceInstances.mock.calls).toEqual(
        expect.arrayContaining([["spring"], ["gozero"]]),
      );
      expect(generateInternalToken).toHaveBeenCalledTimes(2);
      expect(generateInternalToken).toHaveBeenCalledWith(
        42,
        "graphql-gateway",
        30_000,
      );
    } finally {
      downstream.mockRestore();
      await server.close();
      await testModule.close();
    }
  }, 20_000);

  it("returns a standard 429 error and retries after the next rate window", async () => {
    const server = fastify();
    const testModule = await Test.createTestingModule({
      providers: [
        GraphqlGatewayService,
        { provide: NacosService, useValue: { getServiceInstances: jest.fn() } },
        {
          provide: InternalTokenUtil,
          useValue: { generateInternalToken: jest.fn() },
        },
      ],
    }).compile();
    const gateway = testModule.get(GraphqlGatewayService);
    const now = jest.spyOn(Date, "now");
    const downstream = jest
      .spyOn(
        (await import("./nacosSubgraphDataSource")).NacosSubgraphDataSource
          .prototype,
        "process",
      )
      .mockImplementation(() =>
        Promise.resolve({
          data: {
            siteStatsOverview: {
              statistics: null,
              top10: [],
              byCategory: [],
              monthly: [],
            },
          },
        }),
      );
    const payload = {
      operationName: "SiteStatsOverviewQuery",
      query:
        "query SiteStatsOverviewQuery { siteStatsOverview { statistics { totalViews } } }",
    };
    try {
      await gateway.register(server);
      for (let index = 0; index < 5; index += 1) {
        const response = await server.inject({
          method: "POST",
          url: "/graphql",
          headers: { "x-user-id": "42" },
          payload,
        });
        expect(response.statusCode).toBe(200);
      }
      const limited = await server.inject({
        method: "POST",
        url: "/graphql",
        headers: { "x-user-id": "42" },
        payload,
      });
      expect(limited.statusCode).toBe(429);
      expect(limited.json()).toEqual({
        errors: [
          {
            message: Messages.GRAPHQL_RATE_LIMITED,
            extensions: {
              code: ErrorIds.RATE_LIMITED,
              errorId: ErrorIds.RATE_LIMITED,
              httpStatus: 429,
              msg: Messages.GRAPHQL_RATE_LIMITED,
              service: "graphql-gateway",
            },
          },
        ],
      });
      expect(downstream).toHaveBeenCalledTimes(5);
      expect(limited.headers["cache-control"]).toBe("no-store");

      now.mockReturnValue(Date.now() + 10_000);
      const recovered = await server.inject({
        method: "POST",
        url: "/graphql",
        headers: { "x-user-id": "42" },
        payload,
      });
      expect(recovered.statusCode).toBe(200);
      expect(downstream).toHaveBeenCalledTimes(6);
    } finally {
      downstream.mockRestore();
      now.mockRestore();
      await server.close();
      await testModule.close();
    }
  }, 20_000);
});
