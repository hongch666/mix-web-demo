package rpcclient

import (
	"context"
	"net"
	"strconv"
	"strings"

	"app/common/constants"
	"app/common/keys"

	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	otelcodes "go.opentelemetry.io/otel/codes"
	oteltrace "go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
)

// metadataCarrier 将 gRPC metadata.MD 适配为 OTel TextMapCarrier，键统一按小写处理
type metadataCarrier metadata.MD

// Get 按小写键名读取首个 metadata 值
func (c metadataCarrier) Get(key string) string {
	vals := c[strings.ToLower(key)]
	if len(vals) == 0 {
		return ""
	}
	return vals[0]
}

// Set 覆盖写入指定键的 metadata 值
func (c metadataCarrier) Set(key string, value string) {
	c[strings.ToLower(key)] = []string{value}
}

// Keys 返回当前 carrier 的全部键名
func (c metadataCarrier) Keys() []string {
	keys := make([]string, 0, len(c))
	for k := range c {
		keys = append(keys, k)
	}
	return keys
}

// otelUnaryClientInterceptor 为每次出站 RPC 创建 CLIENT span 并向 metadata 注入 W3C traceparent
func otelUnaryClientInterceptor(
	ctx context.Context,
	method string,
	req, reply any,
	cc *grpc.ClientConn,
	invoker grpc.UnaryInvoker,
	opts ...grpc.CallOption,
) error {
	spanName := strings.TrimPrefix(method, "/")
	serviceName, rpcMethod := splitFullMethod(spanName)
	host, port := splitTargetAddress(cc.Target())

	tracer := otel.Tracer(constants.GRPCClientTracerName)
	spanCtx, span := tracer.Start(ctx, spanName,
		oteltrace.WithSpanKind(oteltrace.SpanKindClient),
		oteltrace.WithAttributes(
			attribute.String("rpc.system", "grpc"),
			attribute.String("rpc.service", serviceName),
			attribute.String("rpc.method", rpcMethod),
			attribute.String("server.address", host),
			attribute.Int("server.port", port),
		),
	)
	defer span.End()

	existingMD, _ := metadata.FromOutgoingContext(spanCtx)
	outMD := existingMD.Copy()
	carrier := metadataCarrier(outMD)
	otel.GetTextMapPropagator().Inject(spanCtx, carrier)
	spanCtx = metadata.NewOutgoingContext(spanCtx, outMD)
	spanCtx = oteltrace.ContextWithSpan(spanCtx, span)

	err := invoker(spanCtx, method, req, reply, cc, opts...)
	code := status.Code(err)
	span.SetAttributes(attribute.Int("rpc.grpc.status_code", int(code)))
	if err == nil {
		span.SetStatus(otelcodes.Ok, "")
	} else {
		span.SetStatus(otelcodes.Error, status.Convert(err).Message())
		span.RecordError(err)
	}
	return err
}

// authUnaryClientInterceptor 注入内部令牌与用户上下文 metadata，规则对齐 HTTP injectContextHeaders
func (c *Client) authUnaryClientInterceptor(
	ctx context.Context,
	method string,
	req, reply any,
	cc *grpc.ClientConn,
	invoker grpc.UnaryInvoker,
	opts ...grpc.CallOption,
) error {
	cfg := c.Snapshot()
	existingMD, _ := metadata.FromOutgoingContext(ctx)
	outMD := existingMD.Copy()

	userID, _ := ctx.Value(keys.UserIDKey).(int64)
	username, _ := ctx.Value(keys.UsernameKey).(string)
	sessionID, _ := ctx.Value(keys.SessionIDKey).(string)
	userToken, _ := ctx.Value(keys.TokenKey).(string)

	outMD.Set(constants.GRPCMetadataUserID, strconv.FormatInt(userID, 10))
	if username != "" {
		outMD.Set(constants.GRPCMetadataUsername, username)
	}
	if sessionID != "" {
		outMD.Set(constants.GRPCMetadataSessionID, sessionID)
	}
	if userToken != "" {
		outMD.Set(constants.GRPCMetadataAuthorization, constants.BearerPrefix+userToken)
	}

	if cfg.TokenGenerator != nil {
		tokenUserID := userID
		if tokenUserID <= 0 {
			tokenUserID = -1
		}
		tokenService := cfg.ServiceName
		if tokenService == "" {
			tokenService = constants.InternalTokenServiceName
		}
		token, err := cfg.TokenGenerator(tokenUserID, tokenService)
		if err != nil {
			return status.Error(codes.Unauthenticated, constants.GRPCUnauthenticatedDetail)
		}
		outMD.Set(constants.GRPCMetadataInternalToken, constants.BearerPrefix+token)
	}

	outCtx := metadata.NewOutgoingContext(ctx, outMD)
	return invoker(outCtx, method, req, reply, cc, opts...)
}

// splitFullMethod 从去掉前导斜杠的全路径中拆出服务全名与方法名
func splitFullMethod(trimmedMethod string) (string, string) {
	parts := strings.SplitN(trimmedMethod, "/", 2)
	if len(parts) == 2 {
		return parts[0], parts[1]
	}
	return trimmedMethod, ""
}

// splitTargetAddress 解析 gRPC target 中的主机与端口，兼容带 scheme 前缀的 target
func splitTargetAddress(target string) (string, int) {
	hostPart := target
	if idx := strings.LastIndex(target, "///"); idx >= 0 {
		hostPart = target[idx+3:]
	}
	host, portText, err := net.SplitHostPort(hostPart)
	if err != nil {
		return hostPart, 0
	}
	port, _ := strconv.Atoi(portText)
	return host, port
}
