import {
  HttpException,
  Injectable,
  OnApplicationBootstrap,
  OnModuleDestroy,
} from "@nestjs/common";
import { ConfigService } from "@nestjs/config";
import * as grpc from "@grpc/grpc-js";
import { ClsService } from "nestjs-cls";
import {
  GrpcConstants,
  HeaderNames,
  HttpCode,
  Messages,
} from "src/common/constants";
import { BusinessException } from "src/common/exceptions";
import { InternalTokenUtil, transformResponseKeys } from "src/common/utils";
import { LoggerService } from "src/module/common/logger";
import { NacosService } from "src/module/common/nacos";
import {
  grpcServerDuration,
  grpcServerRequests,
} from "src/module/common/telemetry";
import {
  fromProtoMessage,
  getGrpcPackageDefinition,
  resolveGrpcMessageNames,
  toProtoMessage,
} from "./grpcCodec";
import { GRPC_FIELD_TYPES } from "./grpcDescriptors";
import { grpcCodeName, httpStatusToGrpcCode } from "./grpc.errors";
import { toBooleanFlag } from "./grpc.util";
import { GrpcHandlerRegistry } from "./grpc.registry";
import type { GrpcBusinessHandler, GrpcWireMessage } from "./grpc.interface";

/**
 * 服务端业务异常按 WARNING 记录的预期 gRPC 状态码集合（4xx 语义）
 */
const EXPECTED_4XX_GRPC_CODES: ReadonlySet<number> = new Set([
  grpc.status.INVALID_ARGUMENT,
  grpc.status.UNAUTHENTICATED,
  grpc.status.PERMISSION_DENIED,
  grpc.status.NOT_FOUND,
  grpc.status.ALREADY_EXISTS,
  grpc.status.FAILED_PRECONDITION,
  grpc.status.RESOURCE_EXHAUSTED,
]);

/**
 * 统计响应业务结果条数，数组取长度，空值取 0，其余对象或标量计 1
 */
function countItems(value: unknown): number {
  if (Array.isArray(value)) {
    return value.length;
  }
  return value === null || value === undefined ? 0 : 1;
}

/**
 * gRPC 服务端生命周期服务，负责装配 18 个内部 RPC、统一鉴权与 CLS 上下文、错误映射及访问日志
 */
