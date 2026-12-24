import { Injectable } from "@nestjs/common";
import type {
  GrpcBusinessHandler,
  GrpcHandlerRegistration,
} from "./grpc.interface";

/**
 * gRPC 业务处理器注册表，由各业务域注册器在实例化时填充，供服务端统一分发调用
 */
@Injectable()
export class GrpcHandlerRegistry {
  private readonly handlers = new Map<string, GrpcHandlerRegistration>();

  /**
   * 注册一个 RPC 方法对应的业务处理器与可选的调用方服务名约束
   */
  register(
    rpcName: string,
    handler: GrpcBusinessHandler,
    requiredServiceName?: string,
  ): void {
    this.handlers.set(rpcName, { handler, requiredServiceName });
  }

  /**
   * 按 proto RPC 名称查询已注册的处理器配置，未注册返回 undefined
   */
  get(rpcName: string): GrpcHandlerRegistration | undefined {
    return this.handlers.get(rpcName);
  }
}
