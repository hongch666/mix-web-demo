/**
 * gRPC 强类型消息在 plain object 形态下的结构，字段键名随编解码方向为 proto 字段名或 json_name
 */
export type GrpcWireMessage = Record<string, unknown>;

/**
 * 业务域注册的 gRPC 处理器，入参为解析后的路径查询参数与请求体对象，返回未包装的 data 业务数据
 */
export type GrpcBusinessHandler = (
  params: Record<string, unknown>,
  body: unknown,
) => Promise<unknown>;

/**
 * 单个 RPC 在注册表中的处理器及鉴权约束
 */
export interface GrpcHandlerRegistration {
  handler: GrpcBusinessHandler;
  requiredServiceName?: string;
  serviceFullName?: string;
  rpcName?: string;
}

/**
 * Nacos 实例解析出的单个 gRPC 目标地址
 */
export interface ResolvedTarget {
  target: string;
}

/**
 * 客户端发起一次强类型 gRPC 调用的参数与回退策略
 */
export interface GrpcClientRequestOptions {
  serviceName: string;
  serviceFullName: string;
  rpcName: string;
  params?: Record<string, unknown>;
  body?: unknown;
  idempotent: boolean;
  httpFallbackPath: string;
  acceptedHttpStatuses?: readonly number[];
  headers?: Record<string, string>;
  timeoutMs?: number;
}
