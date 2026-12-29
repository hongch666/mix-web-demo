import { Injectable, OnModuleDestroy, OnModuleInit } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import axios, { Method } from "axios";
import axiosRetry from "axios-retry";
import * as http from "http";
import * as https from "https";
import type { NacosInstance } from "nacos";
import { NacosNamingClient } from "nacos";
import { ClsService } from "nestjs-cls";
import CircuitBreaker from "opossum";
import * as os from "os";
import qs from "qs";
import {
  Defaults,
  ErrorIds,
  GrpcConstants,
  HeaderNames,
  HttpCode,
  Messages,
} from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import type { RemoteCallConfig } from "src/common/interfaces";
import { InternalTokenUtil } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { clientDuration, clientRequests } from "src/module/common/telemetry";

/**
 * 服务间调用的请求参数，包含目标服务名、HTTP 方法、路径及路径、查询、请求体与自定义请求头
 */
interface CallOptions {
  serviceName: string;
  method: Method; // 'GET' | 'POST' | 'PUT' | 'DELETE'
  path: string;
  acceptedBusinessStatuses?: readonly number[];
  pathParams?: Record<string, string>;
  queryParams?: Record<string, string>;
  body?: Record<string, unknown>;
  headers?: Record<string, string>;
}

/** 注册到 Nacos 的实例参数，注销时需要回传同一份 */
type NacosInstancePayload = Parameters<
  NacosNamingClient["registerInstance"]
>[1];

/**
 * Nacos 服务治理实现，负责实例注册注销、服务发现，并提供带熔断、重试、轮询负载均衡的服务间 HTTP 调用
 */
@Injectable()
export class NacosService implements OnModuleInit, OnModuleDestroy {
  private client!: NacosNamingClient;

  // 当前服务名与已注册实例，关闭时用于注销
  private serviceName!: string;
  private registeredInstance?: NacosInstancePayload;

  // 内网调用专用连接池：显式持有 agent 才能在关闭时断开 keep-alive 连接
  private readonly httpAgent = new http.Agent({
    keepAlive: true,
    maxSockets: Defaults.REMOTE_CALL_MAX_SOCKETS,
  });
  private readonly httpsAgent = new https.Agent({
    keepAlive: true,
    maxSockets: Defaults.REMOTE_CALL_MAX_SOCKETS,
  });

  // 使用 opossum 熔断器
  private readonly breakers = new Map<string, CircuitBreaker>();

  // 轮询负载均衡计数器
  private readonly roundRobinCounters = new Map<string, number>();

  // 远程调用配置
  private remoteCallConfig!: RemoteCallConfig;

  constructor(
    private readonly configService: ConfigService,
    private readonly cls: ClsService,
    private readonly internalTokenUtil: InternalTokenUtil,
    private readonly logger: LoggerService,
  ) {}

