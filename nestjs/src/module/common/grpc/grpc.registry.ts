import { Messages } from "src/common/constants";
import { Injectable } from "@nestjs/common";
import { getGrpcPackageDefinition } from "./grpcCodec";
import type {
  GrpcBusinessHandler,
  GrpcHandlerRegistration,
} from "./grpc.interface";

/**
 * gRPC 业务处理器注册表，以完整 RPC 路径索引避免跨 service 同名方法覆盖，供服务端统一分发调用
 */
@Injectable()
export class GrpcHandlerRegistry {
  private readonly handlers = new Map<string, GrpcHandlerRegistration>();
  private readonly byRpcName = new Map<string, GrpcHandlerRegistration[]>();
  private readonly serviceFullNames = new Set<string>();

  /**
   * 注册一个 RPC 方法对应的业务处理器与可选的调用方服务名约束，重复注册同一路由时抛出冲突错误
   */
  register(
    rpcName: string,
    handler: GrpcBusinessHandler,
    requiredServiceName?: string,
    serviceFullName?: string,
  ): void {
    const resolvedService =
      serviceFullName ?? this.resolveServiceFullName(rpcName);
    const key = resolvedService
      ? `/${resolvedService}/${rpcName}`
      : `/${rpcName}`;
    if (this.handlers.has(key)) {
      throw new Error(`${Messages.GRPC_HANDLER_DUPLICATE_PREFIX}${key}`);
    }
    const registration: GrpcHandlerRegistration = {
      handler,
      requiredServiceName,
      serviceFullName: resolvedService,
      rpcName,
    };
    this.handlers.set(key, registration);
    const list = this.byRpcName.get(rpcName) ?? [];
    list.push(registration);
    this.byRpcName.set(rpcName, list);
    if (resolvedService) {
      this.serviceFullNames.add(resolvedService);
    }
  }

  /**
   * 按完整路径 /serviceFullName/rpcName、serviceFullName + rpcName 或兼容的 rpcName 查询注册项
   */
  get(
    rpcNameOrPath: string,
    serviceFullName?: string,
  ): GrpcHandlerRegistration | undefined {
    if (serviceFullName) {
      return this.handlers.get(`/${serviceFullName}/${rpcNameOrPath}`);
    }
    if (rpcNameOrPath.startsWith("/")) {
      return this.handlers.get(rpcNameOrPath);
    }
    const direct = this.handlers.get(`/${rpcNameOrPath}`);
    if (direct) {
      return direct;
    }
    const candidates = this.byRpcName.get(rpcNameOrPath) ?? [];
    return candidates.length === 1 ? candidates[0] : undefined;
  }

  /**
   * 按完整 gRPC 路由（/package.Service/RpcName）精确查询已注册的处理器
   */
  getByPath(rpcPath: string): GrpcHandlerRegistration | undefined {
    return this.handlers.get(rpcPath);
  }

  /**
   * 汇总当前实际注册了 RPC 处理器的所有 proto service 全限定名，供服务端动态挂载
   */
  getServiceFullNames(): string[] {
    return Array.from(this.serviceFullNames);
  }

  /**
   * 在 proto 包描述中查找包含指定 RPC 的唯一 service 全名，未找到或跨服务同名时返回 undefined
   */
  private resolveServiceFullName(rpcName: string): string | undefined {
    const pkg = getGrpcPackageDefinition() as unknown as Record<
      string,
      Record<string, { path?: unknown }> | undefined
    >;
    let matched: string | undefined;
    for (const [name, serviceDef] of Object.entries(pkg)) {
      if (!serviceDef || typeof serviceDef !== "object") {
        continue;
      }
      const method = serviceDef[rpcName];
      if (
        method &&
        typeof method === "object" &&
        typeof method.path === "string"
      ) {
        if (matched) {
          return undefined;
        }
        matched = name;
      }
    }
    return matched;
  }
}
