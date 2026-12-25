import { AsyncLocalStorage } from "async_hooks";
import * as grpc from "@grpc/grpc-js";
import { ConfigService } from "@nestjs/config";
import { ClsService } from "nestjs-cls";
import { GrpcConstants, Messages } from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { InternalTokenUtil } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { NacosService } from "src/module/common/nacos";
import {
  fromProtoMessage,
  getGrpcPackageDefinition,
  toProtoMessage,
} from "./grpcCodec";
import type { GrpcWireMessage } from "./grpc.interface";
import { GrpcHandlerRegistry } from "./grpc.registry";
import { GrpcServerService } from "./grpc.server.service";
import { metricsRegistry } from "src/module/common/telemetry";

const NESTJS_SERVICE_RPCS: Array<[string, string]> = [
  ["nestjs.log.LogInternalService", "SyncApiLogs"],
  ["nestjs.log.LogInternalService", "GetApiAverageSpeed"],
  ["nestjs.log.LogInternalService", "GetCalledCount"],
  ["nestjs.log.LogInternalService", "SyncArticleLogs"],
  ["nestjs.log.LogInternalService", "GetSearchHistory"],
  ["nestjs.log.LogInternalService", "GetArticleViewDistribution"],
  ["nestjs.log.LogInternalService", "GetSearchKeywords"],
  ["nestjs.log.LogInternalService", "SyncLogDeletions"],
  ["nestjs.tool.ToolInternalService", "ListMongodbCollections"],
  ["nestjs.tool.ToolInternalService", "QueryMongodb"],
  ["nestjs.tool.ToolInternalService", "AggregateMongodb"],
  ["nestjs.tool.ToolInternalService", "GetSqlTables"],
  ["nestjs.tool.ToolInternalService", "ExecuteSqlQuery"],
  ["nestjs.message.MessageInternalService", "SendEmailCode"],
  ["nestjs.message.MessageInternalService", "SendSmsCode"],
  ["nestjs.file.FileInternalService", "UploadFile"],
];

function registerAllNestjsRpcs(registry: GrpcHandlerRegistry): void {
  for (const [serviceFullName, rpcName] of NESTJS_SERVICE_RPCS) {
    registry.register(rpcName, async () => null, undefined, serviceFullName);
  }
}

const RPC_PATH = "/nestjs.log.LogInternalService/GetCalledCount";
const SEARCH_RPC_PATH = "/nestjs.log.LogInternalService/GetSearchHistory";
const MONGO_RPC_PATH = "/nestjs.tool.ToolInternalService/QueryMongodb";
const EMAIL_RPC_PATH = "/nestjs.message.MessageInternalService/SendEmailCode";

interface HarnessOptions {
  accessLog?: boolean;
  enabled?: boolean;
}

function createHarness(options: HarnessOptions = {}) {
  const configValues: Record<string, unknown> = {
    "server.serviceName": "nestjs",
    "grpc.server.port": 18083,
    "grpc.server.enabled": options.enabled ?? true,
    "grpc.server.accessLog": options.accessLog ?? true,
  };
  const configService = {
    get: jest.fn((key: string) => configValues[key]),
  };
  const tokenUtil = {
    validateInternalToken: jest
      .fn()
      .mockImplementation(async (token: string) => {
        if (token === "fake-spring-token") {
          return { userId: 42, serviceName: "spring", tokenType: "internal" };
        }
        if (token === "fake-system-token") {
          return { userId: -1, serviceName: "gozero", tokenType: "internal" };
        }
        if (token === "fake-expired-token") {
          throw BusinessException.unauthorized(Messages.INTERNAL_TOKEN_EXPIRED);
        }
        throw BusinessException.unauthorized(Messages.INTERNAL_TOKEN_INVALID);
      }),
  };
  const logger = {
    info: jest.fn(),
    warning: jest.fn(),
    error: jest.fn(),
    debug: jest.fn(),
  };
  const nacosService = {
    setGrpcPort: jest.fn().mockResolvedValue(undefined),
  };
  const cls = new ClsService(new AsyncLocalStorage());
  const registry = new GrpcHandlerRegistry();
  const service = new GrpcServerService(
    configService as unknown as ConfigService,
    nacosService as unknown as NacosService,
    tokenUtil as unknown as InternalTokenUtil,
    logger as unknown as LoggerService,
    cls,
    registry,
  );
  return {
    service,
    registry,
    cls,
    logger,
    nacosService,
    tokenUtil,
    configValues,
  };
}