  /**
   * 模块初始化时加载远程调用配置、配置 axios 重试策略，并将本服务实例注册到 Nacos
   */
  async onModuleInit(): Promise<void> {
    // 加载远程调用配置
    this.remoteCallConfig =
      this.configService.get<RemoteCallConfig>("remote-call")!;
    this.serviceName = this.configService.get<string>("server.serviceName")!;

    // 配置 axios 重试机制
    axiosRetry(axios, {
      retries: this.remoteCallConfig.maxRetries,
      retryDelay: (retryCount: number) => {
        // 指数退避：使用配置的初始与最大退避时间
        return Math.min(
          this.remoteCallConfig.initialBackoff * Math.pow(2, retryCount - 1),
          this.remoteCallConfig.maxBackoff,
        );
      },
      retryCondition: (error) => {
        // 只对网络错误和 5xx 错误重试
        return (
          axiosRetry.isNetworkOrIdempotentRequestError(error) ||
          (error.response?.status !== undefined && error.response.status >= 500)
        );
      },
      onRetry: (retryCount, error) => {
        this.logger.warning(
          Messages.SERVICE_RETRY(
            error.config?.url || "unknown",
            retryCount,
            error.message,
          ),
        );
      },
    });

    // 取消终端与nacos相关的日志,如果需要日志可以将下面的logger设置为console
    const silentLogger: Record<string, (message?: unknown) => void> =
      Object.create(console);
    silentLogger.log = (): void => {};
    silentLogger.info = (): void => {};
    silentLogger.debug = (): void => {};
    silentLogger.warn = (): void => {};

    const nacosHost: string = this.configService.get<string>("nacos.host")!;
    if (!nacosHost) {
      throw BusinessException.internalServerError(
        Messages.NACOS_HOST_NOT_CONFIGURED,
      );
    }
    const nacosPort: string = this.configService.get<string>("nacos.port")!;
    if (!nacosPort) {
      throw BusinessException.internalServerError(
        Messages.NACOS_PORT_NOT_CONFIGURED,
      );
    }
    const nacosServerList: string = this.resolveNacosServerList(
      nacosHost,
      nacosPort,
    );
    const serverMode: string = this.configService
      .get<string>("server.mode")!
      .trim()
      .toLowerCase();
    if (!serverMode) {
      throw BusinessException.internalServerError(
        Messages.SERVER_MODE_NOT_CONFIGURED,
      );
    }

    // Nacos 开启鉴权后注册与订阅需要账号密码，未配置时传空值，客户端按匿名接入处理
    const nacosUsername: string = (
      this.configService.get<string>("nacos.username") ?? ""
    ).trim();
    const nacosPassword: string =
      this.configService.get<string>("nacos.password") ?? "";

    this.client = new NacosNamingClient({
      logger: silentLogger,
      // Nacos 服务地址，默认端口为 8848
      serverList: nacosServerList,
      // 命名空间 ID
      namespace: this.configService.get<string>("nacos.namespace")!,
      // 鉴权账号密码，两项都为空时客户端不发起登录
      username: nacosUsername,
      password: nacosPassword,
    });

    await this.client.ready();

    // 网关以容器运行，注册地址必须是容器能回连的地址，固定 127.0.0.1 会让网关连到容器自身，显式配置了具体 IP 时以它为准，未指定（空、127.0.0.1、0.0.0.0）则自动探测本机 IP
    let registrationIp: string = this.configService.get<string>("server.ip")!;
    if (
      !registrationIp ||
      registrationIp === "127.0.0.1" ||
      registrationIp === "0.0.0.0"
    ) {
      registrationIp = this.getLocalIp();
      this.logger.info(Messages.LOCAL_IP_CONVERTED(registrationIp));
    }

    // 注册当前服务，实例参数留存一份用于关闭时注销
    const instance: NacosInstancePayload = {
      ip: registrationIp,
      port: this.configService.get<string>("server.port")!,
      weight: 1,
      ephemeral: true,
      clusterName: this.configService.get<string>("nacos.clusterName")!,
      serviceName: this.serviceName,
      enabled: true,
      healthy: true,
      metadata: {
        version: "1.0.0",
      },
    };
    await this.client.registerInstance(this.serviceName, instance);
    this.registeredInstance = instance;

    this.logger.info(Messages.REGISTER_NACOS);
  }

  /**
   * 在 gRPC 端口监听成功后把 grpc_port 合并进已注册实例 metadata 并重新注册，使后续心跳携带最新 metadata
   */
  async setGrpcPort(grpcPort: number): Promise<void> {
    if (!this.client || !this.registeredInstance) {
      this.logger.warning(GrpcConstants.NACOS_NOT_READY());
      return;
    }

    const nextInstance: NacosInstancePayload = {
      ...this.registeredInstance,
      metadata: {
        ...(this.registeredInstance.metadata ?? {}),
        [GrpcConstants.GRPC_PORT_METADATA_KEY]: String(grpcPort),
      },
    };
    await this.client.registerInstance(this.serviceName, nextInstance);
    this.registeredInstance = nextInstance;
  }

  /**
   * 模块销毁时从 Nacos 注销当前实例，并关闭熔断器与 keep-alive 连接池
   */
  async onModuleDestroy(): Promise<void> {
    await this.deregisterFromNacos();
    this.shutdownBreakers();
    this.destroyAgents();
  }

  /**
   * 从注册中心摘除当前实例，避免停机期间仍有流量被路由进来
   * NacosNamingClient 的 _close() 是私有方法且内部调用了不存在的 close()，不能依赖它
   */
  private async deregisterFromNacos(): Promise<void> {
    if (!this.client || !this.registeredInstance) {
      return;
    }

    try {
      await this.client.deregisterInstance(
        this.serviceName,
        this.registeredInstance,
      );
      this.logger.info(Messages.NACOS_DEREGISTER);
    } catch (error) {
      this.logger.warning(
        Messages.NACOS_DEREGISTER_FAILED(
          error instanceof Error ? error.message : String(error),
        ),
      );
    }
  }

