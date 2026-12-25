package rpcserver

import (
	"context"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"sync"
	"testing"
	"time"

	"app/common/constants"
	"app/common/keys"
	"app/common/metrics"
	"app/common/utils"
	"app/internal/rpc/gozero/sqltoolspb"

	"github.com/prometheus/client_golang/prometheus"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/propagation"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
	oteltrace "go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/peer"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/types/known/wrapperspb"

	zerotrace "github.com/zeromicro/go-zero/core/trace"
)

func testLoggerWithDir(t *testing.T) (*utils.ZeroLogger, string) {
	t.Helper()
	dir := t.TempDir()
	logger, err := utils.NewZeroLogger(dir, true)
	assert.NoError(t, err)
	t.Cleanup(func() { _ = logger.Close() })
	return logger, dir
}

func readLogFile(t *testing.T, dir string) string {
	t.Helper()
	path := filepath.Join(dir, fmt.Sprintf("app_%s.log", time.Now().Format("2006-01-02")))
	b, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return ""
	}
	assert.NoError(t, err)
	return string(b)
}

func setupOTelTestProvider(t *testing.T) *tracetest.InMemoryExporter {
	t.Helper()
	exporter := tracetest.NewInMemoryExporter()
	tp := sdktrace.NewTracerProvider(sdktrace.WithSyncer(exporter))
	prevTP := otel.GetTracerProvider()
	prevProp := otel.GetTextMapPropagator()
	otel.SetTracerProvider(tp)
	otel.SetTextMapPropagator(propagation.TraceContext{})
	t.Cleanup(func() {
		_ = tp.Shutdown(context.Background())
		otel.SetTracerProvider(prevTP)
		otel.SetTextMapPropagator(prevProp)
	})
	return exporter
}

func serverInfo(method string) *grpc.UnaryServerInfo {
	return &grpc.UnaryServerInfo{FullMethod: method}
}

func TestOTelServerInterceptorExtractsUpstreamTraceAndSpanContext(t *testing.T) {
	exporter := setupOTelTestProvider(t)

	traceID, err := oteltrace.TraceIDFromHex("4bf92f3577b34da6a3ce929d0e0e4736")
	assert.NoError(t, err)
	spanID, err := oteltrace.SpanIDFromHex("00f067aa0ba902b7")
	assert.NoError(t, err)
	traceparent := fmt.Sprintf("00-%s-%s-01", traceID.String(), spanID.String())

	ctx := metadata.NewIncomingContext(context.Background(), metadata.Pairs("traceparent", traceparent))
	ctx = peer.NewContext(ctx, &peer.Peer{Addr: &net.TCPAddr{IP: net.ParseIP("127.0.0.1"), Port: 23456}})

	fullMethod := sqltoolspb.SqlToolsInternalService_GetTables_FullMethodName
	var gotTraceID string
	var gotLogTraceID string
	resp, err := otelUnaryServerInterceptor(ctx, wrapperspb.String("in"), serverInfo(fullMethod), func(hctx context.Context, req any) (any, error) {
		gotTraceID = oteltrace.SpanContextFromContext(hctx).TraceID().String()
		gotLogTraceID = zerotrace.TraceIDFromContext(hctx)
		return &sqltoolspb.GetTablesResponse{Data: []*sqltoolspb.GetTablesDataItem{{Table: "a"}, {Table: "b"}}}, nil
	})
	assert.NoError(t, err)
	assert.NotNil(t, resp)
	assert.Equal(t, traceID.String(), gotTraceID)
	assert.Equal(t, traceID.String(), gotLogTraceID)

	spans := exporter.GetSpans()
	assert.Len(t, spans, 1)
	assert.Equal(t, oteltrace.SpanKindServer, spans[0].SpanKind)
	assert.Equal(t, traceID.String(), spans[0].SpanContext.TraceID().String())
	assert.Equal(t, "0", intAttrValue(spans[0].Attributes, "rpc.grpc.status_code"))
}