function invokeUnary(
  handler: grpc.handleUnaryCall<GrpcWireMessage, GrpcWireMessage>,
  headers: Record<string, string>,
  request: GrpcWireMessage = {},
): Promise<{ error: grpc.ServiceError | null; value?: GrpcWireMessage }> {
  return new Promise((resolve) => {
    const metadata = new grpc.Metadata();
    for (const [key, value] of Object.entries(headers)) {
      metadata.set(key, value);
    }
    const call = {
      metadata,
      request,
      getPeer: () => "10.1.2.3:54321",
    } as unknown as grpc.ServerUnaryCall<GrpcWireMessage, GrpcWireMessage>;
    handler(call, (error, value) => {
      resolve({
        error: (error as grpc.ServiceError | null) ?? null,
        value: value ?? undefined,
      });
    });
  });
}

/**
 * 用方法描述符的序列化器把服务端 plain 响应做真实二进制编解码并还原业务对象
 */
function decodeServerResponse(
  rpcPath: string,
  responseFullName: string,
  value: GrpcWireMessage | undefined,
): Record<string, unknown> {
  const pkg = getGrpcPackageDefinition();
  const [serviceFull = "", methodName = ""] = rpcPath.slice(1).split("/");
  const serviceDef = pkg[serviceFull] as unknown as Record<
    string,
    | {
        responseSerialize: (obj: Record<string, unknown>) => Buffer;
        responseDeserialize: (buf: Buffer) => Record<string, unknown>;
      }
    | undefined
  >;
  const method = serviceDef[methodName];
  if (!method) {
    throw new Error(`method not found: ${rpcPath}`);
  }
  const buf = method.responseSerialize(value ?? {});
  return fromProtoMessage(responseFullName, method.responseDeserialize(buf));
}

afterEach(() => {
  jest.restoreAllMocks();
});