  /** 关闭熔断器，释放其内部定时器 */
  private shutdownBreakers(): void {
    this.breakers.forEach((breaker) => breaker.shutdown());
    this.breakers.clear();
  }

  /** 断开 keep-alive 连接池 */
  private destroyAgents(): void {
    this.httpAgent.destroy();
    this.httpsAgent.destroy();
    this.logger.info(Messages.REMOTE_CALL_AGENT_DESTROYED);
  }

  /**
   * 获取本机 IP 地址
   */
  private getLocalIp(): string {
    const interfaces = os.networkInterfaces();
    for (const name of Object.keys(interfaces)) {
      const networkInterface = interfaces[name];
      if (!networkInterface) continue;
      for (const addr of networkInterface) {
        // 获取第一个非本地地址的 IPv4 地址
        if (addr.family === "IPv4" && !addr.internal) {
          return addr.address;
        }
      }
    }
    // 如果没有找到，使用主机名
    return os.hostname();
  }

  /**
   * 组装 Nacos 服务地址，兼容：
   * 1. host + port
   * 2. 已经写成 host:port 的 host 配置
   */
  private resolveNacosServerList(host: string, port: string): string {
    const trimmedHost = host.trim();
    const trimmedPort = port.trim() || "8848";

    if (trimmedHost.includes(":") && !trimmedHost.startsWith("[")) {
      return trimmedHost;
    }

    return `${trimmedHost}:${trimmedPort}`;
  }

  /**
   * 查询指定服务在 Nacos 中的可用实例列表，剔除明确标记为停用或不健康的实例
   */
  async getServiceInstances(serviceName: string): Promise<NacosInstance[]> {
    const instances: NacosInstance[] =
      await this.client.getAllInstances(serviceName);
    return instances.filter(
      (instance) => instance.enabled !== false && instance.healthy !== false,
    );
  }

  /**
   * 按服务名获取或创建对应的熔断器，熔断器开启、半开、关闭与降级时记录日志
   */
  private getBreaker(serviceName: string): CircuitBreaker {
    const existing: CircuitBreaker | undefined = this.breakers.get(serviceName);
    if (existing) {
      return existing;
    }

    // 创建 opossum 熔断器，使用配置值
    const cbConfig = this.remoteCallConfig.circuitBreaker;
    const breaker = new CircuitBreaker(
      async (fn: () => Promise<unknown>) => fn(),
      {
        timeout: cbConfig.timeout, // 请求超时时间
        errorThresholdPercentage: cbConfig.errorThresholdPercentage, // 错误率阈值
        resetTimeout: cbConfig.resetTimeout, // 熔断器重置时间
        volumeThreshold: cbConfig.volumeThreshold, // 最小请求数
      },
    );

    // 监听熔断器事件
    breaker.on("open", () => {
      this.logger.warning(Messages.SERVICE_CIRCUIT_BREAKER_OPEN(serviceName));
    });

    breaker.on("halfOpen", () => {
      this.logger.info(Messages.SERVICE_CIRCUIT_BREAKER_HALF_OPEN(serviceName));
    });

    breaker.on("close", () => {
      this.logger.info(Messages.SERVICE_CIRCUIT_BREAKER_CLOSE(serviceName));
    });

    breaker.on("fallback", (result: unknown) => {
      this.logger.warning(
        Messages.SERVICE_CIRCUIT_BREAKER_FALLBACK(serviceName, result),
      );
    });

    this.breakers.set(serviceName, breaker);
    return breaker;
  }

