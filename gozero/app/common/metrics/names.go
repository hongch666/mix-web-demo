package metrics

import (
	"strings"

	"google.golang.org/grpc/codes"
)

const (
	NameClientRequests  = "mix_client_requests_total"
	NameClientDuration  = "mix_client_request_duration_seconds"
	NameTaskRuns        = "mix_task_runs_total"
	NameTaskDuration    = "mix_task_duration_seconds"
	NameTaskLastSuccess = "mix_task_last_success_timestamp_seconds"
	NameSearchRequests  = "mix_search_requests_total"
	NameSearchDuration  = "mix_search_duration_seconds"

	// NameGRPCClientRequests gRPC 客户端请求计数指标名
	NameGRPCClientRequests = "mix_grpc_client_requests_total"
	// NameGRPCClientDuration gRPC 客户端请求耗时直方图指标名
	NameGRPCClientDuration = "mix_grpc_client_request_duration_seconds"
	// NameGRPCFallback gRPC 回退 HTTP 计数指标名
	NameGRPCFallback = "mix_grpc_fallback_total"
	// NameGRPCServerRequests gRPC 服务端请求计数指标名
	NameGRPCServerRequests = "mix_grpc_server_requests_total"
	// NameGRPCServerDuration gRPC 服务端请求耗时直方图指标名
	NameGRPCServerDuration = "mix_grpc_server_request_duration_seconds"

	LabelTargetService = "target_service"
	LabelMethod        = "method"
	LabelOutcome       = "outcome"
	LabelTask          = "task"
	LabelResult        = "result"
	LabelMode          = "mode"
	// LabelRPCMethod gRPC 完整 RPC 路径标签名
	LabelRPCMethod = "rpc_method"
	// LabelGRPCCode gRPC 状态码标签名
	LabelGRPCCode = "grpc_code"
	// MethodLabelGRPC 联动 mix_client_* 指标时标识 gRPC 尝试的方法标签值
	MethodLabelGRPC = "gRPC"
)

var grpcCodeLabels = map[codes.Code]string{
	codes.OK:                 "ok",
	codes.Canceled:           "cancelled",
	codes.Unknown:            "unknown",
	codes.InvalidArgument:    "invalid_argument",
	codes.DeadlineExceeded:   "deadline_exceeded",
	codes.NotFound:           "not_found",
	codes.AlreadyExists:      "already_exists",
	codes.PermissionDenied:   "permission_denied",
	codes.ResourceExhausted:  "resource_exhausted",
	codes.FailedPrecondition: "failed_precondition",
	codes.Aborted:            "aborted",
	codes.OutOfRange:         "out_of_range",
	codes.Unimplemented:      "unimplemented",
	codes.Internal:           "internal",
	codes.Unavailable:        "unavailable",
	codes.DataLoss:           "data_loss",
	codes.Unauthenticated:    "unauthenticated",
}

// GRPCCodeLabel 将 gRPC 状态码转为受控小写标签值，如 ok、deadline_exceeded
func GRPCCodeLabel(code codes.Code) string {
	if label, ok := grpcCodeLabels[code]; ok {
		return label
	}
	return strings.ToLower(code.String())
}
