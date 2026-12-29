import { AsyncLocalStorage } from "async_hooks";
import * as grpc from "@grpc/grpc-js";
import { propagation } from "@opentelemetry/api";
import { ConfigService } from "@nestjs/config";
import { ClsService } from "nestjs-cls";
import { BusinessException } from "src/common/exceptions";
import { GrpcConstants, Messages } from "src/common/constants";
import { InternalTokenUtil } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { NacosService } from "src/module/common/nacos";
import { metricsRegistry } from "src/module/common/telemetry";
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

  it("按 target 复用缓存 Client，onModuleDestroy 统一关闭全部连接", async () => {
    const { service } = createHarness();
    const first = service.getOrCreateClient("10.0.0.1:18081");
    const again = service.getOrCreateClient("10.0.0.1:18081");
    const second = service.getOrCreateClient("10.0.0.2:18081");
    expect(first).toBe(again);
    expect(second).not.toBe(first);
    const closeSpy1 = jest.spyOn(first, "close");
    const closeSpy2 = jest.spyOn(second, "close");

    await service.onModuleDestroy();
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

  it("grpc.client.enabled=false 时直接走 HTTP 分支，未配置时默认 true 与 yaml 一致", async () => {
    const { service, nacosService } = createHarness({
      "grpc.client.enabled": "false",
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

    for (const value of ["1", "yes", undefined, true]) {
      const { service: s } = createHarness({ "grpc.client.enabled": value });
      expect(s.isClientEnabled()).toBe(true);
    }
    for (const value of ["false", "0", "no", "off", false]) {
      const { service: s } = createHarness({ "grpc.client.enabled": value });
      expect(s.isClientEnabled()).toBe(false);
    }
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

  it("寻址失败时打 L6 WARNING（reason=discovery_not_found），幂等与非幂等在开关开启时均回退，开关关闭抛 503", async () => {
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
    expect(l6Line).toContain("reason=discovery_not_found");
    expect(l6Line).toContain("next=fallback_http");
    expect(l6Line).toContain("/spring.user.UserInternalService/GetUserById");

    // 非幂等写在寻址失败（请求未发出）时同样允许回退 HTTP
    const writeFallback = jest
      .fn()
      .mockResolvedValue({ code: 200, data: "write-http" });
    await expect(
      service.callJson(baseRequest({ idempotent: false }), writeFallback),
    ).resolves.toEqual({ code: 200, data: "write-http" });
    expect(writeFallback).toHaveBeenCalledTimes(1);

    // Nacos 查询实例异常导致无目标时，非幂等写同样回退
    nacosService.getServiceInstances.mockRejectedValueOnce(
      new Error("nacos timeout"),
    );
    await expect(
      service.callJson(baseRequest({ idempotent: false }), writeFallback),
    ).resolves.toEqual({ code: 200, data: "write-http" });
    expect(writeFallback).toHaveBeenCalledTimes(2);

    // fallbackHttp=false 时非幂等寻址失败不回退，直接抛 503
    const { service: noFallbackService, nacosService: noFallbackNacos } =
      createHarness({
        "grpc.client.fallbackHttp": false,
      });
    noFallbackNacos.getServiceInstances.mockResolvedValue([
      { ip: "10.0.0.1", healthy: true, enabled: true, metadata: {} },
    ]);
    await expect(
      noFallbackService.callJson(
        baseRequest({ idempotent: false }),
        writeFallback,
      ),
    ).rejects.toMatchObject({ status: 503 });
    expect(writeFallback).toHaveBeenCalledTimes(2);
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

describe("GrpcClientService 补充回退、脱敏、缓存淘汰与指标分支", () => {
  it("RESOURCE_EXHAUSTED 幂等读可回退 HTTP，非幂等写不回退", async () => {
    const { service } = createHarness();
    const fallback = jest
      .fn()
      .mockResolvedValue({ code: 200, data: "http-ok" });
    jest.spyOn(service, "executeUnary").mockRejectedValue(
      Object.assign(new Error("8 RESOURCE_EXHAUSTED"), {
        code: grpc.status.RESOURCE_EXHAUSTED,
        details: "Message size exceeds limit at 10.1.1.1:18081",
      }),
    );

    const readRes = await service.callJson(baseRequest(), fallback);
    expect(readRes.data).toBe("http-ok");
    expect(fallback).toHaveBeenCalledTimes(1);

    await expect(
      service.callJson(baseRequest({ idempotent: false }), fallback),
    ).rejects.toMatchObject({ status: 429 });
    expect(fallback).toHaveBeenCalledTimes(1);

    const { service: noFb } = createHarness({
      "grpc.client.fallbackHttp": false,
    });
    jest.spyOn(noFb, "executeUnary").mockRejectedValue(
      Object.assign(new Error("8 RESOURCE_EXHAUSTED"), {
        code: grpc.status.RESOURCE_EXHAUSTED,
        details: "quota exceeded",
      }),
    );
    const noFbFallback = jest.fn();
    await expect(
      noFb.callJson(baseRequest(), noFbFallback),
    ).rejects.toMatchObject({ status: 429 });
    expect(noFbFallback).not.toHaveBeenCalled();
  });

  it("非幂等写在 UNAVAILABLE 与业务错误时不回退 HTTP，非幂等超时 message 不透传内网 IP 与 ECONNREFUSED", async () => {
    const { service, logger } = createHarness();
    const fallback = jest.fn();
    const secretDetails =
      "14 UNAVAILABLE: connect ECONNREFUSED 10.77.88.99:18081";
    jest.spyOn(service, "executeUnary").mockRejectedValue(
      Object.assign(new Error("14 UNAVAILABLE"), {
        code: grpc.status.UNAVAILABLE,
        details: secretDetails,
      }),
    );
    await expect(
      service.callJson(baseRequest({ idempotent: false }), fallback),
    ).rejects.toMatchObject({
      message: Messages.SERVICE_CALL_FAILED_RETRY_LATER("spring"),
    });
    expect(fallback).not.toHaveBeenCalled();
    // 原始 details 写入内部 logger 供排查
    expect(
      logger.warning.mock.calls.some((c) =>
        String(c[0]).includes("ECONNREFUSED 10.77.88.99"),
      ),
    ).toBe(true);

    jest.spyOn(service, "executeUnary").mockRejectedValueOnce(
      Object.assign(new Error("4 DEADLINE_EXCEEDED"), {
        code: grpc.status.DEADLINE_EXCEEDED,
        details: "deadline exceeded dialing 10.1.2.3:18081",
      }),
    );
    const deadlineError = await service
      .callJson(baseRequest({ idempotent: false }), fallback)
      .catch((err: unknown) => err as BusinessException);
    expect(deadlineError).toMatchObject({ status: 504 });
    expect(deadlineError.message).not.toContain("10.1.2.3");
    expect(deadlineError.message).not.toContain("ECONNREFUSED");
    expect(deadlineError.message).toBe(
      Messages.SERVICE_CALL_FAILED_RETRY_LATER("spring"),
    );
    expect(fallback).not.toHaveBeenCalled();

    // fallbackHttp=false 时幂等读遇 UNAVAILABLE 也不回退且脱敏
    const { service: strictService } = createHarness({
      "grpc.client.fallbackHttp": false,
    });
    jest.spyOn(strictService, "executeUnary").mockRejectedValueOnce(
      Object.assign(new Error("unavail"), {
        code: grpc.status.UNAVAILABLE,
        details: "socket hang up 192.168.1.55:18081 ECONNREFUSED",
      }),
    );
    const strictError = await strictService
      .callJson(baseRequest(), fallback)
      .catch((err: unknown) => err as BusinessException);
    expect(strictError.message).not.toContain("192.168.1.55");
    expect(strictError.message).not.toContain("ECONNREFUSED");
    expect(strictError.message).not.toContain("socket hang up");
  });

  it("本地方法描述加载失败两种分支均抛 502 安全文案并记 internal 指标", async () => {
    const { service, logger } = createHarness();
    await expect(
      service.callJson(
        baseRequest({ serviceFullName: "no.such.Service" }),
        jest.fn(),
      ),
    ).rejects.toMatchObject({ status: 502 });
    await expect(
      service.callJson(baseRequest({ rpcName: "NotExistRpc" }), jest.fn()),
    ).rejects.toMatchObject({ status: 502 });
    expect(
      logger.error.mock.calls.filter((c) =>
        String(c[0]).includes("LOCAL_LOAD_ERROR"),
      ),
    ).toHaveLength(2);

    expect(
      service.getMethodDefinition(
        "spring.user.UserInternalService",
        "GetUserById",
      ),
    ).toBeDefined();
    expect(() => service.getMethodDefinition("no.such.Service", "X")).toThrow(
      /service not found/,
    );
    expect(() =>
      service.getMethodDefinition("spring.user.UserInternalService", "NoRpc"),
    ).toThrow(/method not found/);
  });

  it("executeUnary 对回调 error 执行 reject，对 undefined 响应值解析为空对象", async () => {
    const { service } = createHarness();
    const methodDef = service.getMethodDefinition(
      "spring.user.UserInternalService",
      "GetUserById",
    );
    const rpcError = Object.assign(new Error("rpc failed"), {
      code: grpc.status.INTERNAL,
    });
    const makeUnary = jest
      .fn()
      .mockImplementationOnce((_m, _s, _d, _p, _md, _o, cb) => cb(rpcError))
      .mockImplementationOnce((_m, _s, _d, _p, _md, _o, cb) =>
        cb(null, undefined),
      );
    jest.spyOn(service, "getOrCreateClient").mockReturnValue({
      makeUnaryRequest: makeUnary,
    } as unknown as grpc.Client);
    await expect(
      service.executeUnary("t:1", methodDef, {}, new grpc.Metadata(), 1000),
    ).rejects.toBe(rpcError);
    await expect(
      service.executeUnary("t:1", methodDef, {}, new grpc.Metadata(), 1000),
    ).resolves.toEqual({});
  });

  it("buildMetadata 在无用户上下文时生成系统调用令牌并跳过空可选项与非字符串自定义头", async () => {
    const { service, tokenUtil } = createHarness();
    const md = await service.buildMetadata(
      baseRequest({
        headers: { "x-num": 123 as unknown as string, "x-ok": "yes" },
      }),
    );
    expect(tokenUtil.generateInternalToken).toHaveBeenCalledWith(-1, "nestjs");
    expect(md.get("x-user-id")).toEqual(["0"]);
    expect(md.get("x-username")).toEqual(["system"]);
    expect(md.get("x-session-id")).toEqual([]);
    expect(md.get("x-num")).toEqual([]);
    expect(md.get("x-ok")).toEqual(["yes"]);
  });

  it("消息长度默认 32 MiB 且支持配置覆盖，resolveTarget 在查询异常时抛寻址错误", async () => {
    const { service } = createHarness();
    expect(
      service.getMaxMessageLength(GrpcConstants.CONFIG_CLIENT_MAX_MESSAGE_SIZE),
    ).toBe(32 * 1024 * 1024);
    const opts = (
      service as unknown as { buildChannelOptions(): Record<string, number> }
    ).buildChannelOptions();
    expect(opts["grpc.max_receive_message_length"]).toBe(33554432);
    expect(opts["grpc.max_send_message_length"]).toBe(33554432);

    const { service: custom } = createHarness({
      [GrpcConstants.CONFIG_CLIENT_MAX_MESSAGE_SIZE]: 64 * 1024 * 1024,
    });
    expect(
      custom.getMaxMessageLength(GrpcConstants.CONFIG_CLIENT_MAX_MESSAGE_SIZE),
    ).toBe(67108864);

    const { service: failing, nacosService: failingNacos } = createHarness();
    failingNacos.getServiceInstances.mockRejectedValueOnce(
      new Error("nacos err"),
    );
    await expect(failing.resolveTarget("spring")).rejects.toThrow(
      /nacos lookup failed/,
    );
  });

  it("寻址刷新时关闭不在健康列表的旧 target 客户端并保留活跃客户端，闲置超 10 分钟连接也被清理", async () => {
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
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "18082" },
      },
    ]);
    // 先让 service 解析出两个目标，关联到 spring 服务
    await service.resolveTarget("spring");
    const keep = service.getOrCreateClient("10.0.0.1:18081");
    const stale = service.getOrCreateClient("10.0.0.2:18082");
    const keepClose = jest.spyOn(keep, "close");
    const staleClose = jest.spyOn(stale, "close");
    // 刷新一次使两个已缓存连接均记录归属 service
    await service.resolveTarget("spring");

    // 实例列表刷新后 10.0.0.2 下线
    nacosService.getServiceInstances.mockResolvedValue([
      {
        ip: "10.0.0.1",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "18081" },
      },
    ]);
    const resolved = await service.resolveTarget("spring");
    expect(resolved.target).toBe("10.0.0.1:18081");
    expect(staleClose).toHaveBeenCalledTimes(1);
    expect(keepClose).not.toHaveBeenCalled();
    expect(service.getOrCreateClient("10.0.0.1:18081")).toBe(keep);

    // 闲置过期连接清理（含 close 抛错容错分支），仅 idle 连接过期不影响刚刷新的 keep
    const idle = service.getOrCreateClient("10.0.0.9:18089");
    const idleClose = jest.spyOn(idle, "close").mockImplementation(() => {
      throw new Error("close fail");
    });
    await service.resolveTarget("spring");
    service.pruneClients("other-service", [], Date.now() + 1000);
    expect(keepClose).not.toHaveBeenCalled();
    // 手动推进 now 模拟超过 10 分钟未使用
    const future = Date.now() + GrpcConstants.CHANNEL_IDLE_TIMEOUT_MS + 10_000;
    service.pruneClients(undefined, undefined, future);
    expect(idleClose).toHaveBeenCalledTimes(1);
    expect(keepClose).toHaveBeenCalledTimes(1);
    keepClose.mockClear();

    // 寻址结果为空时旧连接也被清理（此处 keep 已被闲置清理移除，先重建再验证空列表清理）
    const keep2 = service.getOrCreateClient("10.0.0.1:18081");
    const keep2Close = jest.spyOn(keep2, "close");
    await service.resolveTarget("spring");
    nacosService.getServiceInstances.mockResolvedValue([]);
    await expect(service.resolveTarget("spring")).rejects.toThrow(
      /no healthy instance/,
    );
    expect(keep2Close).toHaveBeenCalledTimes(1);

    // onModuleDestroy 对 close 抛错的连接容错
    const errClient = service.getOrCreateClient("10.0.0.10:18090");
    jest.spyOn(errClient, "close").mockImplementation(() => {
      throw new Error("close fail");
    });
    await expect(service.onModuleDestroy()).resolves.toBeUndefined();
  });

  it("客户端 5 个专属指标准确命名注册到 metricsRegistry，标签与计数及联动 clientRequests 正确", async () => {
    const svcName = "grpc-metric-check";
    const expectedRpcPath = "/spring.user.UserInternalService/GetUserById";
    const { service, nacosService } = createHarness();
    jest.spyOn(service, "executeUnary").mockResolvedValue({ data: { ok: 1 } });
    await service.callJson(baseRequest({ serviceName: svcName }), jest.fn());

    jest.spyOn(service, "executeUnary").mockRejectedValueOnce(
      Object.assign(new Error("unavail"), {
        code: grpc.status.UNAVAILABLE,
        details: "down at 10.0.0.8",
      }),
    );
    const httpFallback = jest.fn().mockResolvedValue({ code: 200, data: "fb" });
    await service.callJson(baseRequest({ serviceName: svcName }), httpFallback);

    // 寻址失败也记一次 failure / unavailable
    nacosService.getServiceInstances.mockResolvedValueOnce([]);
    await service.callJson(baseRequest({ serviceName: svcName }), httpFallback);

    const names = [
      "mix_grpc_client_requests_total",
      "mix_grpc_client_request_duration_seconds",
      "mix_grpc_fallback_total",
      "mix_grpc_server_requests_total",
      "mix_grpc_server_request_duration_seconds",
    ];
    for (const name of names) {
      expect(metricsRegistry.getSingleMetric(name)).toBeDefined();
    }

    const clientMetric = await metricsRegistry
      .getSingleMetric("mix_grpc_client_requests_total")
      ?.get();
    const findVal = (code: string): number =>
      clientMetric?.values.find(
        (v) =>
          v.labels.target_service === svcName &&
          v.labels.rpc_method === expectedRpcPath &&
          v.labels.grpc_code === code,
      )?.value ?? 0;
    expect(findVal("ok")).toBe(1);
    expect(findVal("unavailable")).toBe(2);

    const fallbackMetric = await metricsRegistry
      .getSingleMetric("mix_grpc_fallback_total")
      ?.get();
    const fallbackVal =
      fallbackMetric?.values.find(
        (v) =>
          v.labels.target_service === svcName &&
          v.labels.rpc_method === expectedRpcPath,
      )?.value ?? 0;
    expect(fallbackVal).toBe(2);

    // 联动指标 method="gRPC" outcome=success/failure 有写入
    const linkMetric = await metricsRegistry
      .getSingleMetric("mix_client_requests_total")
      ?.get();
    const linkSuccess =
      linkMetric?.values.find(
        (v) =>
          v.labels.target_service === svcName &&
          v.labels.method === "gRPC" &&
          v.labels.outcome === "success",
      )?.value ?? 0;
    const linkFailure =
      linkMetric?.values.find(
        (v) =>
          v.labels.target_service === svcName &&
          v.labels.method === "gRPC" &&
          v.labels.outcome === "failure",
      )?.value ?? 0;
    expect(linkSuccess).toBe(1);
    expect(linkFailure).toBe(2);

    const text = await metricsRegistry.metrics();
    expect(text).toContain("mix_grpc_client_requests_total{");
    expect(text).toContain("mix_grpc_fallback_total{");
    expect(text).toContain("mix_grpc_client_request_duration_seconds_bucket{");
    expect(text).not.toContain(
      "mix_grpc_client_request_duration_seconds_seconds",
    );
    expect(text).not.toContain("mix_grpc_client_requests_total_total");
  });
});

describe("GrpcClientService 在途引用、pendingClose 健康恢复与停机", () => {
  interface FakeUnaryClient {
    client: grpc.Client;
    close: jest.Mock;
    complete: () => void;
  }

  function seedFakeClient(
    service: GrpcClientService,
    target: string,
  ): FakeUnaryClient {
    let reply:
      | ((err: grpc.ServiceError | null, value?: unknown) => void)
      | undefined;
    const close = jest.fn();
    const client = {
      close,
      makeUnaryRequest: jest.fn(
        (
          _path: unknown,
          _ser: unknown,
          _des: unknown,
          _payload: unknown,
          _md: unknown,
          _opts: unknown,
          cb: (err: grpc.ServiceError | null, value?: unknown) => void,
        ): void => {
          reply = cb;
        },
      ),
    } as unknown as grpc.Client;
    const internals = service as unknown as {
      clients: Map<string, grpc.Client>;
      clientLastUsedAt: Map<string, number>;
    };
    internals.clients.set(target, client);
    internals.clientLastUsedAt.set(target, Date.now());
    return {
      client,
      close,
      complete: (): void => reply?.(null, {}),
    };
  }

  it("在途请求未完成时淘汰延迟关闭并在释放后关闭", async () => {
    const { service } = createHarness();
    const target = "10.0.0.1:18081";
    const { close, complete } = seedFakeClient(service, target);
    const methodDef = service.getMethodDefinition(
      "spring.user.UserInternalService",
      "GetUserById",
    );

    const pending = service.executeUnary(
      target,
      methodDef,
      {},
      new grpc.Metadata(),
      2000,
    );
    service.pruneClients(
      undefined,
      undefined,
      Date.now() + GrpcConstants.CHANNEL_IDLE_TIMEOUT_MS + 1000,
    );
    expect(close).not.toHaveBeenCalled();

    complete();
    await expect(pending).resolves.toEqual({});
    expect(close).toHaveBeenCalledTimes(1);
  });

  it("pendingClose 标记后 target 恢复健康时清理标记不误关复用连接", async () => {
    const { service, nacosService } = createHarness();
    const target = "10.0.0.1:18081";
    const {
      client: cachedClient,
      close,
      complete,
    } = seedFakeClient(service, target);
    const methodDef = service.getMethodDefinition(
      "spring.user.UserInternalService",
      "GetUserById",
    );
    nacosService.getServiceInstances.mockResolvedValue([
      {
        ip: "10.0.0.1",
        healthy: true,
        enabled: true,
        metadata: { grpc_port: "18081" },
      },
    ]);
    await service.resolveTarget("spring");

    const firstCall = service.executeUnary(
      target,
      methodDef,
      {},
      new grpc.Metadata(),
      2000,
    );
    nacosService.getServiceInstances.mockResolvedValueOnce([]);
    await expect(service.resolveTarget("spring")).rejects.toThrow(
      /no healthy instance/,
    );
    expect(close).not.toHaveBeenCalled();

    // target 恢复健康后重新进入健康列表，pendingClose 标记被清理
    const resolved = await service.resolveTarget("spring");
    expect(resolved.target).toBe(target);
    complete();
    await expect(firstCall).resolves.toEqual({});

    expect(close).not.toHaveBeenCalled();
    expect(service.getOrCreateClient(target)).toBe(cachedClient);

    // getOrCreateClient 复用路径同样清除 pendingClose 标记
    const secondCall = service.executeUnary(
      target,
      methodDef,
      {},
      new grpc.Metadata(),
      2000,
    );
    service.pruneClients(
      undefined,
      undefined,
      Date.now() + GrpcConstants.CHANNEL_IDLE_TIMEOUT_MS + 1000,
    );
    expect(close).not.toHaveBeenCalled();
    expect(service.getOrCreateClient(target)).toBe(cachedClient);
    complete();
    await expect(secondCall).resolves.toEqual({});
    expect(close).not.toHaveBeenCalled();
  });

  it("executeUnary 同步抛错时释放 inFlight 计数并拒绝 Promise", async () => {
    const { service } = createHarness();
    const target = "10.0.0.2:18082";
    const { client, close } = seedFakeClient(service, target);
    const methodDef = service.getMethodDefinition(
      "spring.user.UserInternalService",
      "GetUserById",
    );
    jest.spyOn(client, "makeUnaryRequest").mockImplementation(((): never => {
      throw new Error("sync rpc failure");
    }) as never);

    await expect(
      service.executeUnary(target, methodDef, {}, new grpc.Metadata(), 1000),
    ).rejects.toThrow("sync rpc failure");

    // 若 inFlight 泄漏为 1，下面闲置淘汰只会标记延迟关闭而不会立即 close
    service.pruneClients(
      undefined,
      undefined,
      Date.now() + GrpcConstants.CHANNEL_IDLE_TIMEOUT_MS + 1000,
    );
    expect(close).toHaveBeenCalledTimes(1);
  });

  it("onModuleDestroy 在途连接等待释放关闭并清空缓存", async () => {
    const { service } = createHarness();
    const busyTarget = "10.0.0.3:18083";
    const idleTarget = "10.0.0.4:18084";
    const busy = seedFakeClient(service, busyTarget);
    const idle = seedFakeClient(service, idleTarget);
    const methodDef = service.getMethodDefinition(
      "spring.user.UserInternalService",
      "GetUserById",
    );

    const pending = service.executeUnary(
      busyTarget,
      methodDef,
      {},
      new grpc.Metadata(),
      2000,
    );
    const destroying = service.onModuleDestroy();
    expect(idle.close).toHaveBeenCalledTimes(1);
    expect(busy.close).not.toHaveBeenCalled();

    busy.complete();
    await expect(pending).resolves.toEqual({});
    await expect(destroying).resolves.toBeUndefined();
    expect(busy.close).toHaveBeenCalledTimes(1);
  });

  it("onModuleDestroy 在途请求超时不返回时按超时兜底关闭且不死等", async () => {
    const { service } = createHarness();
    const target = "10.0.0.5:18085";
    const { close } = seedFakeClient(service, target);
    const methodDef = service.getMethodDefinition(
      "spring.user.UserInternalService",
      "GetUserById",
    );

    let timeoutCallback: (() => void) | undefined;
    const timeoutSpy = jest.spyOn(global, "setTimeout").mockImplementation(((
      cb: () => void,
    ): NodeJS.Timeout => {
      timeoutCallback = cb;
      return { unref: jest.fn() } as unknown as NodeJS.Timeout;
    }) as typeof setTimeout);
    const clearTimeoutSpy = jest
      .spyOn(global, "clearTimeout")
      .mockImplementation(() => {});

    void service.executeUnary(
      target,
      methodDef,
      {},
      new grpc.Metadata(),
      60000,
    );
    const destroying = service.onModuleDestroy();
    expect(close).not.toHaveBeenCalled();

    timeoutCallback?.();
    await expect(destroying).resolves.toBeUndefined();
    expect(close).toHaveBeenCalledTimes(1);
    expect(clearTimeoutSpy).toHaveBeenCalled();
    expect(timeoutSpy).toHaveBeenCalledWith(
      expect.any(Function),
      GrpcConstants.SHUTDOWN_TIMEOUT_MS,
    );
  });
});

describe("GrpcClientService 跨目标重试", () => {
  function mockHealthyGrpcTargets(
    nacosService: { getServiceInstances: jest.Mock },
    ports: string[],
  ): string[] {
    nacosService.getServiceInstances.mockResolvedValue(
      ports.map((port, idx) => ({
        ip: `10.10.0.${idx + 1}`,
        port: 8081,
        healthy: true,
        enabled: true,
        metadata: { grpc_port: port },
      })),
    );
    return ports.map((port, idx) => `10.10.0.${idx + 1}:${port}`);
  }

  function grpcError(code: grpc.status, details: string): Error {
    return Object.assign(new Error(details), { code, details });
  }

  it("resolveTargets 按轮询起点返回轮转后的全部健康候选目标，resolveTarget 返回首个候选", async () => {
    const { service, nacosService } = createHarness();
    const expected = mockHealthyGrpcTargets(nacosService, ["18081", "18082"]);

    const firstBatch = await service.resolveTargets("spring");
    const secondBatch = await service.resolveTargets("spring");
    expect(firstBatch.map((item) => item.target)).toEqual(expected);
    expect(secondBatch.map((item) => item.target)).toEqual([
      expected[1],
      expected[0],
    ]);

    const single = await service.resolveTarget("spring");
    expect(single).toEqual({ target: expected[0] });
  });

  it("首目标 UNAVAILABLE 时切换第二目标成功且不触发 HTTP fallback，fallbackHttp=false 也生效", async () => {
    for (const fallbackHttp of [true, false]) {
      const { service, nacosService } = createHarness({
        "grpc.client.fallbackHttp": fallbackHttp,
      });
      const targets = mockHealthyGrpcTargets(nacosService, ["18081", "18082"]);
      const executeSpy = jest
        .spyOn(service, "executeUnary")
        .mockImplementation(async (target: string) => {
          if (target === targets[0]) {
            throw grpcError(grpc.status.UNAVAILABLE, "connection refused");
          }
          return { data: { id: 7, name: "second-node" } };
        });
      const httpFallback = jest.fn();

      const result = await service.callJson(baseRequest(), httpFallback);

      expect(result.code).toBe(200);
      expect(result.data).toEqual(
        expect.objectContaining({ id: 7, name: "second-node" }),
      );
      expect(executeSpy).toHaveBeenCalledTimes(2);
      expect(executeSpy.mock.calls.map((args) => args[0])).toEqual(targets);
      expect(httpFallback).not.toHaveBeenCalled();
    }
  });

  it("非幂等写首目标瞬时失败不切换第二目标也不回退 HTTP", async () => {
    for (const code of [
      grpc.status.UNAVAILABLE,
      grpc.status.DEADLINE_EXCEEDED,
      grpc.status.RESOURCE_EXHAUSTED,
    ]) {
      const { service, nacosService } = createHarness();
      const targets = mockHealthyGrpcTargets(nacosService, ["18081", "18082"]);
      const executeSpy = jest
        .spyOn(service, "executeUnary")
        .mockRejectedValue(grpcError(code, "write transient failure"));
      const httpFallback = jest.fn();

      await expect(
        service.callJson(baseRequest({ idempotent: false }), httpFallback),
      ).rejects.toBeInstanceOf(BusinessException);

      expect(executeSpy).toHaveBeenCalledTimes(1);
      expect(executeSpy.mock.calls[0]?.[0]).toBe(targets[0]);
      expect(httpFallback).not.toHaveBeenCalled();
    }
  });

  it("所有候选目标幂等瞬时失败时每个目标只尝试一次，HTTP fallback 只调用一次且指标只增一次", async () => {
    const svcName = "spring-failover-metric";
    const rpcPath = "/spring.user.UserInternalService/GetUserById";
    const { service, nacosService } = createHarness();
    const targets = mockHealthyGrpcTargets(nacosService, [
      "18081",
      "18082",
      "18083",
    ]);
    const codes = [
      grpc.status.UNAVAILABLE,
      grpc.status.DEADLINE_EXCEEDED,
      grpc.status.RESOURCE_EXHAUSTED,
    ];
    let callIdx = 0;
    const executeSpy = jest
      .spyOn(service, "executeUnary")
      .mockImplementation(async () => {
        const code = codes[callIdx] ?? grpc.status.UNAVAILABLE;
        callIdx += 1;
        throw grpcError(code, `target ${callIdx} down`);
      });
    const httpResult = { code: 200, msg: "success", data: { from: "http" } };
    const httpFallback = jest.fn().mockResolvedValue(httpResult);

    const readCounter = async (): Promise<number> => {
      const metric = await metricsRegistry
        .getSingleMetric("mix_grpc_fallback_total")
        ?.get();
      return (
        metric?.values.find(
          (v) =>
            v.labels.target_service === svcName &&
            v.labels.rpc_method === rpcPath,
        )?.value ?? 0
      );
    };
    const fallbackBefore = await readCounter();

    const result = await service.callJson(
      baseRequest({ serviceName: svcName, idempotent: true }),
      httpFallback,
    );

    expect(result).toEqual(httpResult);
    expect(httpFallback).toHaveBeenCalledTimes(1);
    expect(executeSpy).toHaveBeenCalledTimes(3);
    expect(executeSpy.mock.calls.map((args) => args[0])).toEqual(targets);
    expect(await readCounter()).toBe(fallbackBefore + 1);

    // fallbackHttp=false 时跨目标重试仍执行完全部候选，但最终不回退 HTTP
    const { service: noFbService, nacosService: noFbNacos } = createHarness({
      "grpc.client.fallbackHttp": false,
    });
    const noFbTargets = mockHealthyGrpcTargets(noFbNacos, ["18081", "18082"]);
    const noFbExecute = jest
      .spyOn(noFbService, "executeUnary")
      .mockRejectedValue(grpcError(grpc.status.UNAVAILABLE, "still down"));
    const noFbHttp = jest.fn();
    await expect(
      noFbService.callJson(baseRequest(), noFbHttp),
    ).rejects.toMatchObject({ status: 503 });
    expect(noFbExecute).toHaveBeenCalledTimes(2);
    expect(noFbExecute.mock.calls.map((args) => args[0])).toEqual(noFbTargets);
    expect(noFbHttp).not.toHaveBeenCalled();
  });

  it("业务错误码与非瞬时错误码不切换第二目标也不回退 HTTP", async () => {
    const cases: Array<{ code: grpc.status; httpStatus: number }> = [
      { code: grpc.status.INVALID_ARGUMENT, httpStatus: 400 },
      { code: grpc.status.UNAUTHENTICATED, httpStatus: 401 },
      { code: grpc.status.PERMISSION_DENIED, httpStatus: 403 },
      { code: grpc.status.NOT_FOUND, httpStatus: 404 },
      { code: grpc.status.INTERNAL, httpStatus: 502 },
    ];
    for (const item of cases) {
      const { service, nacosService } = createHarness();
      mockHealthyGrpcTargets(nacosService, ["18081", "18082"]);
      const executeSpy = jest
        .spyOn(service, "executeUnary")
        .mockRejectedValue(grpcError(item.code, "biz failure"));
      const httpFallback = jest.fn();

      await expect(
        service.callJson(baseRequest(), httpFallback),
      ).rejects.toMatchObject({ status: item.httpStatus });
      expect(executeSpy).toHaveBeenCalledTimes(1);
      expect(httpFallback).not.toHaveBeenCalled();
    }

    // acceptedHttpStatuses 命中的业务码同样不切换目标
    const { service, nacosService } = createHarness();
    mockHealthyGrpcTargets(nacosService, ["18081", "18082"]);
    const executeSpy = jest
      .spyOn(service, "executeUnary")
      .mockRejectedValue(grpcError(grpc.status.ALREADY_EXISTS, "[409] 已存在"));
    const httpFallback = jest.fn();
    const accepted = await service.callJson(
      baseRequest({ acceptedHttpStatuses: [409] }),
      httpFallback,
    );
    expect(accepted).toEqual({ code: 409, msg: "已存在", data: null });
    expect(executeSpy).toHaveBeenCalledTimes(1);
    expect(httpFallback).not.toHaveBeenCalled();
  });
});
