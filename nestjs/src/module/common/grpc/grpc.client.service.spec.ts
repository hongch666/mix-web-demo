import { AsyncLocalStorage } from "async_hooks";
import * as grpc from "@grpc/grpc-js";
import { propagation } from "@opentelemetry/api";
import { ConfigService } from "@nestjs/config";
import { ClsService } from "nestjs-cls";
import { BusinessException } from "src/common/exceptions";
import { InternalTokenUtil } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { NacosService } from "src/module/common/nacos";
import type { GrpcClientRequestOptions } from "./grpc.interface";
import { GrpcClientService } from "./grpc.client.service";

function createHarness(overrides: Record<string, unknown> = {}) {
  const configValues: Record<string, unknown> = {
    "grpc.client.enabled": true,
    "grpc.client.fallbackHttp": true,
    "grpc.client.accessLog": true,
    "grpc.client.timeout": 1500,
    "server.serviceName": "nestjs",
    ...overrides,
  };
  const configService = {
    get: jest.fn((key: string) => configValues[key]),
  };
  const nacosService = {
    getServiceInstances: jest.fn().mockResolvedValue([
      {
        ip: "10.0.0.1",
        port: 8081,
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "18081" },
      },
    ]),
  };
  const tokenUtil = {
    generateInternalToken: jest.fn().mockResolvedValue("fake-jwt-token"),
  };
  const logger = {
    info: jest.fn(),
    warning: jest.fn(),
    error: jest.fn(),
    debug: jest.fn(),
  };
  const cls = new ClsService(new AsyncLocalStorage());
  const service = new GrpcClientService(
    configService as unknown as ConfigService,
    nacosService as unknown as NacosService,
    tokenUtil as unknown as InternalTokenUtil,
    cls,
    logger as unknown as LoggerService,
  );
  return { service, configValues, nacosService, tokenUtil, logger, cls };
}

function baseRequest(
  extra: Partial<GrpcClientRequestOptions> = {},
): GrpcClientRequestOptions {
  return {
    serviceName: "spring",
    serviceFullName: "spring.user.UserInternalService",
    rpcName: "GetUserById",
    params: { id: 7 },
    idempotent: true,
    httpFallbackPath: "GET /users/internal/7",
    ...extra,
  };
}

afterEach(() => {
  jest.restoreAllMocks();
});

