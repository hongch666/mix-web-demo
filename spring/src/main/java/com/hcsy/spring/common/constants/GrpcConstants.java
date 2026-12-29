package com.hcsy.spring.common.constants;

/**
 * gRPC 客户端寻址、跨目标重试与 HTTP 回退常量
 */
public final class GrpcConstants {

    /**
     * 聚合 gRPC 客户端元数据键名、状态标签与重试回退标识常量
     */
    private GrpcConstants() {
    }

    // ===== 服务发现与元数据 =====

    /** 服务实例元数据中声明 gRPC 监听端口的键名，与 Nacos 元数据契约保持一致 */
    public static final String METADATA_KEY_GRPC_PORT = "grpc_port";
    /** 服务实例元数据中标记实例健康状态的键名 */
    public static final String METADATA_KEY_HEALTHY = "healthy";
    /** 服务实例元数据中标记实例启用状态的键名 */
    public static final String METADATA_KEY_ENABLED = "enabled";
    /** 元数据中表示关闭状态的布尔值字面量，比较时忽略大小写 */
    public static final String METADATA_VALUE_FALSE = "false";
    /** gRPC 出站 metadata 中携带内部令牌的键名 */
    public static final String GRPC_METADATA_INTERNAL_TOKEN = "internal-token";
    /** gRPC 出站 metadata 中携带用户 ID 的键名 */
    public static final String GRPC_METADATA_USER_ID = "x-user-id";
    /** gRPC 出站 metadata 中携带用户名的键名 */
    public static final String GRPC_METADATA_USERNAME = "x-username";
    /** gRPC 出站 metadata 中携带会话 ID 的键名 */
    public static final String GRPC_METADATA_SESSION_ID = "x-session-id";
    /** gRPC 出站 metadata 中携带访问令牌的键名 */
    public static final String GRPC_METADATA_AUTHORIZATION = "authorization";

    // ===== 状态码与调用描述 =====

    /** gRPC 成功状态的小写指标标签，与 Prometheus 告警规则保持一致 */
    public static final String GRPC_CODE_OK = "ok";
    /** gRPC 调用因下游关闭被取消时使用的取消原因说明 */
    public static final String CANCEL_REASON_CALL_CANCELLED = "reactor cancelled";
    /** gRPC 成功状态但未收到响应消息时写入的状态描述 */
    public static final String STATUS_DESCRIPTION_EMPTY_RESPONSE = "gRPC 响应为空";
    /** gRPC 响应 data 字段反序列化或映射失败时的业务异常提示 */
    public static final String MESSAGE_PARSE_DATA_FAILED = "gRPC 响应 data 解析失败";

    // ===== 跨目标重试与 HTTP 回退标识 =====

    /** 服务发现未找到可用 gRPC 实例时的原因标识 */
    public static final String REASON_DISCOVERY_NOT_FOUND = "discovery_not_found";
    /** 服务发现失败日志中表示未选定目标的占位值 */
    public static final String TARGET_NONE = "none";
    /** 日志中表示回退 HTTP 通道的动作标识 */
    public static final String ACTION_FALLBACK_HTTP = "fallback_http";
    /** 服务发现失败且未开启 HTTP 回退时日志中表示返回 503 的动作标识 */
    public static final String ACTION_ERROR_503 = "error_503";
    /** 瞬时 gRPC 失败日志中表示切换下一候选目标的动作标识 */
    public static final String ACTION_RETRY_NEXT_TARGET = "retry_next_target";
    /** 失败日志中表示不切换目标也不回退 HTTP 而直接抛出异常的动作标识 */
    public static final String ACTION_RETURN_ERROR = "return_error";
    /** 寻址失败回退 HTTP 时记录的无健康 gRPC 实例原因文案 */
    public static final String REASON_NO_HEALTHY_GRPC_INSTANCE = "无可用 grpc_port 实例";
    /** gRPC 寻址无可用实例且不可回退时抛出的业务异常消息模板 */
    public static final String MESSAGE_NO_AVAILABLE_INSTANCE_FORMAT = "未找到可用的 %s gRPC 实例";
    /** gRPC 客户端日志统一前缀，用于与 HTTP 日志区分 */
    public static final String GRPC_LOG_PREFIX = "[gRPC] ";
}