func TestOTelServerSpanClosesOnAuthAbort(t *testing.T) {
	exporter := setupOTelTestProvider(t)
	logger, _ := testLoggerWithDir(t)
	authInterceptor := newAuthUnaryServerInterceptor(nil, logger)

	chain := func(ctx context.Context, req any, info *grpc.UnaryServerInfo, handler grpc.UnaryHandler) (any, error) {
		return otelUnaryServerInterceptor(ctx, req, info, func(hctx context.Context, hreq any) (any, error) {
			return authInterceptor(hctx, hreq, info, handler)
		})
	}

	fullMethod := sqltoolspb.SqlToolsInternalService_GetTables_FullMethodName
	_, err := chain(context.Background(), nil, serverInfo(fullMethod), func(context.Context, any) (any, error) {
		t.Fatal("鉴权失败不应进入业务 handler")
		return nil, nil
	})
	assert.Equal(t, codes.Unauthenticated, status.Code(err))

	spans := exporter.GetSpans()
	assert.Len(t, spans, 1, "鉴权提前 abort 也必须关闭 span")
	assert.Equal(t, "16", intAttrValue(spans[0].Attributes, "rpc.grpc.status_code"))
}

func intAttrValue(attrs []attribute.KeyValue, key string) string {
	for _, kv := range attrs {
		if string(kv.Key) == key {
			return fmt.Sprintf("%d", kv.Value.AsInt64())
		}
	}
	return ""
}

func TestAuthServerInterceptorValidTokenWritesContextValues(t *testing.T) {
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	assert.NoError(t, err)
	jwtToken, err := tokenUtil.GenerateInternalToken(88, "fastapi")
	assert.NoError(t, err)
	logger, _ := testLoggerWithDir(t)
	interceptor := newAuthUnaryServerInterceptor(tokenUtil, logger)

	ctx := metadata.NewIncomingContext(context.Background(), metadata.Pairs(
		constants.GRPCMetadataInternalToken, "Bearer "+jwtToken,
		constants.GRPCMetadataUserID, "88",
		constants.GRPCMetadataUsername, "bob",
		constants.GRPCMetadataSessionID, "sess-1",
		constants.GRPCMetadataAuthorization, "Bearer user-token-abc",
	))

	_, err = interceptor(ctx, nil, serverInfo("/test/m"), func(hctx context.Context, req any) (any, error) {
		assert.Equal(t, jwtToken, hctx.Value(keys.InternalTokenKey))
		assert.Equal(t, int64(88), hctx.Value(keys.UserIDKey))
		assert.Equal(t, "bob", hctx.Value(keys.UsernameKey))
		assert.Equal(t, "sess-1", hctx.Value(keys.SessionIDKey))
		assert.Equal(t, "user-token-abc", hctx.Value(keys.TokenKey))
		return "ok", nil
	})
	assert.NoError(t, err)

	// 兼容 x-internal-token 键
	ctx2 := metadata.NewIncomingContext(context.Background(), metadata.Pairs(constants.GRPCMetadataXInternalToken, jwtToken))
	_, err = interceptor(ctx2, nil, serverInfo("/test/m"), func(hctx context.Context, req any) (any, error) {
		_, ok := hctx.Value(keys.UserIDKey).(int64)
		assert.True(t, ok)
		return "ok", nil
	})
	assert.NoError(t, err)
}

func TestAuthServerInterceptorRejectsBadTokenAndLogsWithoutTokenValue(t *testing.T) {
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	assert.NoError(t, err)
	logger, logDir := testLoggerWithDir(t)
	interceptor := newAuthUnaryServerInterceptor(tokenUtil, logger)
	fullMethod := sqltoolspb.SqlToolsInternalService_ExecuteQuery_FullMethodName

	// 缺失令牌
	ctxMissing := metadata.NewIncomingContext(context.Background(), metadata.MD{})
	_, err = interceptor(ctxMissing, nil, serverInfo(fullMethod), func(context.Context, any) (any, error) {
		t.Fatal("不应调用 handler")
		return nil, nil
	})
	assert.Equal(t, codes.Unauthenticated, status.Code(err))
	assert.Equal(t, constants.GRPCUnauthenticatedDetail, status.Convert(err).Message())

	// 伪造令牌
	badToken := "bad-secret-token-value-12345"
	ctxBad := metadata.NewIncomingContext(context.Background(), metadata.Pairs(constants.GRPCMetadataInternalToken, "Bearer "+badToken))
	_, err = interceptor(ctxBad, nil, serverInfo(fullMethod), func(context.Context, any) (any, error) {
		return nil, nil
	})
	assert.Equal(t, codes.Unauthenticated, status.Code(err))

	logs := readLogFile(t, logDir)
	assert.Contains(t, logs, fullMethod)
	assert.Contains(t, logs, constants.GRPCAuthCategoryMissing)
	assert.Contains(t, logs, constants.GRPCAuthCategoryInvalid)
	assert.NotContains(t, logs, badToken)
}

