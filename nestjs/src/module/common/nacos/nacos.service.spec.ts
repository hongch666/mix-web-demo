import { ConfigService } from "@nestjs/config";
import axios from "axios";
import type { NacosInstance } from "nacos";
import { ClsService } from "nestjs-cls";
import { HttpCode } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { InternalTokenUtil } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { NacosService } from "./nacos.service";

describe("NacosService", () => {
  afterEach(() => {
    for (const service of createdServices.splice(0)) {
      const state = service as unknown as {
        breakers: Map<string, { shutdown(): void }>;
      };
      for (const breaker of state.breakers.values()) {
        breaker.shutdown();
      }
    }
    jest.restoreAllMocks();
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const { service } = createService();
    jest.spyOn(service, "getServiceInstances").mockResolvedValue([]);
    const request = jest.spyOn(axios, "request");

    await expectBusinessStatus(
      service.call({
        serviceName: "spring",
        method: "GET",
        path: "/users/:id",
      }),
      HttpCode.SERVICE_UNAVAILABLE,
    );
    expect(request).not.toHaveBeenCalled();
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const { service, internalTokenUtil } = createService({
      userId: 7,
      username: "娴嬭瘯 alice",
      sessionId: "session-1",
      token: "access-token",
    });
    jest
      .spyOn(service, "getServiceInstances")
      .mockResolvedValue([instance("10.0.0.8", 8081)]);
    const request = jest.spyOn(axios, "request").mockResolvedValue({
      data: { code: HttpCode.OK, data: { id: 42 } },
    });

    const result = await service.call({
      serviceName: "spring",
      method: "POST",
      path: "/users/:id",
      pathParams: { id: "42" },
      queryParams: { source: "chat" },
      body: { enabled: true },
      headers: { "X-Custom": "custom" },
    });

    expect(result).toEqual({ code: HttpCode.OK, data: { id: 42 } });
    expect(internalTokenUtil.generateInternalToken).toHaveBeenCalledWith(
      7,
      "nestjs",
    );
    expect(request).toHaveBeenCalledWith(
      expect.objectContaining({
        url: "http://10.0.0.8:8081/users/42?source=chat",
        method: "POST",
        data: { enabled: true },
        timeout: 1000,
        proxy: false,
        headers: expect.objectContaining({
          "X-User-Id": "7",
          "X-Username": "alice",
          "X-Session-Id": "session-1",
          Authorization: "Bearer access-token",
          "X-Internal-Token": "Bearer internal-token",
          "X-Custom": "custom",
        }),
      }),
    );
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const { service, internalTokenUtil } = createService();
    jest
      .spyOn(service, "getServiceInstances")
      .mockResolvedValue([instance("10.0.0.8", 8081)]);
    jest.spyOn(axios, "request").mockResolvedValue({
      data: { code: HttpCode.OK, data: null },
    });

    await service.call({
      serviceName: "spring",
      method: "GET",
      path: "/health",
    });

    expect(internalTokenUtil.generateInternalToken).toHaveBeenCalledWith(
      -1,
      "nestjs",
    );
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const { service } = createService();
    jest
      .spyOn(service, "getServiceInstances")
      .mockResolvedValue([instance("10.0.0.8", 8081)]);
    jest.spyOn(axios, "request").mockResolvedValue({
      data: { code: HttpCode.BAD_REQUEST, msg: "invalid" },
    });

    await expectBusinessStatus(
      service.call({
        serviceName: "spring",
        method: "GET",
        path: "/resource",
      }),
      HttpCode.BAD_GATEWAY,
    );
  });

  // 验证该测试场景的预期行为
  it("验证该测试场景的预期行为", async () => {
    const { service } = createService();
    jest
      .spyOn(service, "getServiceInstances")
      .mockResolvedValue([instance("10.0.0.8", 8081)]);
    const request = jest.spyOn(axios, "request");
    const state = service as unknown as {
      getBreaker(serviceName: string): { open(): void };
    };
    state.getBreaker("spring").open();

    const result = await service.call({
      serviceName: "spring",
      method: "GET",
      path: "/resource",
    });

    expect(result).toEqual({
      code: HttpCode.SERVICE_UNAVAILABLE,
      msg: expect.any(String),
      data: null,
    });
    expect(request).not.toHaveBeenCalled();
  });

  it("setGrpcPort 在未注册实例时只告警不抛错，注册后合并保留原有 metadata", async () => {
    const { service } = createService();
    const loggerMock = (
      service as unknown as { logger: { warning: jest.Mock } }
    ).logger;
    await service.setGrpcPort(18083);
    expect(loggerMock.warning).toHaveBeenCalledTimes(1);

    const registerInstance = jest.fn().mockResolvedValue(undefined);
    const internal = service as unknown as {
      client: { registerInstance: jest.Mock };
      serviceName: string;
      registeredInstance: Record<string, unknown>;
    };
    internal.client = { registerInstance };
    internal.serviceName = "nestjs";
    internal.registeredInstance = {
      ip: "10.0.0.1",
      port: 8083,
      metadata: { version: "1.0.0" },
    };

    await service.setGrpcPort(18083);
    expect(registerInstance).toHaveBeenCalledWith(
      "nestjs",
      expect.objectContaining({
        metadata: { version: "1.0.0", grpc_port: "18083" },
      }),
    );
  });

  it("getServiceInstances 剔除显式停用与不健康的实例", async () => {
    const { service } = createService();
    const getAllInstances = jest.fn().mockResolvedValue([
      { ip: "10.0.0.1", port: 8081, enabled: false, healthy: true },
      { ip: "10.0.0.2", port: 8081, enabled: true, healthy: false },
      { ip: "10.0.0.3", port: 8081, enabled: true, healthy: true },
      { ip: "10.0.0.4", port: 8081 },
    ]);
    const state = service as unknown as {
      client: { getAllInstances: typeof getAllInstances };
    };
    state.client = { getAllInstances };

    const result = await service.getServiceInstances("spring");

    expect(result.map((item) => item.ip)).toEqual(["10.0.0.3", "10.0.0.4"]);
    expect(getAllInstances).toHaveBeenCalledWith("spring");
  });

  it("实例全部停用或不健康时 call 抛 503 且不发起请求", async () => {
    const { service } = createService();
    const state = service as unknown as {
      client: { getAllInstances: jest.Mock };
    };
    state.client = {
      getAllInstances: jest
        .fn()
        .mockResolvedValue([{ ip: "10.0.0.1", port: 8081, enabled: false }]),
    };
    const request = jest.spyOn(axios, "request");

    await expectBusinessStatus(
      service.call({
        serviceName: "spring",
        method: "GET",
        path: "/users/1",
      }),
      HttpCode.SERVICE_UNAVAILABLE,
    );
    expect(request).not.toHaveBeenCalled();
  });

  it("GET 网络错误时自动切换下一实例并返回成功结果", async () => {
    const { service } = createService();
    jest
      .spyOn(service, "getServiceInstances")
      .mockResolvedValue([
        instance("10.0.0.1", 8081),
        instance("10.0.0.2", 8081),
      ]);
    const request = jest
      .spyOn(axios, "request")
      .mockRejectedValueOnce(
        Object.assign(new Error("connect timeout"), { code: "ETIMEDOUT" }),
      )
      .mockResolvedValueOnce({
        data: { code: HttpCode.OK, data: { ok: true } },
      });

    const result = await service.call({
      serviceName: "spring",
      method: "GET",
      path: "/users/internal/is-admin/1",
    });

    expect(result).toEqual({ code: HttpCode.OK, data: { ok: true } });
    expect(request).toHaveBeenCalledTimes(2);
    expect(request.mock.calls[0]![0]).toMatchObject({
      url: "http://10.0.0.1:8081/users/internal/is-admin/1",
    });
    expect(request.mock.calls[1]![0]).toMatchObject({
      url: "http://10.0.0.2:8081/users/internal/is-admin/1",
    });
  });

  it("GET 收到 5xx 时切换下一实例，4xx 时不切换", async () => {
    const { service: retryService } = createService();
    jest
      .spyOn(retryService, "getServiceInstances")
      .mockResolvedValue([
        instance("10.0.0.1", 8081),
        instance("10.0.0.2", 8081),
      ]);
    jest
      .spyOn(axios, "request")
      .mockRejectedValueOnce(
        Object.assign(new Error("Service Unavailable"), {
          response: { status: 503 },
        }),
      )
      .mockResolvedValueOnce({ data: { code: HttpCode.OK, data: 1 } });

    const retried = await retryService.call({
      serviceName: "spring",
      method: "GET",
      path: "/users/internal/is-admin/1",
    });
    expect(retried).toEqual({ code: HttpCode.OK, data: 1 });

    jest.restoreAllMocks();

    const { service: noRetryService } = createService();
    jest
      .spyOn(noRetryService, "getServiceInstances")
      .mockResolvedValue([
        instance("10.0.0.1", 8081),
        instance("10.0.0.2", 8081),
      ]);
    const clientError = jest.spyOn(axios, "request").mockRejectedValue(
      Object.assign(new Error("Forbidden"), {
        response: { status: 403 },
      }),
    );

    await expectBusinessStatus(
      noRetryService.call({
        serviceName: "spring",
        method: "GET",
        path: "/users/internal/is-admin/1",
      }),
      HttpCode.BAD_GATEWAY,
    );
    expect(clientError).toHaveBeenCalledTimes(1);
  });

  it("下游业务码非成功时不切换实例", async () => {
    const { service } = createService();
    jest
      .spyOn(service, "getServiceInstances")
      .mockResolvedValue([
        instance("10.0.0.1", 8081),
        instance("10.0.0.2", 8081),
      ]);
    const request = jest.spyOn(axios, "request").mockResolvedValue({
      data: { code: HttpCode.FORBIDDEN, msg: "denied" },
    });

    await expectBusinessStatus(
      service.call({
        serviceName: "spring",
        method: "GET",
        path: "/users/internal/is-admin/1",
      }),
      HttpCode.BAD_GATEWAY,
    );
    expect(request).toHaveBeenCalledTimes(1);
  });

  it("POST 超时非幂等不切换实例，连接拒绝未发出请求时切换实例", async () => {
    const { service: timeoutService } = createService();
    jest
      .spyOn(timeoutService, "getServiceInstances")
      .mockResolvedValue([
        instance("10.0.0.1", 8081),
        instance("10.0.0.2", 8081),
      ]);
    const timeoutRequest = jest.spyOn(axios, "request").mockRejectedValueOnce(
      Object.assign(new Error("timeout of 1000ms exceeded"), {
        code: "ECONNABORTED",
      }),
    );

    await expectBusinessStatus(
      timeoutService.call({
        serviceName: "spring",
        method: "POST",
        path: "/send",
        body: { id: 1 },
      }),
      HttpCode.BAD_GATEWAY,
    );
    expect(timeoutRequest).toHaveBeenCalledTimes(1);

    jest.restoreAllMocks();

    const { service: refusedService } = createService();
    jest
      .spyOn(refusedService, "getServiceInstances")
      .mockResolvedValue([
        instance("10.0.0.1", 8081),
        instance("10.0.0.2", 8081),
      ]);
    const refusedRequest = jest
      .spyOn(axios, "request")
      .mockRejectedValueOnce(
        Object.assign(new Error("connect ECONNREFUSED"), {
          code: "ECONNREFUSED",
        }),
      )
      .mockResolvedValueOnce({ data: { code: HttpCode.OK, data: "ok" } });

    await expect(
      refusedService.call({
        serviceName: "spring",
        method: "POST",
        path: "/send",
        body: { id: 1 },
      }),
    ).resolves.toEqual({ code: HttpCode.OK, data: "ok" });
    expect(refusedRequest).toHaveBeenCalledTimes(2);
  });

  it("所有候选实例均失败时只尝试一遍并抛 502", async () => {
    const { service } = createService();
    jest
      .spyOn(service, "getServiceInstances")
      .mockResolvedValue([
        instance("10.0.0.1", 8081),
        instance("10.0.0.2", 8081),
        instance("10.0.0.3", 8081),
      ]);
    const request = jest
      .spyOn(axios, "request")
      .mockRejectedValue(new Error("network down"));

    await expectBusinessStatus(
      service.call({
        serviceName: "spring",
        method: "GET",
        path: "/users/1",
      }),
      HttpCode.BAD_GATEWAY,
    );
    expect(request).toHaveBeenCalledTimes(3);
  });
});