  /**
   * 发起服务间调用，经 Nacos 服务发现取可用实例并按轮询起点顺序调用，失败符合切换条件时自动尝试下一实例，附带用户上下文与内部令牌请求头，全部失败或熔断打开时按约定降级或抛出网关错误
   */
  async call(opts: CallOptions): Promise<Record<string, unknown>> {
    const startedAt: bigint = process.hrtime.bigint();
    const breaker = this.getBreaker(opts.serviceName);
    const userId: number = this.cls.get<number>("userId") || 0;
    // Nacos 寻址与内部令牌构建互不依赖，并行执行以缩短调用链耗时
    const [instances, internalToken]: [NacosInstance[], string] =
      await Promise.all([
        this.getServiceInstances(opts.serviceName),
        this.internalTokenUtil.generateInternalToken(
          userId > 0 ? userId : -1,
          this.configService.get<string>("server.serviceName")!,
        ),
      ]);
    if (!instances || instances.length === 0) {
      throw BusinessException.serviceUnavailable(
        Messages.SERVICE_NO_AVAILABLE_INSTANCE(opts.serviceName),
        ErrorIds.NO_AVAILABLE_SERVICE_INSTANCE,
      );
    }

    // 负载均衡策略：从轮询起点轮转候选列表，单次调用内每个候选实例最多尝试一次
    const startIndex = this.roundRobinCounters.get(opts.serviceName) || 0;
    this.roundRobinCounters.set(opts.serviceName, startIndex + 1);

    // 替换 pathParams
    let path: string = opts.path;
    if (opts.pathParams) {
      for (const [key, value] of Object.entries(opts.pathParams)) {
        path = path.replace(`:${key}`, value);
      }
    }

    // 拼接查询串，URL 在逐个候选实例内拼装
    const queryString: string = opts.queryParams
      ? `?${qs.stringify(opts.queryParams)}`
      : "";

    // 默认请求头
    const userName: string = this.cls.get<string>("username") || "";
    const sessionId: string = this.cls.get<string>("sessionId") || "";
    const token: string = this.cls.get<string>("token") || "";
    // 将非 ASCII 字符替换为安全字符（RFC 7230 要求 header 值为 ASCII）
    const safeUserName: string =
      userName.replace(/[^\x20-\x7E]/g, "").trim() || "system";
    const defaultHeaders: Record<string, string> = {
      [HeaderNames.USER_ID]: String(userId || 0),
      [HeaderNames.USERNAME]: safeUserName,
      [HeaderNames.SESSION_ID]: sessionId,
    };
    if (token) {
      defaultHeaders[HeaderNames.AUTHORIZATION] =
        `${HeaderNames.BEARER_PREFIX}${token}`;
    }

    // 内部服务令牌 (没有用户ID时用-1代表系统调用)
    defaultHeaders[HeaderNames.INTERNAL_TOKEN] =
      `${HeaderNames.BEARER_PREFIX}${internalToken}`;

    // 合并默认请求头和自定义请求头
    const headers: Record<string, string> = {
      ...defaultHeaders,
      ...(opts.headers || {}),
    };

    try {
      // 跨实例重试放在同一次熔断执行内，只要任一候选成功即计为调用成功，避免单个坏实例误触发整服务熔断
      const responseData = (await breaker.fire(async () =>
        this.callWithFailover(
          instances,
          startIndex,
          opts,
          path,
          queryString,
          headers,
        ),
      )) as Record<string, unknown>;
      const outcome: string =
        responseData.code === HttpCode.OK ? "success" : "failure";
      clientRequests.labels(opts.serviceName, opts.method, outcome).inc();
      clientDuration
        .labels(opts.serviceName, opts.method)
        .observe(Number(process.hrtime.bigint() - startedAt) / 1_000_000_000);

      return responseData;
    } catch (err) {
      clientRequests.labels(opts.serviceName, opts.method, "failure").inc();
      clientDuration
        .labels(opts.serviceName, opts.method)
        .observe(Number(process.hrtime.bigint() - startedAt) / 1_000_000_000);
      // 熔断器降级处理
      if (err instanceof Error && err.message === "Breaker is open") {
        this.logger.warning(
          Messages.SERVICE_CIRCUIT_BREAKER_TRIGGERED(opts.serviceName),
        );
        return {
          code: HttpCode.SERVICE_UNAVAILABLE,
          msg: Messages.SERVICE_DEGRADED_MSG(opts.serviceName),
          data: null,
        };
      }

      this.logger.error(
        Messages.SERVICE_CALL_ERROR(
          opts.serviceName,
          err instanceof Error ? err.message : String(err),
        ),
      );
      throw BusinessException.badGateway(
        Messages.SERVICE_CALL_FAILED_RETRY_LATER(opts.serviceName),
        ErrorIds.SERVICE_CALL_FAILED,
      );
    }
  }