func TestLoggingServerInterceptorAccessLogLevelsAndPanicRecovery(t *testing.T) {
	fullMethod := sqltoolspb.SqlToolsInternalService_GetTables_FullMethodName
	okHandler := func(ctx context.Context, req any) (any, error) {
		return &sqltoolspb.GetTablesResponse{Data: []*sqltoolspb.GetTablesDataItem{{Table: "a"}, {Table: "b"}}}, nil
	}

	// accessLog=true 打成功日志并含条数
	loggerOn, dirOn := testLoggerWithDir(t)
	interceptorOn := newLoggingUnaryServerInterceptor(loggerOn, true)
	_, err := interceptorOn(context.Background(), nil, serverInfo(fullMethod), okHandler)
	assert.NoError(t, err)
	logsOn := readLogFile(t, dirOn)
	assert.Contains(t, logsOn, "[gRPC] server path="+fullMethod)
	assert.Contains(t, logsOn, "code=OK items=2")

	// accessLog=false 不打成功日志
	loggerOff, dirOff := testLoggerWithDir(t)
	interceptorOff := newLoggingUnaryServerInterceptor(loggerOff, false)
	_, err = interceptorOff(context.Background(), nil, serverInfo(fullMethod), okHandler)
	assert.NoError(t, err)
	assert.Empty(t, readLogFile(t, dirOff))

	// 业务 4xx 错误打 WARN 且含 httpStatus、code、rpcPath
	_, err = interceptorOff(context.Background(), nil, serverInfo(fullMethod), func(context.Context, any) (any, error) {
		return nil, status.Error(codes.NotFound, "[404] table not found")
	})
	assert.Equal(t, codes.NotFound, status.Code(err))
	logsOff := readLogFile(t, dirOff)
	assert.Contains(t, logsOff, "WARN")
	assert.Contains(t, logsOff, "code=NotFound httpStatus=404")

	// 非业务 5xx 错误打 ERROR
	_, err = interceptorOff(context.Background(), nil, serverInfo(fullMethod), func(context.Context, any) (any, error) {
		return nil, errors.New("plain internal failure")
	})
	assert.Error(t, err)
	assert.Contains(t, readLogFile(t, dirOff), "ERROR")

	// handler panic 被捕获转为 INTERNAL 且进程不崩
	resp, err := interceptorOff(context.Background(), nil, serverInfo(fullMethod), func(context.Context, any) (any, error) {
		panic("unexpected boom")
	})
	assert.Nil(t, resp)
	assert.Equal(t, codes.Internal, status.Code(err))
	assert.NotContains(t, status.Convert(err).Message(), "unexpected boom")
}

func TestHTTPStatusFromDetailAndHelpers(t *testing.T) {
	assert.Equal(t, 409, httpStatusFromDetail("[409] conflict", codes.AlreadyExists))
	assert.Equal(t, 404, httpStatusFromDetail("no prefix", codes.NotFound))
	assert.Equal(t, 400, httpStatusFromDetail("", codes.InvalidArgument))
	assert.Equal(t, 500, httpStatusFromDetail("", codes.Internal))
	assert.Equal(t, 503, httpStatusFromDetail("", codes.Unavailable))
	assert.Equal(t, 401, httpStatusFromDetail("", codes.Unauthenticated))
	assert.Equal(t, 403, httpStatusFromDetail("", codes.PermissionDenied))
	assert.Equal(t, 422, httpStatusFromDetail("", codes.FailedPrecondition))
	assert.Equal(t, 429, httpStatusFromDetail("", codes.ResourceExhausted))

	assert.Equal(t, "tok", stripBearer("Bearer tok"))
	assert.Equal(t, "rawtok", stripBearer("rawtok"))
	assert.Equal(t, "", stripBearerStrict("rawtok"))
	assert.Equal(t, "tok", stripBearerStrict("Bearer tok"))
	assert.Equal(t, "unknown", peerAddress(context.Background()))
	svc, method := splitFullMethod("pkg.Svc/M")
	assert.Equal(t, "pkg.Svc", svc)
	assert.Equal(t, "M", method)
	svc2, method2 := splitFullMethod("weird")
	assert.Equal(t, "weird", svc2)
	assert.Empty(t, method2)
	h, p := splitPeerAddress("127.0.0.1:1234")
	assert.Equal(t, "127.0.0.1", h)
	assert.Equal(t, 1234, p)
	_, p2 := splitPeerAddress("no-port")
	assert.Equal(t, 0, p2)
}