type ContextValues = {
  userId?: number;
  username?: string;
  sessionId?: string;
  token?: string;
};

const createdServices: NacosService[] = [];

function createService(context: ContextValues = {}): {
  service: NacosService;
  internalTokenUtil: jest.Mocked<
    Pick<InternalTokenUtil, "generateInternalToken">
  >;
} {
  const configValues: Record<string, unknown> = {
    "server.serviceName": "nestjs",
  };
  const configService = {
    get: jest.fn((key: string) => configValues[key]),
  } as unknown as ConfigService;
  const cls = {
    get: jest.fn((key: keyof ContextValues) => context[key]),
  } as unknown as ClsService;
  const internalTokenUtil = {
    generateInternalToken: jest.fn().mockResolvedValue("internal-token"),
  };
  const logger = {
    info: jest.fn(),
    warning: jest.fn(),
    error: jest.fn(),
  } as unknown as LoggerService;
  const service = new NacosService(
    configService,
    cls,
    internalTokenUtil as unknown as InternalTokenUtil,
    logger,
  );
  const state = service as unknown as {
    remoteCallConfig: {
      timeout: number;
      maxRetries: number;
      initialBackoff: number;
      maxBackoff: number;
      circuitBreaker: {
        timeout: number;
        errorThresholdPercentage: number;
        resetTimeout: number;
        volumeThreshold: number;
      };
    };
  };
  state.remoteCallConfig = {
    timeout: 1000,
    maxRetries: 3,
    initialBackoff: 0,
    maxBackoff: 0,
    circuitBreaker: {
      timeout: 1000,
      errorThresholdPercentage: 50,
      resetTimeout: 1000,
      volumeThreshold: 1,
    },
  };
  createdServices.push(service);
  return { service, internalTokenUtil };
}

function instance(ip: string, port: number): NacosInstance {
  return { ip, port } as NacosInstance;
}

async function expectBusinessStatus(
  promise: Promise<unknown>,
  status: number,
): Promise<void> {
  try {
    await promise;
    throw new Error("鏈熸湜鎶涘嚭 BusinessException");
  } catch (error) {
    expect(error).toBeInstanceOf(BusinessException);
    expect((error as BusinessException).getStatus()).toBe(status);
  }
}