describe("GrpcClientService 寻址与连接池", () => {
  it("过滤无 grpc_port、非健康、非启用或非法端口实例并去重轮询", async () => {
    const { service, nacosService } = createHarness();
    nacosService.getServiceInstances.mockResolvedValue([
      {
        ip: "10.0.0.1",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "18081" },
      },
      {
        ip: "10.0.0.2",
        healthy: false,
        enabled: true,
        metadata: { grpc_port: "18081" },
      },
      {
        ip: "10.0.0.3",
        healthy: true,
        enabled: false,
        metadata: { grpc_port: "18081" },
      },
      { ip: "10.0.0.4", healthy: true, enabled: true, metadata: {} },
      {
        ip: "10.0.0.5",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "0" },
      },
      {
        ip: "10.0.0.6",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "70000" },
      },
      {
        ip: "10.0.0.7",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "bad" },
      },
      {
        ip: "10.0.0.8",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "18082" },
      },
      {
        ip: "10.0.0.1",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "18081" },
      },
    ]);

    const first = await service.resolveTarget("spring");
    const second = await service.resolveTarget("spring");
    const third = await service.resolveTarget("spring");

    expect(first.target).toBe("10.0.0.1:18081");
    expect(second.target).toBe("10.0.0.8:18082");
    expect(third.target).toBe("10.0.0.1:18081");
  });

  it("按 target 复用缓存 Client，onModuleDestroy 统一关闭全部连接", () => {
    const { service } = createHarness();
    const first = service.getOrCreateClient("10.0.0.1:18081");
    const again = service.getOrCreateClient("10.0.0.1:18081");
    const second = service.getOrCreateClient("10.0.0.2:18081");
    expect(first).toBe(again);
    expect(second).not.toBe(first);
    const closeSpy1 = jest.spyOn(first, "close");
    const closeSpy2 = jest.spyOn(second, "close");

    service.onModuleDestroy();
    expect(closeSpy1).toHaveBeenCalledTimes(1);
    expect(closeSpy2).toHaveBeenCalledTimes(1);
  });

  it("buildMetadata 注入内部令牌、清洗用户名、合并额外头并调用 OTel 注入器", async () => {
    const { service, cls, tokenUtil } = createHarness();
    const injectSpy = jest.spyOn(propagation, "inject");
    cls.enterWith({
      userId: 12,
      username: "张三 alice",
      sessionId: "sess-9",
      token: "user-access-token",
    } as never);

    try {
      const metadata = await service.buildMetadata(
        baseRequest({ headers: { "X-Username": "custom-name" } }),
      );
      expect(tokenUtil.generateInternalToken).toHaveBeenCalledWith(
        12,
        "nestjs",
      );
      expect(metadata.get("internal-token")).toEqual(["Bearer fake-jwt-token"]);
      expect(metadata.get("x-user-id")).toEqual(["12"]);
      expect(metadata.get("x-username")).toEqual(["custom-name"]);
      expect(metadata.get("x-session-id")).toEqual(["sess-9"]);
      expect(metadata.get("authorization")).toEqual([
        "Bearer user-access-token",
      ]);
      expect(injectSpy).toHaveBeenCalledTimes(1);
    } finally {
      cls.exit(() => undefined);
    }
  });

  it("executeUnary 使用 methodDef.path 与 deadline 调用 client.makeUnaryRequest", async () => {
    const { service } = createHarness();
    const methodDef = service.getMethodDefinition(
      "spring.user.UserInternalService",
      "GetUserById",
    );
    const fakeMakeUnary = jest
      .fn()
      .mockImplementation(
        (
          _method: string,
          _ser: unknown,
          _des: unknown,
          _payload: unknown,
          _md: unknown,
          _opts: unknown,
          cb: (err: null, value: unknown) => void,
        ) => cb(null, { data: { id: 7, name: "alice" } }),
      );
    jest.spyOn(service, "getOrCreateClient").mockReturnValue({
      makeUnaryRequest: fakeMakeUnary,
    } as unknown as grpc.Client);

    const result = await service.executeUnary(
      "10.0.0.1:18081",
      methodDef,
      { id: 7 },
      new grpc.Metadata(),
      2000,
    );

    expect(result).toEqual({ data: { id: 7, name: "alice" } });
    const callArgs = fakeMakeUnary.mock.calls[0];
    expect(callArgs?.[0]).toBe("/spring.user.UserInternalService/GetUserById");
    const opts = callArgs?.[5] as { deadline?: number };
    expect(typeof opts.deadline).toBe("number");
    expect(opts.deadline ?? 0).toBeGreaterThan(Date.now() - 1000);
  });
});