func TestServerMetricsInterceptorRecordsCodesAndDurations(t *testing.T) {
	initOnceMetrics.Do(metrics.Init)

	okMethod := "/gozero.test.Metric/OkCase"
	errMethod := "/gozero.test.Metric/InvalidCase"
	_, err := metricsUnaryServerInterceptor(context.Background(), nil, serverInfo(okMethod), func(context.Context, any) (any, error) {
		return &sqltoolspb.GetTablesResponse{}, nil
	})
	assert.NoError(t, err)
	_, err = metricsUnaryServerInterceptor(context.Background(), nil, serverInfo(errMethod), func(context.Context, any) (any, error) {
		return nil, status.Error(codes.InvalidArgument, "bad request")
	})
	assert.Equal(t, codes.InvalidArgument, status.Code(err))

	okVal, okFound := findCounterSample(t, "mix_grpc_server_requests_total", map[string]string{
		"rpc_method": okMethod, "grpc_code": "ok",
	})
	assert.True(t, okFound)
	assert.GreaterOrEqual(t, okVal, float64(1))

	errVal, errFound := findCounterSample(t, "mix_grpc_server_requests_total", map[string]string{
		"rpc_method": errMethod, "grpc_code": "invalid_argument",
	})
	assert.True(t, errFound)
	assert.GreaterOrEqual(t, errVal, float64(1))

	durCount, durFound := findHistogramCount(t, "mix_grpc_server_request_duration_seconds", map[string]string{
		"rpc_method": okMethod,
	})
	assert.True(t, durFound)
	assert.GreaterOrEqual(t, durCount, float64(1))

	// 未预期普通错误 status.Code 为 Unknown
	unknownMethod := "/gozero.test.Metric/PlainErr"
	_, err = metricsUnaryServerInterceptor(context.Background(), nil, serverInfo(unknownMethod), func(context.Context, any) (any, error) {
		return nil, errors.New("plain")
	})
	assert.Error(t, err)
	uVal, uFound := findCounterSample(t, "mix_grpc_server_requests_total", map[string]string{
		"rpc_method": unknownMethod, "grpc_code": "unknown",
	})
	assert.True(t, uFound)
	assert.GreaterOrEqual(t, uVal, float64(1))
}

var initOnceMetrics sync.Once

func findCounterSample(t *testing.T, name string, labels map[string]string) (float64, bool) {
	t.Helper()
	fams, err := prometheus.DefaultGatherer.Gather()
	require.NoError(t, err)
	for _, fam := range fams {
		if fam.GetName() != name {
			continue
		}
		for _, m := range fam.GetMetric() {
			got := map[string]string{}
			for _, l := range m.GetLabel() {
				got[l.GetName()] = l.GetValue()
			}
			ok := true
			for k, v := range labels {
				if got[k] != v {
					ok = false
					break
				}
			}
			if ok && m.GetCounter() != nil {
				return m.GetCounter().GetValue(), true
			}
		}
	}
	return 0, false
}

func findHistogramCount(t *testing.T, name string, labels map[string]string) (float64, bool) {
	t.Helper()
	fams, err := prometheus.DefaultGatherer.Gather()
	require.NoError(t, err)
	for _, fam := range fams {
		if fam.GetName() != name {
			continue
		}
		for _, m := range fam.GetMetric() {
			got := map[string]string{}
			for _, l := range m.GetLabel() {
				got[l.GetName()] = l.GetValue()
			}
			ok := true
			for k, v := range labels {
				if got[k] != v {
					ok = false
					break
				}
			}
			if ok && m.GetHistogram() != nil {
				return float64(m.GetHistogram().GetSampleCount()), true
			}
		}
	}
	return 0, false
}
