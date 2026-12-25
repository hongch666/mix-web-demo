package rpcserver

import (
	"context"
	"errors"
	"fmt"
	"net"
	"strconv"
	"strings"
	"time"

	"app/common/constants"
	"app/common/keys"
	"app/common/metrics"
	"app/common/rpcclient"
	"app/common/utils"

	"github.com/golang-jwt/jwt/v5"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	otelcodes "go.opentelemetry.io/otel/codes"
	oteltrace "go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/peer"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/proto"
)

// metadataCarrier 将入站 metadata.MD 适配为 OTel TextMapCarrier，键名统一小写
type metadataCarrier metadata.MD

// Get 按小写键名读取首个 metadata 值
func (c metadataCarrier) Get(key string) string {
	vals := c[strings.ToLower(key)]
	if len(vals) == 0 {
		return ""
	}
	return vals[0]
}

// Set 写入指定键的 metadata 值
func (c metadataCarrier) Set(key string, value string) {
	c[strings.ToLower(key)] = []string{value}
}

// Keys 返回全部 metadata 键名
func (c metadataCarrier) Keys() []string {
	keys := make([]string, 0, len(c))
	for k := range c {
		keys = append(keys, k)
	}
	return keys
}

// otelUnaryServerInterceptor 提取上游 traceparent 并创建 SERVER span，使业务与日志沿用同一 trace_id
func otelUnaryServerInterceptor(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
	md, _ := metadata.FromIncomingContext(ctx)
	extracted := otel.GetTextMapPropagator().Extract(ctx, metadataCarrier(md))

	spanName := strings.TrimPrefix(info.FullMethod, "/")
	rpcService, rpcMethod := splitFullMethod(spanName)
	peerAddr := peerAddress(ctx)
	peerHost, peerPort := splitPeerAddress(peerAddr)

	tracer := otel.Tracer(constants.GRPCServerTracerName)
	spanCtx, span := tracer.Start(extracted, spanName,
		oteltrace.WithSpanKind(oteltrace.SpanKindServer),
		oteltrace.WithAttributes(
			attribute.String("rpc.system", "grpc"),
			attribute.String("rpc.service", rpcService),
			attribute.String("rpc.method", rpcMethod),
			attribute.String("peer.address", peerHost),
			attribute.Int("peer.port", peerPort),
		),
	)
	defer span.End()

	spanCtx = oteltrace.ContextWithSpan(spanCtx, span)
	resp, err := handler(spanCtx, req)
	code := status.Code(err)
	span.SetAttributes(attribute.Int("rpc.grpc.status_code", int(code)))
	if err == nil {
		span.SetStatus(otelcodes.Ok, "")
	} else {
		span.SetStatus(otelcodes.Error, status.Convert(err).Message())
		span.RecordError(err)
	}
	return resp, err
}

// metricsUnaryServerInterceptor 记录服务端每次 RPC 的计数与耗时，包含鉴权失败与业务异常状态码
func metricsUnaryServerInterceptor(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
	start := time.Now()
	resp, err := handler(ctx, req)
	code := status.Code(err)
	metrics.GRPCServerRequests.WithLabelValues(info.FullMethod, metrics.GRPCCodeLabel(code)).Inc()
	metrics.GRPCServerDuration.WithLabelValues(info.FullMethod).Observe(time.Since(start).Seconds())
	return resp, err
}

// serverAuthInterceptor 校验内部令牌并把用户上下文写入 gRPC handler ctx
type serverAuthInterceptor struct {
	tokenUtil *utils.InternalTokenUtil
	logger    *utils.ZeroLogger
}

// newAuthUnaryServerInterceptor 构造服务端内部令牌校验拦截器
func newAuthUnaryServerInterceptor(tokenUtil *utils.InternalTokenUtil, logger *utils.ZeroLogger) grpc.UnaryServerInterceptor {
	interceptor := &serverAuthInterceptor{tokenUtil: tokenUtil, logger: logger}
	return interceptor.unary
}

