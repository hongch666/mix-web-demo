import { Injectable, OnModuleDestroy } from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import * as grpc from "@grpc/grpc-js";
import type * as protoLoader from "@grpc/proto-loader";
import { context, propagation } from "@opentelemetry/api";
import type { NacosInstance } from "nacos";
import { ClsService } from "nestjs-cls";
import {
  ErrorIds,
  GrpcConstants,
  HeaderNames,
  HttpCode,
  Messages,
} from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { InternalTokenUtil } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { NacosService } from "src/module/common/nacos";
import {
  clientDuration,
  clientRequests,
  grpcClientDuration,
  grpcClientRequests,
  grpcFallbacks,
} from "src/module/common/telemetry";
import {
  fromProtoMessage,
  getGrpcPackageDefinition,
  resolveGrpcMessageNames,
  toProtoMessage,
} from "./grpcCodec";
import {
  GrpcNoAvailableTargetError,
  grpcCodeName,
  parseGrpcError,
} from "./grpc.errors";
import { toBooleanFlag } from "./grpc.util";
import type {
  GrpcClientRequestOptions,
  GrpcWireMessage,
  ResolvedTarget,
} from "./grpc.interface";

/**
 * 判断 gRPC 状态码是否属于允许跨目标重试与幂等回退的瞬时错误码
 */
function isTransientGrpcCode(code: grpc.status): boolean {
  return (
    code === grpc.status.UNAVAILABLE ||
    code === grpc.status.DEADLINE_EXCEEDED ||
    code === grpc.status.RESOURCE_EXHAUSTED
  );
}

/**
 * gRPC 客户端服务，负责按 Nacos grpc_port 寻址、缓存复用连接、注入内部令牌与链路头、执行单次超时调用与合规 HTTP 回退
 */
@Injectable()
export class GrpcClientService implements OnModuleDestroy {
  private readonly clients = new Map<string, grpc.Client>();
  private readonly clientLastUsedAt = new Map<string, number>();
  private readonly clientServiceName = new Map<string, string>();
  private readonly serviceDefs = new Map<
    string,
    protoLoader.ServiceDefinition
  >();
  private readonly roundRobinCounters = new Map<string, number>();
  private readonly loggedAssembledTargets = new Set<string>();
  private readonly clientInFlight = new Map<string, number>();
  private readonly pendingCloseTargets = new Set<string>();
  private readonly shutdownCloseWaiters = new Set<() => void>();
  private isShuttingDown = false;

  /**
   * 构造 gRPC 客户端服务
   */
  constructor(
    private readonly configService: ConfigService,
    private readonly nacosService: NacosService,
    private readonly internalTokenUtil: InternalTokenUtil,
    private readonly cls: ClsService,
    private readonly logger: LoggerService,
  ) {}

  /**
   * 模块销毁时关闭无在途请求的缓存 Client，有在途请求的标记延迟关闭并在有界超时内等待归零关闭后清空缓存池
   */
  async onModuleDestroy(): Promise<void> {
    this.isShuttingDown = true;
    const count = this.clients.size;
    for (const target of Array.from(this.clients.keys())) {
      if ((this.clientInFlight.get(target) ?? 0) > 0) {
        this.pendingCloseTargets.add(target);
      } else {
        this.closeCachedClient(target);
      }
    }

    if (this.clients.size > 0) {
      let timer: NodeJS.Timeout | undefined;
      const timeout: Promise<void> = new Promise<void>((resolve): void => {
        timer = setTimeout(resolve, GrpcConstants.SHUTDOWN_TIMEOUT_MS);
        timer.unref?.();
      });
      try {
        await Promise.race([this.waitForPendingClose(), timeout]);
      } finally {
        if (timer !== undefined) {
          clearTimeout(timer);
        }
      }
    }

    for (const target of Array.from(this.clients.keys())) {
      this.closeCachedClient(target);
    }
    this.clients.clear();
    this.clientLastUsedAt.clear();
    this.clientServiceName.clear();
    this.clientInFlight.clear();
    this.pendingCloseTargets.clear();
    this.shutdownCloseWaiters.clear();
    if (count > 0) {
      this.logger.debug(GrpcConstants.CHANNEL_CLOSED(count));
    }
  }

  /**
   * 判断客户端是否开启优先 gRPC 调用，支持 1/yes/on/true 与 0/no/off/false，未配置时默认 true 与 yaml 一致
   */
  isClientEnabled(): boolean {
    const value = this.configService.get<unknown>(
      GrpcConstants.CONFIG_CLIENT_ENABLED,
    );
    return toBooleanFlag(value, true);
  }