describe("GrpcClientService callJson 回退与错误映射", () => {
  it("成功调用编码强类型 payload 并返回 {code,msg,data}，L4 每个服务只打一次且 L5 受 accessLog 控制", async () => {
    const { service, logger } = createHarness();
    const executeSpy = jest.spyOn(service, "executeUnary").mockResolvedValue({
      data: { id: 7, name: "alice" },
    });
    const httpFallback = jest.fn();

    const r1 = await service.callJson(baseRequest(), httpFallback);
    const r2 = await service.callJson(baseRequest(), httpFallback);

    expect(r1.code).toBe(200);
    expect(r1.msg).toBe("success");
    expect(r1.data).toEqual(expect.objectContaining({ id: 7, name: "alice" }));
    expect(executeSpy.mock.calls[0]?.[2]).toEqual({ id: 7 });
    expect(executeSpy.mock.calls[0]?.[2]).not.toHaveProperty("params_json");
    expect(r2.code).toBe(200);
    expect(httpFallback).not.toHaveBeenCalled();
    const assembledLogs = logger.info.mock.calls.filter((args) =>
      String(args[0]).includes("client assembled"),
    );
    expect(assembledLogs).toHaveLength(1);
    const okLogs = logger.info.mock.calls.filter((args) =>
      String(args[0]).includes("status=OK"),
    );
    expect(okLogs).toHaveLength(2);
    expect(String(okLogs[0]?.[0])).toContain(
      "path=/spring.user.UserInternalService/GetUserById",
    );
  });

  it("accessLog=false 时不打 L5 成功日志但保留 L4 装配日志", async () => {
    const { service, logger } = createHarness({
      "grpc.client.accessLog": false,
    });
    jest.spyOn(service, "executeUnary").mockResolvedValue({});
    const emptyResult = await service.callJson(baseRequest(), jest.fn());
    expect(emptyResult.data).toBeNull();
    expect(
      logger.info.mock.calls.filter((args) =>
        String(args[0]).includes("status=OK"),
      ),
    ).toHaveLength(0);
  });

  it("带 body 的 POST 调用把 params 与 body 组装编码为强类型 wire 请求", async () => {
    const { service } = createHarness();
    const executeSpy = jest.spyOn(service, "executeUnary").mockResolvedValue({
      data: [{ id: 3, title: "Go" }],
    });
    const result = await service.callJson(
      baseRequest({
        serviceName: "spring",
        serviceFullName: "spring.article.ArticleInternalService",
        rpcName: "GetArticlesByIds",
        params: undefined,
        body: { ids: [3, 4] },
      }),
      jest.fn(),
    );
    expect(executeSpy.mock.calls[0]?.[2]).toEqual({ body: { ids: [3, 4] } });
    expect(result.data).toEqual([
      expect.objectContaining({ id: 3, title: "Go" }),
    ]);
  });

  it("未显式启用 gRPC 时直接走 HTTP 分支", async () => {
    const { service, nacosService } = createHarness({
      "grpc.client.enabled": undefined,
    });
    const executeSpy = jest.spyOn(service, "executeUnary");
    const httpFallback = jest.fn().mockResolvedValue({ code: 200, data: 1 });
    await expect(
      service.callJson(baseRequest(), httpFallback),
    ).resolves.toEqual({
      code: 200,
      data: 1,
    });
    expect(executeSpy).not.toHaveBeenCalled();
    expect(nacosService.getServiceInstances).not.toHaveBeenCalled();
  });

  it("只读幂等接口在 UNAVAILABLE 与 DEADLINE_EXCEEDED 时回退 HTTP 并打 L8 WARNING", async () => {
    const { service, logger } = createHarness();
    const httpResult = { code: 200, msg: "success", data: { fallback: true } };
    const httpFallback = jest.fn().mockResolvedValue(httpResult);

    for (const code of [
      grpc.status.UNAVAILABLE,
      grpc.status.DEADLINE_EXCEEDED,
    ]) {
      jest.spyOn(service, "executeUnary").mockRejectedValueOnce(
        Object.assign(new Error("rpc failed"), {
          code,
          details:
            code === grpc.status.UNAVAILABLE ? "upstream down" : "timeout",
        }),
      );
      const result = await service.callJson(baseRequest(), httpFallback);
      expect(result).toEqual(httpResult);
    }
    expect(httpFallback).toHaveBeenCalledTimes(2);
    const l8Lines = logger.warning.mock.calls.filter((args) =>
      String(args[0]).includes("client fallback"),
    );
    expect(l8Lines).toHaveLength(2);
    expect(String(l8Lines[0]?.[0])).toContain(
      "path=/spring.user.UserInternalService/GetUserById",
    );
    expect(String(l8Lines[0]?.[0])).toContain("ok=true");
  });

  it("寻址失败时打 L6 WARNING（target=none）并按只读规则回退或抛 503", async () => {
    const { service, nacosService, logger } = createHarness();
    nacosService.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", healthy: true, enabled: true, metadata: {} },
    ]);
    const httpFallback = jest
      .fn()
      .mockResolvedValue({ code: 200, data: "http" });

    const readResult = await service.callJson(baseRequest(), httpFallback);
    expect(readResult).toEqual({ code: 200, data: "http" });
    expect(httpFallback).toHaveBeenCalledTimes(1);
    const l6Line = String(
      logger.warning.mock.calls.find((args) =>
        String(args[0]).includes("discovery failed"),
      )?.[0],
    );
    expect(l6Line).toContain("target=none");
    expect(l6Line).toContain("next=fallback_http");
    expect(l6Line).toContain("/spring.user.UserInternalService/GetUserById");

    const writeFallback = jest.fn();
    await expect(
      service.callJson(baseRequest({ idempotent: false }), writeFallback),
    ).rejects.toMatchObject({ status: 503 });
    expect(writeFallback).not.toHaveBeenCalled();
  });

  it("业务 NOT_FOUND 与 INVALID_ARGUMENT 不回退 HTTP，映射为原 HTTP 状态 BusinessException", async () => {
    const { service, logger } = createHarness();
    const httpFallback = jest.fn();
    jest
      .spyOn(service, "executeUnary")
      .mockRejectedValueOnce(
        Object.assign(new Error("5 NOT_FOUND: [404] 用户不存在"), {
          code: grpc.status.NOT_FOUND,
          details: "[404] 用户不存在",
        }),
      )
      .mockRejectedValueOnce(
        Object.assign(new Error("3 INVALID_ARGUMENT"), {
          code: grpc.status.INVALID_ARGUMENT,
          details: "[400] 参数错误",
        }),
      );

    await expect(
      service.callJson(baseRequest(), httpFallback),
    ).rejects.toMatchObject({
      status: 404,
      message: "用户不存在",
    });
    await expect(
      service.callJson(baseRequest(), httpFallback),
    ).rejects.toBeInstanceOf(BusinessException);
    expect(httpFallback).not.toHaveBeenCalled();
    expect(logger.error).toHaveBeenCalledTimes(2);
  });

  it("非幂等写接口即使 DEADLINE_EXCEEDED 或 UNAVAILABLE 也绝不回退 HTTP", async () => {
    const { service, logger } = createHarness();
    const httpFallback = jest.fn();
    jest.spyOn(service, "executeUnary").mockRejectedValue(
      Object.assign(new Error("4 DEADLINE_EXCEEDED: deadline exceeded"), {
        code: grpc.status.DEADLINE_EXCEEDED,
        details: "deadline exceeded",
      }),
    );

    await expect(
      service.callJson(baseRequest({ idempotent: false }), httpFallback),
    ).rejects.toMatchObject({ status: 504 });
    expect(httpFallback).not.toHaveBeenCalled();
    expect(
      logger.warning.mock.calls.filter((args) =>
        String(args[0]).includes("fallback=false"),
      ).length,
    ).toBeGreaterThan(0);
  });

  it("acceptedHttpStatuses=[409] 时 ALREADY_EXISTS 返回 409 结构而不抛错也不回退", async () => {
    const { service } = createHarness();
    const httpFallback = jest.fn();
    jest.spyOn(service, "executeUnary").mockRejectedValue(
      Object.assign(new Error("6 ALREADY_EXISTS"), {
        code: grpc.status.ALREADY_EXISTS,
        details: "[409] 账号已绑定",
      }),
    );

    const result = await service.callJson(
      baseRequest({ idempotent: false, acceptedHttpStatuses: [409] }),
      httpFallback,
    );
    expect(result).toEqual({ code: 409, msg: "账号已绑定", data: null });
    expect(httpFallback).not.toHaveBeenCalled();

    await expect(
      service.callJson(baseRequest({ idempotent: false }), httpFallback),
    ).rejects.toMatchObject({ status: 409, message: "账号已绑定" });
  });

  it("fallbackHttp=false 时不回退；回退本身失败时打 L8 ERROR 并抛原 HTTP 错误", async () => {
    const { service } = createHarness({
      "grpc.client.fallbackHttp": false,
    });
    jest.spyOn(service, "executeUnary").mockRejectedValue(
      Object.assign(new Error("unavailable"), {
        code: grpc.status.UNAVAILABLE,
      }),
    );
    const httpFallback = jest.fn();
    await expect(
      service.callJson(baseRequest(), httpFallback),
    ).rejects.toBeInstanceOf(BusinessException);
    expect(httpFallback).not.toHaveBeenCalled();

    const { service: service2, logger: logger2 } = createHarness();
    jest.spyOn(service2, "executeUnary").mockRejectedValue(
      Object.assign(new Error("unavailable"), {
        code: grpc.status.UNAVAILABLE,
      }),
    );
    const failingFallback = jest
      .fn()
      .mockRejectedValue(new Error("http fallback also down"));
    await expect(
      service2.callJson(baseRequest(), failingFallback),
    ).rejects.toThrow("http fallback also down");
    expect(
      logger2.error.mock.calls.some((args) =>
        String(args[0]).includes("ok=false"),
      ),
    ).toBe(true);
  });
});