// unary 执行令牌提取、验签与上下文键写入，失败返回 Unauthenticated 并打 L12 WARNING
func (s *serverAuthInterceptor) unary(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
	md, _ := metadata.FromIncomingContext(ctx)
	rpcPath := info.FullMethod
	peerAddr := peerAddress(ctx)

	rawToken := firstMetadata(md, constants.GRPCMetadataInternalToken)
	if rawToken == "" {
		rawToken = firstMetadata(md, constants.GRPCMetadataXInternalToken)
	}
	tokenStr := stripBearer(rawToken)
	if tokenStr == "" {
		return s.reject(ctx, rpcPath, peerAddr, constants.GRPCAuthCategoryMissing)
	}
	if s.tokenUtil == nil {
		return s.reject(ctx, rpcPath, peerAddr, constants.GRPCAuthCategoryInvalid)
	}

	claims, err := s.tokenUtil.ValidateInternalToken(tokenStr)
	if err != nil {
		if errors.Is(err, jwt.ErrTokenExpired) {
			return s.reject(ctx, rpcPath, peerAddr, constants.GRPCAuthCategoryExpired)
		}
		return s.reject(ctx, rpcPath, peerAddr, constants.GRPCAuthCategoryInvalid)
	}
	if claims.ExpiresAt != nil && claims.ExpiresAt.Before(time.Now()) {
		return s.reject(ctx, rpcPath, peerAddr, constants.GRPCAuthCategoryExpired)
	}

	userID := claims.UserID
	if uidText := firstMetadata(md, constants.GRPCMetadataUserID); uidText != "" {
		if parsed, parseErr := strconv.ParseInt(uidText, 10, 64); parseErr == nil {
			userID = parsed
		}
	}
	username := firstMetadata(md, constants.GRPCMetadataUsername)
	sessionID := firstMetadata(md, constants.GRPCMetadataSessionID)
	userToken := stripBearerStrict(firstMetadata(md, constants.GRPCMetadataAuthorization))

	newCtx := context.WithValue(ctx, keys.InternalTokenKey, tokenStr)
	newCtx = context.WithValue(newCtx, keys.UserIDKey, userID)
	newCtx = context.WithValue(newCtx, keys.UsernameKey, username)
	newCtx = context.WithValue(newCtx, keys.SessionIDKey, sessionID)
	newCtx = context.WithValue(newCtx, keys.TokenKey, userToken)
	return handler(newCtx, req)
}

// reject 记录不含令牌原文的鉴权失败警告日志并返回 Unauthenticated 状态
func (s *serverAuthInterceptor) reject(ctx context.Context, rpcPath, peerAddr, category string) (any, error) {
	if s.logger != nil {
		s.logger.WithContext(ctx).Warningf(constants.GRPCServerAuthFailLog, rpcPath, peerAddr, category)
	}
	return nil, status.Error(codes.Unauthenticated, constants.GRPCUnauthenticatedDetail)
}

// serverLogInterceptor 统一处理访问日志、业务/异常分级日志与 panic 保护
type serverLogInterceptor struct {
	logger    *utils.ZeroLogger
	accessLog bool
}

// newLoggingUnaryServerInterceptor 构造服务端访问与错误日志拦截器
func newLoggingUnaryServerInterceptor(logger *utils.ZeroLogger, accessLog bool) grpc.UnaryServerInterceptor {
	interceptor := &serverLogInterceptor{logger: logger, accessLog: accessLog}
	return interceptor.unary
}

