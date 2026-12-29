package constants

// ===== gRPC 元数据键与默认参数 =====

const (
	// ===== gRPC 元数据键 =====

	// 内部令牌兼容元数据键，小写形式便于 gRPC metadata 查找
	GRPCMetadataXInternalToken = "x-internal-token"
	// 用户 ID 元数据键，与 X-User-Id 请求头对应
	GRPCMetadataUserID = "x-user-id"
	// 用户名元数据键，与 X-Username 请求头对应
	GRPCMetadataUsername = "x-username"
	// 会话 ID 元数据键，与 X-Session-Id 请求头对应
	GRPCMetadataSessionID = "x-session-id"
	// 用户访问令牌元数据键，与 Authorization 请求头对应
	GRPCMetadataAuthorization = "authorization"
	// 内部令牌元数据键，出站注入与服务端鉴权共用
	GRPCMetadataInternalToken = "internal-token"
	// Nacos 实例元数据中携带 gRPC 端口值的键
	GRPCInstanceMetadataPortKey = "grpc_port"

	// ===== gRPC 默认参数 =====

	// GoZero gRPC 服务端默认监听端口，对应 HTTP 8082 加 10000
	GRPCDefaultServerPort = 18082
	// Nacos 默认分组名，与现有 HTTP 服务发现保持一致
	NacosDefaultGroupName = "DEFAULT_GROUP"
	// gRPC 客户端 OTel Tracer 名称，动态从全局 TracerProvider 获取
	GRPCClientTracerName = "gozero-grpc-client"
	// gRPC 服务端 OTel Tracer 名称，动态从全局 TracerProvider 获取
	GRPCServerTracerName = "gozero-grpc-server"
)

// ===== gRPC 鉴权与错误映射文案 =====

const (
	// ===== 鉴权失败类别 =====

	// 内部令牌缺失类别
	GRPCAuthCategoryMissing = "missing"
	// 内部令牌过期类别
	GRPCAuthCategoryExpired = "expired"
	// 内部令牌无效类别（签名或格式错误）
	GRPCAuthCategoryInvalid = "invalid"

	// ===== 状态详情与对外文案 =====

	// 鉴权失败对外返回详情，不携带任何令牌内容
	GRPCUnauthenticatedDetail = "内部令牌缺失或无效"
	// 未预期异常对外返回的安全提示文案
	GRPCInternalErrorText = "系统内部错误"
	// gRPC 状态详情模板，[原HTTP状态码] 加空格加业务消息
	GRPCStatusDetailFormat = "[%d] %s"
)

// ===== gRPC 客户端日志模板 =====

const (
	// ===== 装配与调用结果日志 =====

	// L4 客户端协议开关装配日志
	GRPCClientAssembleLog = "[gRPC] client config targetService=%s enabled=%v fallbackHttp=%v accessLog=%v timeoutMs=%d"
	// L5 客户端成功访问日志
	GRPCClientSuccessLog = "[gRPC] client path=%s target=%s duration=%dms status=OK items=%d"
	// L6 客户端寻址失败日志
	GRPCClientDiscoveryFailLog = "[gRPC] client discovery failed rpcPath=%s serviceName=%s reason=%s target=none action=%s"
	// L7 客户端 RPC 失败日志
	GRPCClientFailLog = "[gRPC] client path=%s target=%s code=%s duration=%dms willFallback=%v error=%s"
	// 幂等调用在瞬时失败或通道失败时切换下一候选 gRPC 目标的日志模板
	GRPCClientRetryTargetLog = "[gRPC] client retry next target rpcPath=%s fromTarget=%s nextTarget=%s code=%s"
	// L14 客户端连接建立或释放异常日志
	GRPCClientChannelWarnLog = "[gRPC] client channel warning target=%s action=%s error=%v"

	// ===== 回退日志 =====

	// L8 回退触发日志
	GRPCClientFallbackLog = "[gRPC] client fallback rpcPath=%s target=%s code=%s reason=%s fallbackPath=%s"
	// L8 回退 HTTP 成功完成日志
	GRPCClientFallbackDoneLog = "[gRPC] client fallback success rpcPath=%s fallbackPath=%s totalDuration=%dms"
	// L8 回退 HTTP 也失败日志
	GRPCClientFallbackFailLog = "[gRPC] client fallback failed rpcPath=%s fallbackPath=%s totalDuration=%dms error=%v"

	// ===== 回退后续动作描述 =====

	// 寻址或调用失败后继续回退 HTTP 的动作说明
	GRPCActionFallbackHTTP = "fallback_http"
	// 寻址或调用失败后直接返回错误的动作说明
	GRPCActionReturnError = "return_error"
)

// ===== gRPC 服务端日志模板 =====

const (
	// ===== 服务端生命周期日志 =====

	// L1 服务端启动成功日志
	GRPCServerStartedLog = "[gRPC] server started service=%s listen=%s"
	// L2 服务端启动失败降级日志
	GRPCServerStartFailLog = "[gRPC] server start failed service=%s listen=%s errType=%T err=%v，已降级为仅 HTTP，未注册 grpc_port"
	// 服务端后台 Serve 异常退出日志
	GRPCServerServeFailLog = "[gRPC] server serve exited unexpectedly listen=%s error=%v"
	// 服务端开关关闭时的提示日志
	GRPCServerDisabledLog = "[gRPC] server disabled service=%s"
	// Nacos 写入 grpc_port 元数据成功日志
	GRPCNacosMetadataSuccessLog = "[gRPC] nacos grpc_port metadata registered service=%s grpcPort=%d"
	// Nacos 写入 grpc_port 元数据失败日志，ready=false 表示补写成功前服务发现尚未声明 gRPC 能力
	GRPCNacosMetadataFailLog = "[gRPC] nacos grpc_port metadata update failed service=%s grpcPort=%d ready=false retryingInBackground=%v error=%v"

	// ===== 服务端请求与鉴权日志 =====

	// L9 服务端成功访问日志
	GRPCServerAccessLog = "[gRPC] server path=%s peer=%s duration=%dms code=OK items=%d"
	// L10 服务端业务或参数异常日志
	GRPCServerWarnLog = "[gRPC] server path=%s peer=%s code=%s httpStatus=%d message=%s duration=%dms"
	// L11 服务端未预期异常日志
	GRPCServerErrorLog = "[gRPC] server path=%s peer=%s code=%s httpStatus=%d message=%s duration=%dms errType=%T"
	// L12 服务端鉴权失败日志，绝不输出令牌原文
	GRPCServerAuthFailLog = "[gRPC] auth failed rpcPath=%s peer=%s category=%s"
)
