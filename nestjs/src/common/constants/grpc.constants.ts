/**
 * gRPC 协议、配置键、元数据键与日志消息常量
 */
export class GrpcConstants {
  // ===== gRPC 日志格式函数 =====

  /** 构造服务端启动成功的日志消息 */
  static readonly SERVER_STARTED = (
    serviceName: string,
    listenAddress: string,
  ): string =>
    `[gRPC] server started service=${serviceName} listen=${listenAddress}`;

  /** 构造服务端启动失败降级为仅 HTTP 的错误日志消息 */
  static readonly SERVER_START_FAILED = (
    port: number,
    errorName: string,
    errorMessage: string,
  ): string =>
    `[gRPC] server start failed port=${port} error=${errorName}: ${errorMessage}，已降级为仅 HTTP，未注册 grpc_port`;

  /** 构造服务端 RPC 成功访问日志消息 */
  static readonly SERVER_ACCESS_LOG = (
    rpcPath: string,
    peer: string,
    durationMs: number,
    items: number,
  ): string =>
    `[gRPC] server path=${rpcPath} peer=${peer} duration=${durationMs}ms code=OK items=${items}`;

  /** 构造服务端业务异常日志消息 */
  static readonly SERVER_BIZ_ERROR = (
    rpcPath: string,
    grpcCode: string,
    httpStatus: number,
    message: string,
    durationMs: number,
  ): string =>
    `[gRPC] server biz error path=${rpcPath} code=${grpcCode} httpStatus=${httpStatus} msg=${message} duration=${durationMs}ms`;

  /** 构造服务端未预期异常日志消息 */
  static readonly SERVER_UNEXPECTED_ERROR = (
    rpcPath: string,
    errorName: string,
    message: string,
    durationMs: number,
  ): string =>
    `[gRPC] server unexpected error path=${rpcPath} error=${errorName}: ${message} duration=${durationMs}ms`;

  /** 构造服务端鉴权失败日志消息，不包含任何令牌原文 */
  static readonly AUTH_FAILED = (
    rpcPath: string,
    peer: string,
    reason: string,
    durationMs: number,
  ): string =>
    `[gRPC] auth failed path=${rpcPath} peer=${peer} reason=${reason} duration=${durationMs}ms`;

  /** 构造客户端协议开关装配信息日志消息 */
  static readonly CLIENT_ASSEMBLED = (
    serviceName: string,
    enabled: boolean,
    fallbackHttp: boolean,
    accessLog: boolean,
    timeoutMs: number,
  ): string =>
    `[gRPC] client assembled target=${serviceName} enabled=${enabled} fallbackHttp=${fallbackHttp} accessLog=${accessLog} timeoutMs=${timeoutMs}`;

  /** 构造客户端 RPC 成功访问日志消息 */
  static readonly CLIENT_OK = (
    rpcPath: string,
    target: string,
    durationMs: number,
    items: number,
  ): string =>
    `[gRPC] client path=${rpcPath} target=${target} duration=${durationMs}ms status=OK items=${items}`;

  /** 构造客户端寻址失败日志消息，reason 固定标记 discovery_not_found 并附原始详情 */
  static readonly CLIENT_DISCOVERY_FAILED = (
    rpcPath: string,
    serviceName: string,
    reason: string,
    nextAction: string,
  ): string =>
    `[gRPC] client discovery failed path=${rpcPath} service=${serviceName} reason=discovery_not_found detail=${reason} target=none next=${nextAction}`;

  /** 构造客户端 RPC 失败日志消息 */
  static readonly CLIENT_RPC_FAILED = (
    rpcPath: string,
    target: string,
    code: string,
    message: string,
    durationMs: number,
    willFallback: boolean,
  ): string =>
    `[gRPC] client failed path=${rpcPath} target=${target} code=${code} msg=${message} duration=${durationMs}ms fallback=${willFallback}`;

  /** 构造客户端幂等请求切换下一 gRPC 候选目标的告警日志消息 */
  static readonly CLIENT_RETRY_TARGET = (
    rpcPath: string,
    target: string,
    nextTarget: string,
    code: string,
    reason: string,
  ): string =>
    `[gRPC] client retry next target path=${rpcPath} target=${target} nextTarget=${nextTarget} code=${code} reason=${reason}`;

  /** 构造客户端回退 HTTP 结果日志消息 */
  static readonly CLIENT_FALLBACK = (
    rpcPath: string,
    target: string,
    reason: string,
    fallbackPath: string,
    ok: boolean,
    totalMs: number,
  ): string =>
    `[gRPC] client fallback path=${rpcPath} target=${target} reason=${reason} fallbackPath=${fallbackPath} ok=${ok} total=${totalMs}ms`;

  /** 构造客户端关闭缓存连接池的日志消息 */
  static readonly CHANNEL_CLOSED = (count: number): string =>
    `[gRPC] client channels closed count=${count}`;

