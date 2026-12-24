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
} from "./grpc.interface";

/**
 * Nacos 实例中的 gRPC 目标筛选结果
 */
interface ResolvedTarget {
  target: string;
}

/**
 * gRPC 客户端服务，负责按 Nacos grpc_port 寻址、缓存复用连接、注入内部令牌与链路头、执行单次超时调用与合规 HTTP 回退
 */
@Injectable()
export class GrpcClientService implements OnModuleDestroy {
  private readonly clients = new Map<string, grpc.Client>();
  private readonly serviceDefs = new Map<
    string,
    protoLoader.ServiceDefinition
  >();
  private readonly roundRobinCounters = new Map<string, number>();
  private readonly loggedAssembledTargets = new Set<string>();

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
   * 模块销毁时关闭所有缓存的 gRPC Client 并清空缓存池
   */
  onModuleDestroy(): void {
    const count = this.clients.size;
    this.clients.forEach((client) => {
      try {
        client.close();
      } catch {
        // 关闭连接异常不阻断停机流程
      }
    });
    this.clients.clear();
    if (count > 0) {
      this.logger.debug(GrpcConstants.CHANNEL_CLOSED(count));
    }
  }

  /**
   * 判断客户端是否开启优先 gRPC 调用，未显式配置时默认关闭以保护存量纯 HTTP 单测
   */
  isClientEnabled(): boolean {
    const value = this.configService.get<unknown>(
      GrpcConstants.CONFIG_CLIENT_ENABLED,
    );
    return value === true || value === "true";
  }

  /**
   * 判断只读幂等接口是否允许自动回退 HTTP，未配置时默认允许
   */
  isFallbackHttpEnabled(): boolean {
    const value = this.configService.get<unknown>(
      GrpcConstants.CONFIG_CLIENT_FALLBACK_HTTP,
    );
    return toBooleanFlag(value, true);
  }

  /**
   * 执行一次强类型消息的 gRPC 调用，成功还原为 {code,msg,data} 形态，按幂等与错误码规则回退 HTTP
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
    const fallbackAllowedByFlag =
      options.idempotent && this.isFallbackHttpEnabled();

    let methodDef: grpc.MethodDefinition<GrpcWireMessage, GrpcWireMessage>;
    try {
      methodDef = this.getMethodDefinition(
        options.serviceFullName,
        options.rpcName,
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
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

    try {
      target = (await this.resolveTarget(options.serviceName)).target;
      const metadata = await this.buildMetadata(options);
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
    } catch (error) {
      const isDiscoveryFailure = error instanceof GrpcNoAvailableTargetError;
      const parsedError = parseGrpcError(
        error,
        isDiscoveryFailure ? grpc.status.UNAVAILABLE : grpc.status.INTERNAL,
      );
      const codeName = grpcCodeName(parsedError.code);
      const reason = parsedError.message;
      const canFallback =
        fallbackAllowedByFlag &&
        (isDiscoveryFailure ||
          parsedError.code === grpc.status.UNAVAILABLE ||
          parsedError.code === grpc.status.DEADLINE_EXCEEDED);
      const acceptedMatch = options.acceptedHttpStatuses?.includes(
        parsedError.httpStatus,
      );

      if (isDiscoveryFailure) {
        this.logger.warning(
          GrpcConstants.CLIENT_DISCOVERY_FAILED(
            rpcPath,
            options.serviceName,
            reason,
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
            reason,
            Date.now() - startedAt,
            false,
          ),
        );
      } else if (
        parsedError.code === grpc.status.UNAVAILABLE ||
        parsedError.code === grpc.status.DEADLINE_EXCEEDED
      ) {
        this.logger.warning(
          GrpcConstants.CLIENT_RPC_FAILED(
            rpcPath,
            target,
            codeName,
            reason,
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
            reason,
            Date.now() - startedAt,
            false,
          ),
        );
      }

      if (canFallback) {
        try {
          const fallbackResult = await httpFallback();
          this.logger.warning(
            GrpcConstants.CLIENT_FALLBACK(
              rpcPath,
              target,
              `${codeName}: ${reason}`,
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
              `${codeName}: ${reason}; fallbackError=${fallbackMessage}`,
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
        reason || Messages.UNKNOWN_ERROR,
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
    return new Promise<GrpcWireMessage>((resolve, reject) => {
      client.makeUnaryRequest<GrpcWireMessage, GrpcWireMessage>(
        methodDef.path,
        methodDef.requestSerialize,
        methodDef.responseDeserialize,
        payload,
        metadata,
        { deadline: Date.now() + timeoutMs },
        (error: grpc.ServiceError | null, value?: GrpcWireMessage) => {
          if (error) {
            reject(error);
            return;
          }
          resolve(value ?? {});
        },
      );
    });
  }

  /**
   * 从 Nacos 查询健康且带合法 grpc_port 的实例并轮询选出目标 ip:port，无可用实例抛寻址错误
   */
  async resolveTarget(serviceName: string): Promise<ResolvedTarget> {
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
    if (uniqueTargets.length === 0) {
      throw new GrpcNoAvailableTargetError(
        "no healthy instance with valid grpc_port metadata",
      );
    }

    const currentIndex = this.roundRobinCounters.get(serviceName) || 0;
    this.roundRobinCounters.set(serviceName, currentIndex + 1);
    const selected =
      uniqueTargets[currentIndex % uniqueTargets.length] ??
      uniqueTargets[0] ??
      "";
    return { target: selected };
  }

  /**
   * 按目标地址获取或创建缓存复用的 gRPC Client 长连接
   */
  getOrCreateClient(target: string): grpc.Client {
    const existing = this.clients.get(target);
    if (existing) {
      return existing;
    }
    const client = new grpc.Client(target, grpc.credentials.createInsecure());
    this.clients.set(target, client);
    return client;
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
   * 读取客户端默认单次超时毫秒数，非法或缺省回退 3000ms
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