  /**
   * 判断接口失败时是否允许自动回退 HTTP，未配置时默认允许
   */
  isFallbackHttpEnabled(): boolean {
    const value = this.configService.get<unknown>(
      GrpcConstants.CONFIG_CLIENT_FALLBACK_HTTP,
    );
    return toBooleanFlag(value, true);
  }

  /**
   * 执行一次强类型消息的 gRPC 调用，成功还原为 {code,msg,data} 形态；幂等请求遇瞬时错误按候选目标各尝试一次后按幂等与开关规则回退 HTTP
   */
  async callJson(
    options: GrpcClientRequestOptions,
    httpFallback: () => Promise<Record<string, unknown>>,
  ): Promise<Record<string, unknown>> {
    const enabled = this.isClientEnabled();
    this.logAssembledOnce(options.serviceName, enabled);
    if (!enabled) {
      return await httpFallback();
    }

    const startedAt = Date.now();
    const timeoutMs =
      options.timeoutMs && options.timeoutMs > 0
        ? options.timeoutMs
        : this.getTimeoutMs();
    const fallbackHttpEnabled = this.isFallbackHttpEnabled();

    let methodDef: grpc.MethodDefinition<GrpcWireMessage, GrpcWireMessage>;
    try {
      methodDef = this.getMethodDefinition(
        options.serviceFullName,
        options.rpcName,
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      this.recordGrpcAttempt(
        options.serviceName,
        `/${options.serviceFullName}/${options.rpcName}`,
        false,
        "internal",
        startedAt,
      );
      this.logger.error(
        GrpcConstants.CLIENT_RPC_FAILED(
          `/${options.serviceFullName}/${options.rpcName}`,
          "none",
          "LOCAL_LOAD_ERROR",
          message,
          Date.now() - startedAt,
          false,
        ),
      );
      throw BusinessException.badGateway(
        Messages.SERVICE_CALL_FAILED_RETRY_LATER(options.serviceName),
        ErrorIds.SERVICE_CALL_FAILED,
      );
    }

    const rpcPath = methodDef.path;
    let target = "none";
    let lastAttemptStartedAt = startedAt;

    try {
      const [candidates, metadata] = await Promise.all([
        this.resolveTargets(options.serviceName),
        this.buildMetadata(options),
      ]);
      const { requestFullName, responseFullName } =
        resolveGrpcMessageNames(methodDef);
      const assembled: Record<string, unknown> = {
        ...(options.params ?? {}),
      };
      if (options.body !== undefined && options.body !== null) {
        assembled.body = options.body;
      }
      const payload: GrpcWireMessage = toProtoMessage(
        requestFullName,
        assembled,
      );

      for (let i = 0; i < candidates.length; i++) {
        const candidate = candidates[i];
        if (!candidate) {
          continue;
        }
        target = candidate.target;
        const attemptStartedAt = Date.now();
        lastAttemptStartedAt = attemptStartedAt;
        try {
          const response = await this.executeUnary(
            target,
            methodDef,
            payload,
            metadata,
            timeoutMs,
          );
          const decoded = fromProtoMessage(responseFullName, response);
          const parsed: unknown = Object.prototype.hasOwnProperty.call(
            decoded,
            "data",
          )
            ? (decoded.data ?? null)
            : null;

          this.recordGrpcAttempt(
            options.serviceName,
            rpcPath,
            true,
            "ok",
            attemptStartedAt,
          );
          if (this.isAccessLogEnabled()) {
            this.logger.info(
              GrpcConstants.CLIENT_OK(
                rpcPath,
                target,
                Date.now() - startedAt,
                this.countItems(parsed),
              ),
            );
          }
          return {
            code: HttpCode.OK,
            msg: GrpcConstants.SUCCESS_MSG,
            data: parsed ?? null,
          };
        } catch (attemptError) {
          const attemptParsed = parseGrpcError(
            attemptError,
            grpc.status.INTERNAL,
            Messages.SERVICE_CALL_FAILED_RETRY_LATER(options.serviceName),
          );
          const nextCandidate = candidates[i + 1];
          const willRetryTarget =
            options.idempotent === true &&
            nextCandidate !== undefined &&
            isTransientGrpcCode(attemptParsed.code);
          if (!willRetryTarget || !nextCandidate) {
            throw attemptError;
          }
          // 跨目标重试的每一次真实失败单独记一次尝试指标，最终抛出到外层处理的失败由外层统一记录
          this.recordGrpcAttempt(
            options.serviceName,
            rpcPath,
            false,
            grpcCodeName(attemptParsed.code).toLowerCase(),
            attemptStartedAt,
          );
          this.logger.warning(
            GrpcConstants.CLIENT_RETRY_TARGET(
              rpcPath,
              target,
              nextCandidate.target,
              grpcCodeName(attemptParsed.code),
              attemptParsed.details || attemptParsed.message,
            ),
          );
        }
      }
      throw new GrpcNoAvailableTargetError(
        "no healthy instance with valid grpc_port metadata",
      );
    } catch (error) {
      const isDiscoveryFailure = error instanceof GrpcNoAvailableTargetError;
      const safeMessage = Messages.SERVICE_CALL_FAILED_RETRY_LATER(
        options.serviceName,
      );
      const parsedError = parseGrpcError(
        error,
        isDiscoveryFailure ? grpc.status.UNAVAILABLE : grpc.status.INTERNAL,
        safeMessage,
      );
      const codeName = grpcCodeName(parsedError.code);
      const logReason = parsedError.details || parsedError.message;
      this.recordGrpcAttempt(
        options.serviceName,
        rpcPath,
        false,
        codeName.toLowerCase(),
        lastAttemptStartedAt,
      );
      // 寻址失败说明请求确定未发出到服务端，非幂等写在开关开启时也允许回退 HTTP
      const canFallback =
        fallbackHttpEnabled &&
        (isDiscoveryFailure ||
          (options.idempotent && isTransientGrpcCode(parsedError.code)));
      const acceptedMatch = options.acceptedHttpStatuses?.includes(
        parsedError.httpStatus,
      );

      if (isDiscoveryFailure) {
        this.logger.warning(
          GrpcConstants.CLIENT_DISCOVERY_FAILED(
            rpcPath,
            options.serviceName,
            logReason,
            canFallback
              ? GrpcConstants.NEXT_ACTION_FALLBACK_HTTP
              : GrpcConstants.NEXT_ACTION_THROW_ERROR,
          ),
        );
      } else if (acceptedMatch) {
        this.logger.warning(
          GrpcConstants.CLIENT_RPC_FAILED(
            rpcPath,
            target,
            codeName,
            logReason,
            Date.now() - startedAt,
            false,
          ),
        );
      } else if (isTransientGrpcCode(parsedError.code)) {
        this.logger.warning(
          GrpcConstants.CLIENT_RPC_FAILED(
            rpcPath,
            target,
            codeName,
            logReason,
            Date.now() - startedAt,
            canFallback,
          ),
        );
      } else {
        this.logger.error(
          GrpcConstants.CLIENT_RPC_FAILED(
            rpcPath,
            target,
            codeName,
            logReason,
            Date.now() - startedAt,
            false,
          ),
        );
      }

      if (canFallback) {
        grpcFallbacks.labels(options.serviceName, rpcPath).inc();
        try {
          const fallbackResult = await httpFallback();
          this.logger.warning(
            GrpcConstants.CLIENT_FALLBACK(
              rpcPath,
              target,
              `${codeName}: ${logReason}`,
              options.httpFallbackPath,
              true,
              Date.now() - startedAt,
            ),
          );
          return fallbackResult;
        } catch (fallbackError) {
          const fallbackMessage =
            fallbackError instanceof Error
              ? fallbackError.message
              : String(fallbackError);
          this.logger.error(
            GrpcConstants.CLIENT_FALLBACK(
              rpcPath,
              target,
              `${codeName}: ${logReason}; fallbackError=${fallbackMessage}`,
              options.httpFallbackPath,
              false,
              Date.now() - startedAt,
            ),
          );
          throw fallbackError;
        }
      }

      if (acceptedMatch) {
        return {
          code: parsedError.httpStatus,
          msg: parsedError.message,
          data: null,
        };
      }

      if (isDiscoveryFailure) {
        throw BusinessException.serviceUnavailable(
          Messages.SERVICE_NO_AVAILABLE_INSTANCE(options.serviceName),
          ErrorIds.NO_AVAILABLE_SERVICE_INSTANCE,
        );
      }

      throw new BusinessException(
        parsedError.message || safeMessage,
        parsedError.httpStatus || HttpCode.BAD_GATEWAY,
        ErrorIds.SERVICE_CALL_FAILED,
      );
    }
  }

  /**
   * 执行单次底层 unary RPC 请求并设置绝对 deadline，独立成方法便于单测替换传输层
   */
  executeUnary(
    target: string,
    methodDef: grpc.MethodDefinition<GrpcWireMessage, GrpcWireMessage>,
    payload: GrpcWireMessage,
    metadata: grpc.Metadata,
    timeoutMs: number,
  ): Promise<GrpcWireMessage> {
    const client = this.getOrCreateClient(target);
    this.clientInFlight.set(target, (this.clientInFlight.get(target) ?? 0) + 1);
    return new Promise<GrpcWireMessage>((resolve, reject) => {
      try {
        client.makeUnaryRequest<GrpcWireMessage, GrpcWireMessage>(
          methodDef.path,
          methodDef.requestSerialize,
          methodDef.responseDeserialize,
          payload,
          metadata,
          { deadline: Date.now() + timeoutMs },
          (error: grpc.ServiceError | null, value?: GrpcWireMessage) => {
            this.releaseInFlight(target);
            if (error) {
              reject(error);
              return;
            }
            resolve(value ?? {});
          },
        );
      } catch (error) {
        this.releaseInFlight(target);
        reject(error instanceof Error ? error : new Error(String(error)));
      }
    });
  }

  /**
   * 从 Nacos 解析按轮询起点轮转后的全部健康 gRPC 候选目标列表，供单次调用内按序跨目标重试且每个目标最多尝试一次
   */
  async resolveTargets(serviceName: string): Promise<ResolvedTarget[]> {
    let instances: NacosInstance[] = [];
    try {
      instances =
        (await this.nacosService.getServiceInstances(serviceName)) ?? [];
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      throw new GrpcNoAvailableTargetError(`nacos lookup failed: ${message}`);
    }

    const targets: string[] = [];
    for (const instance of instances) {
      if (instance.healthy === false || instance.enabled === false) {
        continue;
      }
      const grpcPort = Number(
        instance.metadata?.[GrpcConstants.GRPC_PORT_METADATA_KEY],
      );
      if (
        !instance.ip ||
        !Number.isInteger(grpcPort) ||
        grpcPort < 1 ||
        grpcPort > 65535
      ) {
        continue;
      }
      targets.push(`${instance.ip}:${grpcPort}`);
    }

    const uniqueTargets = Array.from(new Set(targets));
    this.pruneClients(serviceName, uniqueTargets);
    if (uniqueTargets.length === 0) {
      throw new GrpcNoAvailableTargetError(
        "no healthy instance with valid grpc_port metadata",
      );
    }

    for (const item of uniqueTargets) {
      if (!this.isShuttingDown) {
        this.pendingCloseTargets.delete(item);
      }
      if (this.clients.has(item)) {
        this.clientServiceName.set(item, serviceName);
      }
    }

    const currentIndex = this.roundRobinCounters.get(serviceName) || 0;
    this.roundRobinCounters.set(serviceName, currentIndex + 1);
    const startIndex = currentIndex % uniqueTargets.length;
    const rotatedTargets = [
      ...uniqueTargets.slice(startIndex),
      ...uniqueTargets.slice(0, startIndex),
    ];
    for (const item of rotatedTargets) {
      this.clientServiceName.set(item, serviceName);
    }
    return rotatedTargets.map((target) => ({ target }));
  }

  /**
   * 从 Nacos 查询健康且带合法 grpc_port 的实例并轮询选出首个目标 ip:port，无可用实例抛寻址错误
   */
  async resolveTarget(serviceName: string): Promise<ResolvedTarget> {
    const candidates = await this.resolveTargets(serviceName);
    const first = candidates[0];
    if (!first) {
      throw new GrpcNoAvailableTargetError(
        "no healthy instance with valid grpc_port metadata",
      );
    }
    return first;
  }

  /**
   * 按目标地址获取或创建缓存复用的 gRPC Client 长连接，并记录最后使用时间
   */
  getOrCreateClient(target: string): grpc.Client {
    this.clientLastUsedAt.set(target, Date.now());
    const existing = this.clients.get(target);
    if (existing) {
      if (!this.isShuttingDown) {
        this.pendingCloseTargets.delete(target);
      }
      return existing;
    }
    const client = new grpc.Client(
      target,
      grpc.credentials.createInsecure(),
      this.buildChannelOptions(),
    );
    this.clients.set(target, client);
    return client;
  }

  /**
   * 清理指定服务下已不在健康列表中的缓存连接及全局超时闲置连接，关闭底层 channel 并释放缓存
   */
  pruneClients(
    serviceName?: string,
    activeTargets?: readonly string[],
    now: number = Date.now(),
  ): void {
    for (const target of Array.from(this.clients.keys())) {
      const lastUsed = this.clientLastUsedAt.get(target) ?? 0;
      const idleExpired =
        now - lastUsed > GrpcConstants.CHANNEL_IDLE_TIMEOUT_MS;
      const removedFromDiscovery =
        serviceName !== undefined &&
        activeTargets !== undefined &&
        this.clientServiceName.get(target) === serviceName &&
        !activeTargets.includes(target);
      if (idleExpired || removedFromDiscovery) {
        // 有在途请求时标记延迟关闭，待请求结束后再释放 channel
        if ((this.clientInFlight.get(target) ?? 0) > 0) {
          this.pendingCloseTargets.add(target);
        } else {
          this.closeCachedClient(target);
        }
      }
    }
  }

  /**
   * 从内存描述符中按全限定服务名获取并缓存方法定义
   */
  getMethodDefinition(
    fullServiceName: string,
    rpcName: string,
  ): grpc.MethodDefinition<GrpcWireMessage, GrpcWireMessage> {
    let serviceDef = this.serviceDefs.get(fullServiceName);
    if (!serviceDef) {
      const pkg = getGrpcPackageDefinition();
      serviceDef = pkg[fullServiceName] as
        | protoLoader.ServiceDefinition
        | undefined;
      if (!serviceDef) {
        throw new Error(`gRPC client service not found: ${fullServiceName}`);
      }
      this.serviceDefs.set(fullServiceName, serviceDef);
    }
    const rawMethod = serviceDef[rpcName];
    if (!rawMethod) {
      throw new Error(
        `gRPC client method not found: ${fullServiceName}/${rpcName}`,
      );
    }
    return rawMethod as unknown as grpc.MethodDefinition<
      GrpcWireMessage,
      GrpcWireMessage
    >;
  }

  /**
   * 构建出站 metadata：内部 JWT、用户上下文头及当前 OTel 上下文的 traceparent
   */
  async buildMetadata(
    options: GrpcClientRequestOptions,
  ): Promise<grpc.Metadata> {
    const metadata = new grpc.Metadata();
    const userId = Number(this.cls.get<number>("userId") || 0);
    const internalToken = await this.internalTokenUtil.generateInternalToken(
      userId > 0 ? userId : -1,
      this.configService.get<string>("server.serviceName") || "nestjs",
    );
    metadata.set(
      GrpcConstants.META_INTERNAL_TOKEN,
      `${HeaderNames.BEARER_PREFIX}${internalToken}`,
    );
    metadata.set(HeaderNames.USER_ID_LOWER, String(userId || 0));

    const userName = (this.cls.get<string>("username") || "")
      .replace(/[^\x20-\x7E]/g, "")
      .trim();
    metadata.set(HeaderNames.USERNAME_LOWER, userName || "system");
    const sessionId = this.cls.get<string>("sessionId") || "";
    if (sessionId) {
      metadata.set(HeaderNames.SESSION_ID_LOWER, sessionId);
    }
    const token = this.cls.get<string>("token") || "";
    if (token) {
      metadata.set(
        HeaderNames.AUTHORIZATION_LOWER,
        `${HeaderNames.BEARER_PREFIX}${token}`,
      );
    }
    for (const [key, value] of Object.entries(options.headers ?? {})) {
      if (typeof value === "string") {
        metadata.set(key.toLowerCase(), value);
      }
    }

    // OTel grpc 插桩会在 makeUnaryRequest 内部再次注入 CLIENT span 的 traceparent（set 幂等覆盖），这里兜底确保手动 carrier 也有传播头
    propagation.inject(context.active(), metadata, {
      set: (carrier: grpc.Metadata, key: string, value: string): void => {
        carrier.set(key, value);
      },
    });
    return metadata;
  }

  /**
   * 读取客户端成功访问日志开关，未配置默认开启
   */
  isAccessLogEnabled(): boolean {
    const value = this.configService.get<unknown>(
      GrpcConstants.CONFIG_CLIENT_ACCESS_LOG,
    );
    return toBooleanFlag(value, true);
  }

  /**
   * 读取客户端默认单次超时毫秒数，非法或缺省回退 30000ms
   */
  getTimeoutMs(): number {
    const timeout = Number(
      this.configService.get<unknown>(GrpcConstants.CONFIG_CLIENT_TIMEOUT),
    );
    return Number.isFinite(timeout) && timeout > 0
      ? timeout
      : GrpcConstants.DEFAULT_CLIENT_TIMEOUT_MS;
  }

  /**
   * 读取单次收发消息长度上限（默认 32 MiB），支持通过配置键覆盖
   */
  getMaxMessageLength(configKey: string): number {
    const value = Number(this.configService.get<unknown>(configKey));
    return Number.isFinite(value) && value > 0
      ? value
      : GrpcConstants.DEFAULT_MAX_MESSAGE_LENGTH;
  }

  /**
   * 写入本次 gRPC 尝试的联动下游指标与专属 gRPC 指标（与 HTTP 兜底指标互不重复）
   */
  private recordGrpcAttempt(
    serviceName: string,
    rpcPath: string,
    ok: boolean,
    grpcCodeLabel: string,
    startedAt: number,
  ): void {
    const seconds = Math.max(0, Date.now() - startedAt) / 1000;
    const outcome = ok ? "success" : "failure";
    clientRequests.labels(serviceName, "gRPC", outcome).inc();
    clientDuration.labels(serviceName, "gRPC").observe(seconds);
    grpcClientRequests.labels(serviceName, rpcPath, grpcCodeLabel).inc();
    grpcClientDuration.labels(serviceName, rpcPath).observe(seconds);
  }

  /**
   * 递减目标在途请求计数，归零后执行延迟关闭标记
   */
  private releaseInFlight(target: string): void {
    const remaining: number = (this.clientInFlight.get(target) ?? 0) - 1;
    if (remaining > 0) {
      this.clientInFlight.set(target, remaining);
      return;
    }
    this.clientInFlight.delete(target);
    if (this.pendingCloseTargets.has(target)) {
      this.closeCachedClient(target);
    }
  }

  /**
   * 等待停机延迟关闭的在途客户端全部归零关闭
   */
  private waitForPendingClose(): Promise<void> {
    if (this.clients.size === 0 || this.pendingCloseTargets.size === 0) {
      return Promise.resolve();
    }
    return new Promise<void>((resolve): void => {
      this.shutdownCloseWaiters.add(resolve);
    });
  }

  /**
   * 关闭并移除单个缓存 target 的客户端连接
   */
  private closeCachedClient(target: string): void {
    const client = this.clients.get(target);
    this.clients.delete(target);
    this.clientLastUsedAt.delete(target);
    this.clientServiceName.delete(target);
    this.clientInFlight.delete(target);
    this.pendingCloseTargets.delete(target);
    if (client) {
      try {
        client.close();
      } catch {
        // 单个连接关闭异常不影响其余缓存清理
      }
    }
    if (
      this.shutdownCloseWaiters.size > 0 &&
      (this.clients.size === 0 || this.pendingCloseTargets.size === 0)
    ) {
      this.shutdownCloseWaiters.forEach((resolve): void => resolve());
      this.shutdownCloseWaiters.clear();
    }
  }

  /**
   * 构建 grpc-js Channel 选项，默认收发上限均为 32 MiB
   */
  private buildChannelOptions(): Record<string, number> {
    const maxSize = this.getMaxMessageLength(
      GrpcConstants.CONFIG_CLIENT_MAX_MESSAGE_SIZE,
    );
    return {
      "grpc.max_receive_message_length": maxSize,
      "grpc.max_send_message_length": maxSize,
    };
  }

  /**
   * 每个目标下游服务打一次 L4 协议开关装配日志
   */
  private logAssembledOnce(serviceName: string, enabled: boolean): void {
    if (this.loggedAssembledTargets.has(serviceName)) {
      return;
    }
    this.loggedAssembledTargets.add(serviceName);
    this.logger.info(
      GrpcConstants.CLIENT_ASSEMBLED(
        serviceName,
        enabled,
        this.isFallbackHttpEnabled(),
        this.isAccessLogEnabled(),
        this.getTimeoutMs(),
      ),
    );
  }

  /**
   * 统计响应数据条数用于成功摘要日志
   */
  private countItems(value: unknown): number {
    if (Array.isArray(value)) {
      return value.length;
    }
    return value === null || value === undefined ? 0 : 1;
  }
}