  /** 构造 Nacos 实例 metadata 更新失败的告警日志消息 */
  static readonly NACOS_GRPC_METADATA_FAILED = (errorMessage: string): string =>
    `[gRPC] update Nacos instance grpc_port metadata failed: ${errorMessage}`;

  /** 构造 Nacos 客户端未就绪时无法更新 metadata 的告警日志消息 */
  static readonly NACOS_NOT_READY = (): string =>
    "[gRPC] Nacos instance not registered yet, skip writing grpc_port metadata";

  /** 构造异步邮件发送失败的错误日志消息 */
  static readonly MAIL_SEND_FAILED = (message: string): string =>
    `[gRPC] async mail verification send failed: ${message}`;

  // ===== gRPC 配置键与默认值 =====

  /** Nacos 实例 metadata 中记录 gRPC 端口的键名 */
  static readonly GRPC_PORT_METADATA_KEY = "grpc_port";

  /** 服务端启用开关的配置键 */
  static readonly CONFIG_SERVER_ENABLED = "grpc.server.enabled";

  /** 服务端监听端口的配置键 */
  static readonly CONFIG_SERVER_PORT = "grpc.server.port";

  /** 服务端成功访问日志开关的配置键 */
  static readonly CONFIG_SERVER_ACCESS_LOG = "grpc.server.accessLog";

  /** 客户端优先 gRPC 开关的配置键 */
  static readonly CONFIG_CLIENT_ENABLED = "grpc.client.enabled";

  /** 客户端只读幂等回退 HTTP 开关的配置键 */
  static readonly CONFIG_CLIENT_FALLBACK_HTTP = "grpc.client.fallbackHttp";

  /** 客户端单次调用超时毫秒数的配置键 */
  static readonly CONFIG_CLIENT_TIMEOUT = "grpc.client.timeout";

  /** 客户端成功访问日志开关的配置键 */
  static readonly CONFIG_CLIENT_ACCESS_LOG = "grpc.client.accessLog";

  /** 服务端单次收发消息字节上限的配置键 */
  static readonly CONFIG_SERVER_MAX_MESSAGE_SIZE = "grpc.server.maxMessageSize";

  /** 客户端单次收发消息字节上限的配置键 */
  static readonly CONFIG_CLIENT_MAX_MESSAGE_SIZE = "grpc.client.maxMessageSize";

  /** gRPC 服务端默认监听端口 */
  static readonly DEFAULT_SERVER_PORT = 18083;

  /** gRPC 客户端默认单次超时毫秒数 */
  static readonly DEFAULT_CLIENT_TIMEOUT_MS = 30000;

  /** gRPC 默认单次收发消息长度上限（32 MiB） */
  static readonly DEFAULT_MAX_MESSAGE_LENGTH = 32 * 1024 * 1024;

  /** gRPC 客户端缓存 Channel 最大闲置毫秒数（10 分钟） */
  static readonly CHANNEL_IDLE_TIMEOUT_MS = 10 * 60 * 1000;

  /** 服务端优雅停机等待超时毫秒数 */
  static readonly SHUTDOWN_TIMEOUT_MS = 5000;

  /** gRPC 服务端默认绑定地址 */
  static readonly BIND_ADDRESS = "0.0.0.0";

  /** 统一成功响应中的 msg 字段值 */
  static readonly SUCCESS_MSG = "success";

  // ===== gRPC 客户端回退动作描述 =====

  /** 寻址失败后回退 HTTP 的动作标识 */
  static readonly NEXT_ACTION_FALLBACK_HTTP = "fallback_http";

  /** 寻址失败后直接抛出错误的动作标识 */
  static readonly NEXT_ACTION_THROW_ERROR = "throw_error";

  // ===== gRPC 元数据键与鉴权错误 =====

  /** gRPC metadata 中内部令牌的键名 */
  static readonly META_INTERNAL_TOKEN = "internal-token";

  /** gRPC metadata 中内部令牌的备用键名 */
  static readonly META_INTERNAL_TOKEN_ALT = "x-internal-token";

  /** 内部令牌缺失或无效时的对外提示 */
  static readonly TOKEN_MISSING_OR_INVALID_MSG = "内部令牌缺失或无效";

  /** 鉴权失败类别：令牌缺失 */
  static readonly AUTH_CATEGORY_MISSING = "missing";

  /** 鉴权失败类别：令牌过期 */
  static readonly AUTH_CATEGORY_EXPIRED = "expired";

  /** 鉴权失败类别：令牌无效 */
  static readonly AUTH_CATEGORY_INVALID = "invalid";

  /** 鉴权失败类别：调用方服务名不匹配 */
  static readonly AUTH_CATEGORY_SERVICE_MISMATCH = "service_mismatch";
}