describe("GrpcServerService unary 包装器", () => {
  it("合法令牌把强类型请求参数传给业务并编码强类型响应，content 内部键不转换，且打 L9 成功日志", async () => {
    const { service, logger } = createHarness();
    const businessFn = jest.fn().mockResolvedValue({
      keywords: ["go", "java"],
    });
    const handler = service.createUnaryHandler(SEARCH_RPC_PATH, businessFn);

    const { error, value } = await invokeUnary(
      handler,
      { "internal-token": "Bearer fake-spring-token" },
      { user_id: "42" },
    );

    expect(error).toBeNull();
    expect(businessFn.mock.calls[0]?.[0]).toEqual({ user_id: "42" });
    expect(businessFn.mock.calls[0]?.[1]).toBeUndefined();
    const decoded = decodeServerResponse(
      SEARCH_RPC_PATH,
      "nestjs.log.GetSearchHistoryResponse",
      value,
    );
    expect(decoded).toEqual({ data: { keywords: ["go", "java"] } });
    expect(logger.info).toHaveBeenCalledTimes(1);
    const logLine = String(logger.info.mock.calls[0]?.[0]);
    expect(logLine).toContain(SEARCH_RPC_PATH);
    expect(logLine).toContain("code=OK");
    expect(logLine).toContain("peer=10.1.2.3:54321");
    expect(logger.warning).not.toHaveBeenCalled();
    expect(logger.error).not.toHaveBeenCalled();
  });

  it("body 内 map<string, Value> 与响应 Value 数组经真实二进制编解码保持原生 JS 值", async () => {
    const { service } = createHarness();
    const pkg = getGrpcPackageDefinition();
    const toolSvc = pkg["nestjs.tool.ToolInternalService"] as unknown as Record<
      string,
      grpc.MethodDefinition<Record<string, unknown>, Record<string, unknown>>
    >;
    const md = toolSvc.QueryMongodb as grpc.MethodDefinition<
      Record<string, unknown>,
      Record<string, unknown>
    >;
    const filter = {
      action: "view",
      zero: 0,
      fals: false,
      nested: { a: [1, "x"] },
    };
    const wireReq = toProtoMessage("nestjs.tool.QueryMongodbRequest", {
      body: { collection_name: "apilogs", filter, limit: 3 },
    });
    const decodedWireReq = md.requestDeserialize(md.requestSerialize(wireReq));

    const businessFn = jest
      .fn()
      .mockResolvedValue([
        { _id: "doc1", count: 0, active: false, tags: ["a"] },
      ]);
    const handler = service.createUnaryHandler(MONGO_RPC_PATH, businessFn);
    const { error, value } = await invokeUnary(
      handler,
      { "internal-token": "Bearer fake-spring-token" },
      decodedWireReq,
    );

    expect(error).toBeNull();
    expect(businessFn.mock.calls[0]?.[0]).toEqual({});
    expect(businessFn.mock.calls[0]?.[1]).toEqual({
      collection_name: "apilogs",
      filter,
      limit: 3,
    });
    const decodedResp = decodeServerResponse(
      MONGO_RPC_PATH,
      "nestjs.tool.QueryMongodbResponse",
      value,
    );
    expect(decodedResp.data).toEqual([
      { _id: "doc1", count: 0, active: false, tags: ["a"] },
    ]);
  });

  it("空 Response 消息或业务返回 null 时返回空 wire 对象不抛错", async () => {
    const { service } = createHarness();
    const emailHandler = service.createUnaryHandler(
      EMAIL_RPC_PATH,
      async () => null,
    );
    const r1 = await invokeUnary(emailHandler, {
      "internal-token": "Bearer fake-spring-token",
    });
    expect(r1.error).toBeNull();
    expect(r1.value).toEqual({});

    const nullDataHandler = service.createUnaryHandler(
      RPC_PATH,
      async () => null,
    );
    const r2 = await invokeUnary(nullDataHandler, {
      "internal-token": "Bearer fake-spring-token",
    });
    expect(r2.error).toBeNull();
    expect(r2.value).toEqual({});
  });

  it("缺少 internal-token 返回 UNAUTHENTICATED 并打 L12，不泄露令牌且不进业务", async () => {
    const { service, logger } = createHarness();
    const businessFn = jest.fn();
    const handler = service.createUnaryHandler(RPC_PATH, businessFn);

    const { error } = await invokeUnary(handler, {});

    expect(error?.code).toBe(grpc.status.UNAUTHENTICATED);
    expect(error?.details).toContain("[401]");
    expect(businessFn).not.toHaveBeenCalled();
    expect(logger.warning).toHaveBeenCalledTimes(1);
    const line = String(logger.warning.mock.calls[0]?.[0]);
    expect(line).toContain("reason=missing");
    expect(line).toContain(RPC_PATH);
  });

  it("支持从 x-internal-token 读取令牌，伪造或过期令牌返回 UNAUTHENTICATED 且日志不含 token 原文", async () => {
    const { service, logger } = createHarness();
    const handler = service.createUnaryHandler(
      RPC_PATH,
      jest.fn().mockResolvedValue([]),
    );

    const invalid = await invokeUnary(handler, {
      "x-internal-token": "Bearer fake-invalid-secret-token",
    });
    expect(invalid.error?.code).toBe(grpc.status.UNAUTHENTICATED);

    const expired = await invokeUnary(handler, {
      "internal-token": "Bearer fake-expired-token",
    });
    expect(expired.error?.code).toBe(grpc.status.UNAUTHENTICATED);

    const allLogs = JSON.stringify([
      ...logger.warning.mock.calls,
      ...logger.error.mock.calls,
      ...logger.info.mock.calls,
    ]);
    expect(allLogs).not.toContain("fake-invalid-secret-token");
    expect(allLogs).not.toContain("fake-expired-token");
    expect(allLogs).toContain("reason=invalid");
    expect(allLogs).toContain("reason=expired");
  });

  it("指定 spring 调用方时非 spring 服务返回 PERMISSION_DENIED，spring 调用正常放行", async () => {
    const { service, registry, logger } = createHarness();
    const emailHandler = jest.fn().mockResolvedValue(null);
    registry.register("SendEmailCode", emailHandler, "spring");
    const handler = service.createUnaryHandler(EMAIL_RPC_PATH);

    const wrongService = await invokeUnary(handler, {
      "internal-token": "Bearer fake-system-token",
    });
    expect(wrongService.error?.code).toBe(grpc.status.PERMISSION_DENIED);
    expect(wrongService.error?.details).toMatch(/^\[403\]/);
    expect(emailHandler).not.toHaveBeenCalled();
    expect(String(logger.warning.mock.calls[0]?.[0])).toContain(
      "reason=service_mismatch",
    );

    const springCall = await invokeUnary(
      handler,
      { "internal-token": "Bearer fake-spring-token" },
      { body: { email: "a@b.com", code: "123456", type: "login" } },
    );
    expect(springCall.error).toBeNull();
    expect(emailHandler).toHaveBeenCalledTimes(1);
  });

  it("在 CLS 上下文中写入 userId（仅正整数）、internalToken 与用户名供业务读取", async () => {
    const { service, cls } = createHarness();
    const observed: Array<Record<string, unknown>> = [];
    const handler = service.createUnaryHandler(RPC_PATH, async () => {
      observed.push({
        userId: cls.get("userId"),
        internalToken: cls.get("internalToken"),
        username: cls.get("username"),
        sessionId: cls.get("sessionId"),
      });
      return [];
    });

    await invokeUnary(handler, {
      "internal-token": "Bearer fake-spring-token",
      "x-username": "alice",
      "x-session-id": "sess-1",
    });
    await invokeUnary(handler, {
      "internal-token": "Bearer fake-system-token",
      "x-user-id": "77",
    });
    await invokeUnary(handler, {
      "internal-token": "Bearer fake-system-token",
      "x-user-id": "0",
    });

    expect(observed[0]).toEqual({
      userId: 42,
      internalToken: "fake-spring-token",
      username: "alice",
      sessionId: "sess-1",
    });
    expect(observed[1]?.userId).toBe(77);
    expect(observed[2]?.userId).toBeUndefined();
    expect(cls.isActive()).toBe(false);
  });

  it("BusinessException 4xx 映射对应 gRPC code 与 [status] details 并打 L10 WARNING", async () => {
    const { service, logger } = createHarness();
    const handler = service.createUnaryHandler(RPC_PATH, async () => {
      throw BusinessException.notFound("记录不存在");
    });

    const { error } = await invokeUnary(handler, {
      "internal-token": "Bearer fake-spring-token",
    });

    expect(error?.code).toBe(grpc.status.NOT_FOUND);
    expect(error?.details).toBe("[404] 记录不存在");
    expect(logger.warning).toHaveBeenCalledTimes(1);
    expect(logger.error).not.toHaveBeenCalled();
    const line = String(logger.warning.mock.calls[0]?.[0]);
    expect(line).toContain(RPC_PATH);
    expect(line).toContain("httpStatus=404");
    expect(line).toContain("记录不存在");
  });

  it("BusinessException 5xx 映射 INTERNAL 并只打一次 L10 ERROR，不与 L11 重复", async () => {
    const { service, logger } = createHarness();
    const handler = service.createUnaryHandler(RPC_PATH, async () => {
      throw BusinessException.serviceUnavailable("依赖暂不可用");
    });

    const { error } = await invokeUnary(handler, {
      "internal-token": "Bearer fake-spring-token",
    });

    expect(error?.code).toBe(grpc.status.UNAVAILABLE);
    expect(error?.details).toBe("[503] 依赖暂不可用");
    expect(logger.error).toHaveBeenCalledTimes(1);
    expect(String(logger.error.mock.calls[0]?.[0])).toContain(RPC_PATH);
  });

  it("非 spec 字段被剥离，业务未预期异常返回 INTERNAL 且不泄露内部细节", async () => {
    const { service, logger } = createHarness();
    const businessFn = jest
      .fn()
      .mockRejectedValue(new Error("db connection secret detail"));
    const handler = service.createUnaryHandler(SEARCH_RPC_PATH, businessFn);

    const { error } = await invokeUnary(
      handler,
      { "internal-token": "Bearer fake-spring-token" },
      { user_id: "9", extra_unknown: "should-drop" },
    );
    expect(error?.code).toBe(grpc.status.INTERNAL);
    expect(error?.details).toBe("[500] NestJS服务器错误");
    expect(error?.details).not.toContain("secret");
    expect(businessFn.mock.calls[0]?.[0]).toEqual({ user_id: "9" });
    expect(logger.error).toHaveBeenCalledTimes(1);
    expect(String(logger.error.mock.calls[0]?.[0])).toContain(
      "db connection secret detail",
    );
  });

  it("accessLog=false 时不打成功日志但业务异常与鉴权失败仍打", async () => {
    const { service, logger } = createHarness({ accessLog: false });
    const okHandler = service.createUnaryHandler(RPC_PATH, async () => []);
    await invokeUnary(okHandler, {
      "internal-token": "Bearer fake-spring-token",
    });
    expect(logger.info).not.toHaveBeenCalled();

    const failHandler = service.createUnaryHandler(RPC_PATH, async () => {
      throw BusinessException.badRequest("参数不对");
    });
    await invokeUnary(failHandler, {
      "internal-token": "Bearer fake-spring-token",
    });
    await invokeUnary(failHandler, {});
    expect(logger.warning).toHaveBeenCalledTimes(2);
  });
});