  /**
   * 按轮转顺序逐个候选实例发起请求，遇到可切换错误时换下一实例，直到有实例成功或候选耗尽
   */
  private async callWithFailover(
    instances: NacosInstance[],
    startIndex: number,
    opts: CallOptions,
    path: string,
    queryString: string,
    headers: Record<string, string>,
  ): Promise<Record<string, unknown>> {
    let lastError: unknown = null;
    for (let attempt = 0; attempt < instances.length; attempt++) {
      const instance: NacosInstance =
        instances[(startIndex + attempt) % instances.length]!;
      const url: string = `http://${instance.ip}:${instance.port}${path}${queryString}`;
      try {
        return await this.executeInstanceRequest(opts, url, headers);
      } catch (err) {
        lastError = err;
        if (!this.isFailoverEligible(opts.method, err)) {
          throw err;
        }
        if (attempt + 1 < instances.length) {
          this.logger.warning(
            Messages.SERVICE_INSTANCE_FAILOVER(
              opts.serviceName,
              url,
              err instanceof Error ? err.message : String(err),
              attempt + 1,
              instances.length,
            ),
          );
        }
      }
    }
    throw lastError;
  }

  /**
   * 向指定实例发起一次 HTTP 请求并校验业务响应码
   */
  private async executeInstanceRequest(
    opts: CallOptions,
    url: string,
    headers: Record<string, string>,
  ): Promise<Record<string, unknown>> {
    const res = await axios.request({
      url,
      method: opts.method,
      data: opts.body,
      headers,
      timeout: this.remoteCallConfig.timeout,
      validateStatus: opts.acceptedBusinessStatuses
        ? (status: number) =>
            (status >= 200 && status < 300) ||
            opts.acceptedBusinessStatuses!.includes(status)
        : undefined,
      /*
       * 内网服务间调用必须直连，禁止走环境变量注入的 HTTP(S)_PROXY
       * Docker CLI 会把宿主代理写入容器，而 axios 依赖的 proxy-from-env 做 no_proxy
       * 匹配时只支持主机名与通配后缀，不支持 CIDR（如 172.16.0.0/12）
       * 且此处 URL 用的 Nacos 实例 IP 而非服务名，会被转发到宿主代理返回 502/超时
       */
      proxy: false,
      // 使用服务自持的 agent，停机时可主动断开 keep-alive 连接
      httpAgent: this.httpAgent,
      httpsAgent: this.httpsAgent,
    });

    // 校验业务响应码
    const responseData: Record<string, unknown> = res.data;
    if (
      responseData.code !== HttpCode.OK &&
      !opts.acceptedBusinessStatuses?.includes(Number(responseData.code))
    ) {
      const errorMsg: string =
        (responseData.msg as string) || Messages.UNKNOWN_ERROR;
      this.logger.error(
        Messages.SERVICE_BUSINESS_ERROR_DETAIL(
          opts.serviceName,
          String(responseData.code),
          errorMsg,
        ),
      );
      throw BusinessException.badGateway(
        Messages.SERVICE_CALL_FAILED_WITH_MSG(opts.serviceName, errorMsg),
        ErrorIds.SERVICE_CALL_FAILED,
      );
    }

    return responseData;
  }

  /**
   * 判断是否允许切换下一实例重试：4xx 与业务异常不切换，幂等方法在网络/超时/5xx 时切换，非幂等方法仅在连接未建立错误时切换
   */
  private isFailoverEligible(method: Method, error: unknown): boolean {
    if (error instanceof BusinessException) {
      return false;
    }
    const err = (error ?? {}) as {
      response?: { status?: number };
      code?: string;
    };
    const status = err.response?.status;
    if (typeof status === "number" && status >= 400 && status < 500) {
      return false;
    }
    const upperMethod = String(method).toUpperCase();
    if (["GET", "HEAD", "OPTIONS", "PUT", "DELETE"].includes(upperMethod)) {
      return status === undefined || status >= 500;
    }
    return (
      err.code !== undefined &&
      ["ECONNREFUSED", "ENOTFOUND", "EAI_AGAIN"].includes(err.code)
    );
  }
}
