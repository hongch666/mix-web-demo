import type { GraphQLDataSourceProcessOptions } from "@apollo/gateway";
import { GraphQLError } from "graphql";
import { ErrorIds, HeaderNames, Messages } from "src/common/constants";
import type { InternalTokenUtil } from "src/common/utils";
import type { NacosService } from "src/module/common/nacos";
import type { GraphqlRequestContext } from "./graphqlGateway.interface";
import { NacosSubgraphDataSource } from "./nacosSubgraphDataSource";

interface FakeInstance {
  ip: string;
  port: number;
}

/** 构造子图处理入参替身，包含用户请求头与会话上下文 */
function options(signal: AbortSignal = new AbortController().signal) {
  const request = {
    query: "query Q { x }",
    operationName: "Q",
    variables: { id: "1" },
  };
  return {
    request,
    context: {
      userId: 42,
      headers: new Headers({
        [HeaderNames.USER_ID_LOWER]: "42",
        [HeaderNames.AUTHORIZATION_LOWER]: "Bearer access-token",
        traceparent: "00-trace-parent",
      }),
      signal,
    },
  } as unknown as GraphQLDataSourceProcessOptions<GraphqlRequestContext>;
}

/** 构造 JSON 响应替身 */
function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("NacosSubgraphDataSource", () => {
  let discovery: { getServiceInstances: jest.Mock };
  let tokens: { generateInternalToken: jest.Mock };
  let dataSource: NacosSubgraphDataSource;
  let fetchSpy: jest.SpyInstance;

  beforeEach(() => {
    discovery = { getServiceInstances: jest.fn() };
    tokens = {
      generateInternalToken: jest.fn().mockResolvedValue("signed-viewer"),
    };
    dataSource = new NacosSubgraphDataSource(
      "spring",
      discovery as unknown as NacosService,
      tokens as unknown as InternalTokenUtil,
    );
    fetchSpy = jest.spyOn(globalThis, "fetch");
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("routes to discovered instances round-robin with viewer headers and signed token", async () => {
    const instances: FakeInstance[] = [
      { ip: "10.0.0.1", port: 8081 },
      { ip: "10.0.0.2", port: 8081 },
    ];
    discovery.getServiceInstances.mockResolvedValue(instances);
    fetchSpy.mockImplementation(async () =>
      jsonResponse({ data: { ok: true } }, 200),
    );

    const first = await dataSource.process(options());
    const second = await dataSource.process(options());

    expect(first).toEqual({ data: { ok: true } });
    expect(second).toEqual({ data: { ok: true } });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    const firstUrl = String(fetchSpy.mock.calls[0][0]);
    const secondUrl = String(fetchSpy.mock.calls[1][0]);
    expect(firstUrl).toBe("http://10.0.0.1:8081/_graphql");
    expect(secondUrl).toBe("http://10.0.0.2:8081/_graphql");
    const request = fetchSpy.mock.calls[0][1] as RequestInit;
    const headers = new Headers(request.headers);
    expect(headers.get(HeaderNames.INTERNAL_TOKEN_LOWER)).toBe(
      "Bearer signed-viewer",
    );
    expect(headers.get(HeaderNames.USER_ID_LOWER)).toBe("42");
    expect(headers.get(HeaderNames.AUTHORIZATION_LOWER)).toBe(
      "Bearer access-token",
    );
    expect(headers.get("traceparent")).toBe("00-trace-parent");
    expect(headers.get("content-type")).toBe("application/json");
    expect(request.method).toBe("POST");
    expect(tokens.generateInternalToken).toHaveBeenCalledWith(
      42,
      "graphql-gateway",
      30_000,
    );
  });

  it("switches to the next instance when the first one returns 5xx", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
      { ip: "10.0.0.2", port: 8081 },
    ]);
    fetchSpy
      .mockResolvedValueOnce(jsonResponse({ message: "down" }, 503))
      .mockResolvedValueOnce(jsonResponse({ data: { recovered: true } }, 200));

    await expect(dataSource.process(options())).resolves.toEqual({
      data: { recovered: true },
    });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it("throws 503 when no healthy instance is registered", async () => {
    discovery.getServiceInstances.mockResolvedValue([]);
    await expect(dataSource.process(options())).rejects.toMatchObject({
      message: Messages.GRAPHQL_SUBGRAPH_UNAVAILABLE,
      extensions: {
        code: ErrorIds.SUBGRAPH_REQUEST_FAILED,
        httpStatus: 503,
        service: "spring",
      },
    });
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("throws 503 after all attempted instances fail", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
      { ip: "10.0.0.2", port: 8081 },
    ]);
    fetchSpy.mockResolvedValue(jsonResponse({ message: "down" }, 502));

    await expect(dataSource.process(options())).rejects.toMatchObject({
      extensions: { httpStatus: 503, service: "spring" },
    });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
  });

  it("throws 503 after a network failure when only one instance exists", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
    ]);
    fetchSpy.mockRejectedValue(new TypeError("connect failed"));

    await expect(dataSource.process(options())).rejects.toMatchObject({
      extensions: { httpStatus: 503, service: "spring" },
    });
    expect(fetchSpy).toHaveBeenCalledTimes(1);
  });

  it("switches to the next instance after a network failure", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
      { ip: "10.0.0.2", port: 8081 },
    ]);
    fetchSpy
      .mockRejectedValueOnce(new TypeError("connect failed"))
      .mockResolvedValueOnce(jsonResponse({ data: { recovered: true } }, 200));

    await expect(dataSource.process(options())).resolves.toEqual({
      data: { recovered: true },
    });
    expect(fetchSpy).toHaveBeenCalledTimes(2);
    expect(String(fetchSpy.mock.calls[1][0])).toBe(
      "http://10.0.0.2:8081/_graphql",
    );
  });

  it("throws 504 when caller signal is already aborted", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
    ]);
    const controller = new AbortController();
    controller.abort();

    await expect(
      dataSource.process(options(controller.signal)),
    ).rejects.toMatchObject({
      extensions: { httpStatus: 504, service: "spring" },
    });
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("maps 401 response with invalid body to subgraph auth failure", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
    ]);
    fetchSpy.mockResolvedValue(jsonResponse({}, 401));

    await expect(dataSource.process(options())).rejects.toMatchObject({
      message: Messages.GRAPHQL_SUBGRAPH_AUTH_FAILED,
      extensions: {
        code: ErrorIds.SUBGRAPH_REQUEST_FAILED,
        httpStatus: 401,
        service: "spring",
      },
    });
  });

  it("maps successful response without data/errors to 502", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
    ]);
    fetchSpy.mockResolvedValue(jsonResponse({ unexpected: true }, 200));

    await expect(dataSource.process(options())).rejects.toMatchObject({
      extensions: { httpStatus: 502, service: "spring" },
    });
  });

  it("rethrows GraphQLError produced by invalid response body", async () => {
    discovery.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", port: 8081 },
    ]);
    fetchSpy.mockResolvedValue(
      new Response("not-json", {
        status: 200,
        headers: { "content-type": "text/plain" },
      }),
    );

    await expect(dataSource.process(options())).rejects.toBeInstanceOf(
      GraphQLError,
    );
  });

  it("throws 503 when discovery itself rejects", async () => {
    discovery.getServiceInstances.mockRejectedValue(new Error("nacos down"));
    await expect(dataSource.process(options())).rejects.toThrow("nacos down");
  });
});