describe("GrpcServerService 生命周期与降级", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("从注册表动态推导 4 个 service 装配成功且绑定后把 grpc_port 写入 Nacos，停机时调用 tryShutdown", async () => {
    const { service, registry, nacosService, logger } = createHarness();
    registerAllNestjsRpcs(registry);
    const addServiceSpy = jest.spyOn(grpc.Server.prototype, "addService");
    const bindSpy = jest
      .spyOn(grpc.Server.prototype, "bindAsync")
      .mockImplementation((_addr, _creds, callback) => {
        callback(null, 18083);
      });

    await service.onApplicationBootstrap();
    expect(addServiceSpy).toHaveBeenCalledTimes(4);
    expect(bindSpy).toHaveBeenCalledTimes(1);
    expect(service.isRunning()).toBe(true);
    expect(nacosService.setGrpcPort).toHaveBeenCalledWith(18083);
    expect(String(logger.info.mock.calls[0]?.[0])).toContain(
      "[gRPC] server started service=nestjs listen=0.0.0.0:18083",
    );

    await service.onModuleDestroy();
    expect(service.isRunning()).toBe(false);
  });

  it("新 service 的 handler 注册后自动被服务端挂载并按完整路径分发", async () => {
    const { service, registry } = createHarness();
    registry.register(
      "GetUserById",
      async (params) => ({ id: Number(params.id) || 99, name: "新服务" }),
      undefined,
      "spring.user.UserInternalService",
    );
    let mountedImpl: Record<
      string,
      grpc.handleUnaryCall<GrpcWireMessage, GrpcWireMessage>
    > = {};
    const addServiceSpy = jest
      .spyOn(grpc.Server.prototype, "addService")
      .mockImplementation((def, impl) => {
        const pkg = getGrpcPackageDefinition();
        if (def === pkg["spring.user.UserInternalService"]) {
          mountedImpl = impl as unknown as Record<
            string,
            grpc.handleUnaryCall<GrpcWireMessage, GrpcWireMessage>
          >;
        }
      });
    jest
      .spyOn(grpc.Server.prototype, "bindAsync")
      .mockImplementation((_addr, _creds, callback) => {
        callback(null, 18083);
      });
    jest.spyOn(grpc.Server.prototype, "tryShutdown");

    await service.onApplicationBootstrap();
    expect(addServiceSpy).toHaveBeenCalledTimes(1);
    expect(mountedImpl.GetUserById).toBeDefined();
    const { error, value } = await invokeUnary(
      mountedImpl.GetUserById!,
      { "internal-token": "Bearer fake-spring-token" },
      { id: 42 },
    );
    expect(error).toBeNull();
    const decoded = decodeServerResponse(
      "/spring.user.UserInternalService/GetUserById",
      "spring.user.GetUserByIdResponse",
      value,
    );
    expect(decoded.data).toMatchObject({ id: 42, name: "新服务" });
    await service.onModuleDestroy();
  });

  it("注册表为空时不挂载任何 service，描述缺失的 service 触发启动失败降级", async () => {
    const empty = createHarness();
    const addSpy = jest
      .spyOn(grpc.Server.prototype, "addService")
      .mockImplementation(() => undefined);
    jest
      .spyOn(grpc.Server.prototype, "bindAsync")
      .mockImplementation((_a, _c, cb) => cb(null, 18083));
    await empty.service.onApplicationBootstrap();
    expect(addSpy).not.toHaveBeenCalled();
    await empty.service.onModuleDestroy();

    const missing = createHarness();
    missing.registry.register(
      "X",
      async () => 1,
      undefined,
      "no.such.MissingSvc",
    );
    jest.spyOn(grpc.Server.prototype, "forceShutdown");
    await missing.service.onApplicationBootstrap();
    expect(missing.service.isRunning()).toBe(false);
    expect(missing.logger.error).toHaveBeenCalledTimes(1);
    expect(missing.nacosService.setGrpcPort).not.toHaveBeenCalled();
  });

  it("bindAsync 失败时打 L2 ERROR 降级纯 HTTP、不注册 grpc_port 且不抛错", async () => {
    const { service, nacosService, logger } = createHarness();
    jest
      .spyOn(grpc.Server.prototype, "addService")
      .mockImplementation(() => undefined);
    jest
      .spyOn(grpc.Server.prototype, "bindAsync")
      .mockImplementation((_addr, _creds, callback) => {
        callback(new Error("listen EADDRINUSE 0.0.0.0:18083"), 0);
      });
    const forceSpy = jest.spyOn(grpc.Server.prototype, "forceShutdown");

    await expect(service.onApplicationBootstrap()).resolves.toBeUndefined();
    expect(service.isRunning()).toBe(false);
    expect(nacosService.setGrpcPort).not.toHaveBeenCalled();
    expect(logger.error).toHaveBeenCalledTimes(1);
    const line = String(logger.error.mock.calls[0]?.[0]);
    expect(line).toContain("18083");
    expect(line).toContain("EADDRINUSE");
    expect(line).toContain(
      GrpcConstants.SERVER_START_FAILED(18083, "", "").split("，")[1],
    );

    expect(forceSpy).toHaveBeenCalledTimes(1);
    await service.onModuleDestroy();
    expect(forceSpy).toHaveBeenCalledTimes(1);
  });

  it("grpc.server.enabled=false 时不创建 Server 也不监听端口", async () => {
    const { service } = createHarness({ enabled: false });
    const serverSpy = jest.spyOn(grpc, "Server");
    await service.onApplicationBootstrap();
    expect(serverSpy).not.toHaveBeenCalled();
    expect(service.isRunning()).toBe(false);
    await service.onModuleDestroy();
  });

  it("tryShutdown 超时未回调时强制 forceShutdown 并正常结束", async () => {
    jest.useFakeTimers();
    try {
      const { service } = createHarness();
      jest
        .spyOn(grpc.Server.prototype, "tryShutdown")
        .mockImplementation(() => undefined);
      const forceSpy = jest.spyOn(grpc.Server.prototype, "forceShutdown");
      jest
        .spyOn(grpc.Server.prototype, "bindAsync")
        .mockImplementation((_a, _c, cb) => cb(null, 18083));
      await service.onApplicationBootstrap();
      const done = service.onModuleDestroy();
      jest.advanceTimersByTime(GrpcConstants.SHUTDOWN_TIMEOUT_MS + 50);
      await done;
      expect(forceSpy).toHaveBeenCalledTimes(1);
      expect(service.isRunning()).toBe(false);
    } finally {
      jest.useRealTimers();
    }
  });

  it("tryShutdown 同步抛错时强制 forceShutdown 并 resolve", async () => {
    const { service } = createHarness();
    jest.spyOn(grpc.Server.prototype, "tryShutdown").mockImplementation(() => {
      throw new Error("shutdown crashed");
    });
    const forceSpy = jest.spyOn(grpc.Server.prototype, "forceShutdown");
    jest
      .spyOn(grpc.Server.prototype, "bindAsync")
      .mockImplementation((_a, _c, cb) => cb(null, 0));
    await service.onApplicationBootstrap();
    await service.onModuleDestroy();
    expect(forceSpy).toHaveBeenCalled();
    expect(service.isRunning()).toBe(false);
  });

  it("setGrpcPort 更新失败时仅打告警不影响运行状态", async () => {
    const { service, registry, nacosService, logger } = createHarness();
    registerAllNestjsRpcs(registry);
    jest
      .spyOn(grpc.Server.prototype, "addService")
      .mockImplementation(() => undefined);
    jest
      .spyOn(grpc.Server.prototype, "bindAsync")
      .mockImplementation((_a, _c, cb) => cb(null, 18083));
    jest.spyOn(grpc.Server.prototype, "tryShutdown");
    nacosService.setGrpcPort.mockRejectedValueOnce(
      new Error("nacos write fail"),
    );
    await service.onApplicationBootstrap();
    expect(service.isRunning()).toBe(true);
    expect(
      logger.warning.mock.calls.some((c) =>
        String(c[0]).includes("grpc_port metadata failed"),
      ),
    ).toBe(true);
    await service.onModuleDestroy();
  });
});