// unary 包住 handler 执行并集中记录 L9/L10/L11 日志，捕获 panic 转为 INTERNAL 防止崩进程
func (s *serverLogInterceptor) unary(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (resp any, err error) {
	start := time.Now()
	rpcPath := info.FullMethod
	peerAddr := peerAddress(ctx)

	defer func() {
		panicVal := recover()
		if panicVal != nil {
			resp = nil
			err = status.Error(codes.Internal, fmt.Sprintf(constants.GRPCStatusDetailFormat, constants.HttpInternalServerError, constants.GRPCInternalErrorText))
		}
		s.logResult(ctx, rpcPath, peerAddr, start, resp, err, panicVal)
	}()

	return handler(ctx, req)
}

// logResult 按结果与状态码输出分级日志，accessLog 仅控制成功日志
func (s *serverLogInterceptor) logResult(ctx context.Context, rpcPath, peerAddr string, start time.Time, resp any, err error, panicVal any) {
	if s.logger == nil {
		return
	}
	logger := s.logger.WithContext(ctx)
	duration := time.Since(start).Milliseconds()
	if err == nil {
		if s.accessLog {
			logger.Infof(constants.GRPCServerAccessLog, rpcPath, peerAddr, duration, responseItemCount(resp))
		}
		return
	}

	st, ok := status.FromError(err)
	if !ok {
		st = status.New(codes.Internal, err.Error())
	}
	code := st.Code()
	msg := st.Message()
	httpStatus := httpStatusFromDetail(msg, code)
	switch code {
	case codes.InvalidArgument, codes.Unauthenticated, codes.PermissionDenied, codes.NotFound, codes.AlreadyExists, codes.FailedPrecondition, codes.ResourceExhausted:
		logger.Warningf(constants.GRPCServerWarnLog, rpcPath, peerAddr, code.String(), httpStatus, msg, duration)
	default:
		errType := any(err)
		if panicVal != nil {
			errType = panicVal
		}
		logger.Errorf(constants.GRPCServerErrorLog, rpcPath, peerAddr, code.String(), httpStatus, msg, duration, errType)
	}
}

// responseItemCount 从强类型 protobuf 响应中计算响应条数摘要，非 protobuf 响应返回 0
func responseItemCount(resp any) int {
	msg, ok := resp.(proto.Message)
	if !ok {
		return 0
	}
	return rpcclient.ResponseItemCount(msg)
}

// httpStatusFromDetail 优先从 [httpStatus] 详情前缀解析原 HTTP 状态码，缺失时按 gRPC code 映射
func httpStatusFromDetail(msg string, code codes.Code) int {
	if strings.HasPrefix(msg, "[") {
		if end := strings.Index(msg, "]"); end > 1 {
			if parsed, err := strconv.Atoi(msg[1:end]); err == nil {
				return parsed
			}
		}
	}
	switch code {
	case codes.InvalidArgument:
		return constants.HttpBadRequest
	case codes.Unauthenticated:
		return constants.HttpUnauthorized
	case codes.PermissionDenied:
		return constants.HttpForbidden
	case codes.NotFound:
		return 404
	case codes.AlreadyExists:
		return constants.HttpConflict
	case codes.FailedPrecondition:
		return 422
	case codes.ResourceExhausted:
		return constants.HttpTooManyRequests
	case codes.Unavailable:
		return constants.HttpServiceUnavailable
	default:
		return constants.HttpInternalServerError
	}
}

// firstMetadata 从 metadata 中取指定键首个非空值，兼容大小写差异由 metadata 库保证
func firstMetadata(md metadata.MD, key string) string {
	vals := md.Get(key)
	for _, v := range vals {
		if v != "" {
			return v
		}
	}
	return ""
}

// stripBearer 宽松剥离 Bearer 前缀，兼容直接传原 JWT 的场景
func stripBearer(raw string) string {
	raw = strings.TrimSpace(raw)
	if len(raw) > len(constants.BearerPrefix) && strings.EqualFold(raw[:len(constants.BearerPrefix)], constants.BearerPrefix) {
		return strings.TrimSpace(raw[len(constants.BearerPrefix):])
	}
	return raw
}

// stripBearerStrict 严格对齐 HTTP extractBearerToken 行为，仅剥离 Bearer 前缀，无前缀返回空串
func stripBearerStrict(raw string) string {
	if len(raw) > len(constants.BearerPrefix) && strings.HasPrefix(raw, constants.BearerPrefix) {
		return raw[len(constants.BearerPrefix):]
	}
	return ""
}

// peerAddress 提取客户端对端地址字符串，无对端信息时返回 unknown
func peerAddress(ctx context.Context) string {
	p, ok := peer.FromContext(ctx)
	if !ok || p == nil || p.Addr == nil {
		return "unknown"
	}
	return p.Addr.String()
}

// splitFullMethod 从去掉前导斜杠的全路径拆出服务全名与方法名
func splitFullMethod(trimmed string) (string, string) {
	parts := strings.SplitN(trimmed, "/", 2)
	if len(parts) == 2 {
		return parts[0], parts[1]
	}
	return trimmed, ""
}

// splitPeerAddress 解析对端地址中的主机与端口
func splitPeerAddress(peerAddr string) (string, int) {
	host, portText, err := net.SplitHostPort(peerAddr)
	if err != nil {
		return peerAddr, 0
	}
	port, _ := strconv.Atoi(portText)
	return host, port
}