@Injectable()
export class GrpcServerService
  implements OnApplicationBootstrap, OnModuleDestroy
{
  private server?: grpc.Server;
  private running = false;

  /**
   * 构造 gRPC 服务端服务
   */
  constructor(
    private readonly configService: ConfigService,
    private readonly nacosService: NacosService,
    private readonly internalTokenUtil: InternalTokenUtil,
    private readonly logger: LoggerService,
    private readonly clsService: ClsService,
    private readonly registry: GrpcHandlerRegistry,
  ) {}

  /**
   * 应用引导完成后启动 gRPC 服务端，绑定失败只降级记录日志而不阻断 HTTP 服务
   */
  async onApplicationBootstrap(): Promise<void> {
    if (!this.isServerEnabled()) {
      return;
    }
    const port = this.getServerPort();
    const listenAddress = `${GrpcConstants.BIND_ADDRESS}:${port}`;
    const serviceName: string =
      this.configService.get<string>("server.serviceName") || "nestjs";

    try {
      const server = new grpc.Server(this.buildServerOptions());
      const pkg = getGrpcPackageDefinition();
      const serviceFullNames = this.registry.getServiceFullNames();
      for (const fullServiceName of serviceFullNames) {
        const serviceDef = pkg[fullServiceName] as
          | grpc.ServiceDefinition
          | undefined;
        if (!serviceDef) {
          throw new Error(
            `gRPC service definition missing: ${fullServiceName}`,
          );
        }
        server.addService(
          serviceDef,
          this.buildServiceImplementation(
            serviceDef,
          ) as grpc.UntypedServiceImplementation,
        );
      }

      await new Promise<void>((resolve) => {
        server.bindAsync(
          listenAddress,
          grpc.ServerCredentials.createInsecure(),
          (error, boundPort) => {
            if (error) {
              try {
                server.forceShutdown();
              } catch {
                // 启动失败的本地 server 清理失败不阻断降级
              }
              this.logger.error(
                GrpcConstants.SERVER_START_FAILED(
                  port,
                  error.name || "Error",
                  error.message || String(error),
                ),
              );
              resolve();
              return;
            }
            this.server = server;
            this.running = true;
            void this.finishBindSuccess(boundPort || port, serviceName)
              .then(resolve)
              .catch(resolve);
          },
        );
      });
    } catch (error) {
      if (this.server) {
        try {
          this.server.forceShutdown();
        } catch {
          // 强制关闭失败忽略，仅保证不阻断 HTTP 主服务
        }
      }
      this.server = undefined;
      this.running = false;
      const errorName = error instanceof Error ? error.name : "Error";
      const errorMessage =
        error instanceof Error ? error.message : String(error);
      this.logger.error(
        GrpcConstants.SERVER_START_FAILED(port, errorName, errorMessage),
      );
    }
  }

  /**
   * 模块销毁时优雅停机 gRPC 服务端，超时后强制断开并确保 Promise 正常结束
   */
  async onModuleDestroy(): Promise<void> {
    const server = this.server;
    this.server = undefined;
    this.running = false;
    if (!server) {
      return;
    }
    await new Promise<void>((resolve) => {
      const timer = setTimeout(() => {
        try {
          server.forceShutdown();
        } finally {
          resolve();
        }
      }, GrpcConstants.SHUTDOWN_TIMEOUT_MS);
      try {
        server.tryShutdown(() => {
          clearTimeout(timer);
          resolve();
        });
      } catch {
        clearTimeout(timer);
        try {
          server.forceShutdown();
        } finally {
          resolve();
        }
      }
    });
  }

  /**
   * 判断当前 gRPC 服务端是否已成功绑定并在运行
   */
  isRunning(): boolean {
    return this.running;
  }

  /**
   * 构建单个 unary RPC 包装处理器，统一处理鉴权、CLS、强类型消息编解码、L9/L10/L11/L12 日志
   */
  createUnaryHandler(
    rpcPath: string,
    businessFn?: GrpcBusinessHandler,
    requiredServiceName?: string,
  ): grpc.handleUnaryCall<GrpcWireMessage, GrpcWireMessage> {
    const rpcName = rpcPath.slice(rpcPath.lastIndexOf("/") + 1);
    const pkg = getGrpcPackageDefinition();
    const [serviceFullName, methodKey] = rpcPath.slice(1).split("/");
    const serviceDef = serviceFullName
      ? (pkg[serviceFullName] as grpc.ServiceDefinition | undefined)
      : undefined;
    const methodDef = methodKey
      ? (serviceDef?.[methodKey] as unknown as
          | {
              path: string;
              requestType?: unknown;
              responseType?: unknown;
            }
          | undefined)
      : undefined;
    const { requestFullName, responseFullName } = resolveGrpcMessageNames(
      methodDef ?? { path: rpcPath },
    );
    const responseSpec = GRPC_FIELD_TYPES[responseFullName];
    const hasDataField =
      responseSpec !== undefined &&
      Object.prototype.hasOwnProperty.call(responseSpec, "data");

    return (call, callback) => {
      const startedAt = Date.now();
      const duration = (): number => Date.now() - startedAt;
      const peer = this.safeGetPeer(call);
      let responded = false;

      const respond = (
        error: Error | null,
        value: GrpcWireMessage | null,
      ): void => {
        if (responded) {
          return;
        }
        responded = true;
        const statusCode = error
          ? typeof (error as { code?: unknown }).code === "number"
            ? ((error as unknown as { code: number }).code as grpc.status)
            : grpc.status.INTERNAL
          : grpc.status.OK;
        grpcServerRequests
          .labels(rpcPath, grpcCodeName(statusCode).toLowerCase())
          .inc();
        grpcServerDuration
          .labels(rpcPath)
          .observe(Math.max(0, duration()) / 1000);
        if (error) {
          callback(error as unknown as grpc.ServerErrorResponse, null);
        } else {
          callback(null, value);
        }
      };
      const fail = (
        grpcCode: grpc.status,
        httpStatus: number,
        message: string,
      ): void => {
        respond(
          Object.assign(new Error(message), {
            code: grpcCode,
            details: `[${httpStatus}] ${message}`,
          }),
          null,
        );
      };

      const run = async (): Promise<void> => {
        try {
          const metadata = call.metadata;
          const rawHeader =
            this.readFirstMetadata(
              metadata,
              GrpcConstants.META_INTERNAL_TOKEN,
            ) ||
            this.readFirstMetadata(
              metadata,
              GrpcConstants.META_INTERNAL_TOKEN_ALT,
            );
          const token = this.stripBearer(rawHeader);
          if (!token) {
            this.logger.warning(
              GrpcConstants.AUTH_FAILED(
                rpcPath,
                peer,
                GrpcConstants.AUTH_CATEGORY_MISSING,
                duration(),
              ),
            );
            fail(
              grpc.status.UNAUTHENTICATED,
              HttpCode.UNAUTHORIZED,
              GrpcConstants.TOKEN_MISSING_OR_INVALID_MSG,
            );
            return;
          }

          let claims: Awaited<
            ReturnType<InternalTokenUtil["validateInternalToken"]>
          >;
          try {
            claims = await this.internalTokenUtil.validateInternalToken(token);
          } catch (authError) {
            const expired =
              authError instanceof BusinessException &&
              authError.message === Messages.INTERNAL_TOKEN_EXPIRED;
            this.logger.warning(
              GrpcConstants.AUTH_FAILED(
                rpcPath,
                peer,
                expired
                  ? GrpcConstants.AUTH_CATEGORY_EXPIRED
                  : GrpcConstants.AUTH_CATEGORY_INVALID,
                duration(),
              ),
            );
            fail(
              grpc.status.UNAUTHENTICATED,
              HttpCode.UNAUTHORIZED,
              GrpcConstants.TOKEN_MISSING_OR_INVALID_MSG,
            );
            return;
          }

          const registration =
            this.registry.getByPath(rpcPath) ??
            this.registry.get(rpcName, serviceFullName);
          const expectedService =
            requiredServiceName ?? registration?.requiredServiceName;
          if (expectedService && claims.serviceName !== expectedService) {
            this.logger.warning(
              GrpcConstants.AUTH_FAILED(
                rpcPath,
                peer,
                GrpcConstants.AUTH_CATEGORY_SERVICE_MISMATCH,
                duration(),
              ),
            );
            fail(
              grpc.status.PERMISSION_DENIED,
              HttpCode.FORBIDDEN,
              Messages.SERVICE_NAME_MISMATCH,
            );
            return;
          }

          const userId =
            this.toPositiveUserId(claims.userId) ??
            this.toPositiveUserId(
              this.readFirstMetadata(metadata, HeaderNames.USER_ID_LOWER),
            );
          this.clsService.set("internalToken", token);
          this.clsService.set("userId", userId);
          this.clsService.set(
            "username",
            this.readFirstMetadata(metadata, HeaderNames.USERNAME_LOWER),
          );
          this.clsService.set(
            "sessionId",
            this.readFirstMetadata(metadata, HeaderNames.SESSION_ID_LOWER),
          );
          this.clsService.set(
            "token",
            this.stripBearer(
              this.readFirstMetadata(metadata, HeaderNames.AUTHORIZATION_LOWER),
            ),
          );

          const effectiveHandler = businessFn ?? registration?.handler;
          if (!effectiveHandler) {
            throw BusinessException.internalServerError(
              Messages.ERROR_DEFAULT_MSG,
            );
          }

          const decodedRequest = fromProtoMessage(
            requestFullName,
            call.request,
          );
          const { body: requestBody, ...params } = decodedRequest;
          const data = await effectiveHandler(params, requestBody);
          const transformed = transformResponseKeys(data);
          const wireResponse: GrpcWireMessage =
            hasDataField && responseFullName
              ? toProtoMessage(responseFullName, { data: transformed })
              : {};

          if (this.isAccessLogEnabled()) {
            this.logger.info(
              GrpcConstants.SERVER_ACCESS_LOG(
                rpcPath,
                peer,
                duration(),
                countItems(transformed),
              ),
            );
          }
          respond(null, wireResponse);
        } catch (error) {
          if (error instanceof HttpException) {
            const httpStatus = error.getStatus();
            const message = error.message || Messages.ERROR_DEFAULT_MSG;
            const grpcCode = httpStatusToGrpcCode(httpStatus);
            const line = GrpcConstants.SERVER_BIZ_ERROR(
              rpcPath,
              grpcCodeName(grpcCode),
              httpStatus,
              message,
              duration(),
            );
            if (EXPECTED_4XX_GRPC_CODES.has(grpcCode)) {
              this.logger.warning(line);
            } else {
              this.logger.error(line);
            }
            fail(grpcCode, httpStatus, message);
            return;
          }

          const message =
            error instanceof Error ? error.message : String(error);
          const name = error instanceof Error ? error.name : typeof error;
          this.logger.error(
            GrpcConstants.SERVER_UNEXPECTED_ERROR(
              rpcPath,
              name,
              message,
              duration(),
            ),
          );
          fail(
            grpc.status.INTERNAL,
            HttpCode.INTERNAL_SERVER_ERROR,
            Messages.ERROR_DEFAULT_MSG,
          );
        }
      };

      void this.clsService.run(run).catch((error: unknown) => {
        const message = error instanceof Error ? error.message : String(error);
        this.logger.error(
          GrpcConstants.SERVER_UNEXPECTED_ERROR(
            rpcPath,
            "ClsError",
            message,
            duration(),
          ),
        );
        fail(
          grpc.status.INTERNAL,
          HttpCode.INTERNAL_SERVER_ERROR,
          Messages.ERROR_DEFAULT_MSG,
        );
      });
    };
  }

  /**
   * 读取服务端启用开关，未配置时默认启用
   */
  isServerEnabled(): boolean {
    const value = this.configService.get<unknown>(
      GrpcConstants.CONFIG_SERVER_ENABLED,
    );
    return toBooleanFlag(value, true);
  }

  /**
   * 读取服务端成功访问日志开关，未配置时默认开启
   */
  isAccessLogEnabled(): boolean {
    const value = this.configService.get<unknown>(
      GrpcConstants.CONFIG_SERVER_ACCESS_LOG,
    );
    return toBooleanFlag(value, true);
  }

  /**
   * 读取服务端监听端口，未配置或非法时使用 18083
   */
  getServerPort(): number {
    const port = Number(
      this.configService.get<unknown>(GrpcConstants.CONFIG_SERVER_PORT),
    );
    return Number.isInteger(port) && port > 0
      ? port
      : GrpcConstants.DEFAULT_SERVER_PORT;
  }

  /**
   * 构建 gRPC Server 通道参数，默认单次收发上限 32 MiB 并支持配置覆盖
   */
  private buildServerOptions(): Record<string, number> {
    const maxSize = Number(
      this.configService.get<unknown>(
        GrpcConstants.CONFIG_SERVER_MAX_MESSAGE_SIZE,
      ),
    );
    const size =
      Number.isFinite(maxSize) && maxSize > 0
        ? maxSize
        : GrpcConstants.DEFAULT_MAX_MESSAGE_LENGTH;
    return {
      "grpc.max_receive_message_length": size,
      "grpc.max_send_message_length": size,
    };
  }

  /**
   * 为 proto 服务描述对象中的每个 unary RPC 建立注册表分发处理器
   */
  private buildServiceImplementation(
    serviceDef: grpc.ServiceDefinition,
  ): Record<string, grpc.handleUnaryCall<GrpcWireMessage, GrpcWireMessage>> {
    const implementation: Record<
      string,
      grpc.handleUnaryCall<GrpcWireMessage, GrpcWireMessage>
    > = {};
    for (const [key, methodDef] of Object.entries(serviceDef)) {
      const wrapped = this.createUnaryHandler(methodDef.path);
      implementation[key] = wrapped;
      if (methodDef.originalName) {
        implementation[methodDef.originalName] = wrapped;
      }
    }
    return implementation;
  }

  /**
   * 绑定成功后记录 L1 启动日志并向 Nacos 写入 grpc_port metadata
   */
  private async finishBindSuccess(
    port: number,
    serviceName: string,
  ): Promise<void> {
    this.logger.info(
      GrpcConstants.SERVER_STARTED(
        serviceName,
        `${GrpcConstants.BIND_ADDRESS}:${port}`,
      ),
    );
    try {
      await this.nacosService.setGrpcPort(port);
    } catch (error) {
      const message = error instanceof Error ? error.message : String(error);
      this.logger.warning(GrpcConstants.NACOS_GRPC_METADATA_FAILED(message));
    }
  }

  /**
   * 从 gRPC metadata 中读取指定键的首个字符串值
   */
  private readFirstMetadata(
    metadata: grpc.Metadata | undefined,
    key: string,
  ): string {
    if (!metadata || typeof metadata.get !== "function") {
      return "";
    }
    const values = metadata.get(key);
    const first = values[0];
    return first === undefined || first === null ? "" : String(first);
  }

  /**
   * 剥离令牌值开头的 Bearer 前缀并去除首尾空白
   */
  private stripBearer(value: string): string {
    const prefix = HeaderNames.BEARER_PREFIX;
    const trimmed = value.trim();
    return trimmed.startsWith(prefix)
      ? trimmed.slice(prefix.length).trim()
      : trimmed;
  }

  /**
   * 把未知值转换为正整数用户 ID，非正整数或非法值返回 undefined
   */
  private toPositiveUserId(value: unknown): number | undefined {
    if (value === undefined || value === null || value === "") {
      return undefined;
    }
    const num = Number(value);
    return Number.isInteger(num) && num > 0 ? num : undefined;
  }

  /**
   * 安全获取对端地址字符串，mock 或异常情况下返回 unknown
   */
  private safeGetPeer(
    call: grpc.ServerUnaryCall<GrpcWireMessage, GrpcWireMessage>,
  ): string {
    try {
      return typeof call.getPeer === "function" ? call.getPeer() : "unknown";
    } catch {
      return "unknown";
    }
  }
}