describe("GrpcServerService 补充边界分支与服务端指标", () => {
  it("鉴权失败与业务异常日志均不含 token 原文，CLS 上下文在回调后已退出", async () => {
    const { service, cls, logger } = createHarness();
    const secretToken = "super-secret-internal-jwt-abc123";
    const badSecret = "invalid-secret-token-xyz-987";
    const handler = service.createUnaryHandler(RPC_PATH, async () => {
      throw new Error("biz boom");
    });
    await invokeUnary(handler, { "internal-token": badSecret });
    await invokeUnary(
      service.createUnaryHandler(RPC_PATH, async () => []),
      { "internal-token": `Bearer ${secretToken}` },
    );
    const validCall = await invokeUnary(handler, {
      "internal-token": "Bearer fake-spring-token",
      authorization: `Bearer ${secretToken}`,
      "x-user-id": "-5",
    });
    expect(validCall.error?.code).toBe(grpc.status.INTERNAL);
    expect(cls.isActive()).toBe(false);
    expect(cls.get("internalToken")).toBeUndefined();
    const allLogs = JSON.stringify([
      ...logger.warning.mock.calls,
      ...logger.error.mock.calls,
      ...logger.info.mock.calls,
    ]);
    expect(allLogs).not.toContain(secretToken);
    expect(allLogs).not.toContain(badSecret);
  });

  it("cls.run 拒绝时走 ClsError 分支返回 INTERNAL，非 Error 抛出值与未注册 handler 也有兜底", async () => {
    const { service, cls, logger } = createHarness();
    (jest.spyOn(cls, "run") as unknown as jest.Mock).mockRejectedValueOnce(
      new Error("cls broken"),
    );
    const handler = service.createUnaryHandler(RPC_PATH, async () => []);
    const res = await invokeUnary(handler, {
      "internal-token": "Bearer fake-spring-token",
    });
    expect(res.error?.code).toBe(grpc.status.INTERNAL);
    expect(
      logger.error.mock.calls.some((c) => String(c[0]).includes("ClsError")),
    ).toBe(true);

    const stringThrow = service.createUnaryHandler(RPC_PATH, async () => {
      const failure: unknown = "raw-string-throw";
      throw failure;
    });
    const res2 = await invokeUnary(stringThrow, {
      "internal-token": "Bearer fake-spring-token",
    });
    expect(res2.error?.code).toBe(grpc.status.INTERNAL);
    expect(
      logger.error.mock.calls.some((c) =>
        String(c[0]).includes("raw-string-throw"),
      ),
    ).toBe(true);

    const unregistered = service.createUnaryHandler(
      "/nestjs.log.LogInternalService/NotRegisteredMethod",
    );
    // NotRegisteredMethod 不在 proto 中，路径解析后仍无 effectiveHandler -> 业务内部错误 500
    const res3 = await invokeUnary(unregistered, {
      "internal-token": "Bearer fake-spring-token",
    });
    expect(res3.error?.code).toBe(grpc.status.INTERNAL);
  });

  it("readFirstMetadata、safeGetPeer、toPositiveUserId 防御分支返回安全默认值", async () => {
    const { service } = createHarness();
    const handler = service.createUnaryHandler(RPC_PATH, async () => []);
    // metadata.get 抛错或 metadata 非标准对象时 get 不存在 -> 返回空字符串触发鉴权失败
    const call = {
      request: {},
      metadata: {} as unknown as grpc.Metadata,
      getPeer: () => {
        throw new Error("peer error");
      },
    } as unknown as grpc.ServerUnaryCall<GrpcWireMessage, GrpcWireMessage>;
    const result = await new Promise<{ code?: number }>((resolve) => {
      handler(call, (err) =>
        resolve({ code: (err as unknown as { code?: number })?.code }),
      );
    });
    expect(result.code).toBe(grpc.status.UNAUTHENTICATED);
  });

  it("服务端专属指标 mix_grpc_server_requests_total 与 duration 在成功和错误分支正确累加", async () => {
    const { service } = createHarness();
    const okPath = RPC_PATH;
    const beforeOk = await metricsRegistry
      .getSingleMetric("mix_grpc_server_requests_total")
      ?.get();
    const beforeVal =
      beforeOk?.values.find(
        (v) => v.labels.rpc_method === okPath && v.labels.grpc_code === "ok",
      )?.value ?? 0;

    const okHandler = service.createUnaryHandler(okPath, async () => [
      { x: 1 },
    ]);
    await invokeUnary(okHandler, {
      "internal-token": "Bearer fake-spring-token",
    });

    const errPath = EMAIL_RPC_PATH;
    const errHandler = service.createUnaryHandler(errPath, async () => {
      throw BusinessException.notFound("不存在");
    });
    await invokeUnary(errHandler, {
      "internal-token": "Bearer fake-spring-token",
    });

    const counterMetric = await metricsRegistry
      .getSingleMetric("mix_grpc_server_requests_total")
      ?.get();
    const okVal =
      counterMetric?.values.find(
        (v) => v.labels.rpc_method === okPath && v.labels.grpc_code === "ok",
      )?.value ?? 0;
    const errVal =
      counterMetric?.values.find(
        (v) =>
          v.labels.rpc_method === errPath && v.labels.grpc_code === "not_found",
      )?.value ?? 0;
    expect(okVal).toBe(beforeVal + 1);
    expect(errVal).toBeGreaterThanOrEqual(1);

    const text = await metricsRegistry.metrics();
    expect(text).toContain("mix_grpc_server_requests_total{");
    expect(text).toContain("mix_grpc_server_request_duration_seconds_bucket{");
    expect(text).not.toContain(
      "mix_grpc_server_request_duration_seconds_seconds",
    );
  });
});

describe("GrpcServerService 消息长度配置", () => {
  it("buildServerOptions 默认 32 MiB 并支持配置键覆盖", () => {
    const { service } = createHarness();
    const opts = (
      service as unknown as { buildServerOptions(): Record<string, number> }
    ).buildServerOptions();
    expect(opts["grpc.max_receive_message_length"]).toBe(32 * 1024 * 1024);
    expect(opts["grpc.max_send_message_length"]).toBe(32 * 1024 * 1024);

    const custom = createHarness();
    custom.configValues[GrpcConstants.CONFIG_SERVER_MAX_MESSAGE_SIZE] =
      1024 * 1024;
    const customOpts = (
      custom.service as unknown as {
        buildServerOptions(): Record<string, number>;
      }
    ).buildServerOptions();
    expect(customOpts["grpc.max_receive_message_length"]).toBe(1048576);
    expect(customOpts["grpc.max_send_message_length"]).toBe(1048576);
  });
});
