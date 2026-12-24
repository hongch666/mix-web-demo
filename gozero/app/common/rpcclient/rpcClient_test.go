package rpcclient

import (
	"context"
	"errors"
	"net"
	"sync"
	"testing"
	"time"

	"app/common/constants"
	"app/common/keys"
	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"github.com/stretchr/testify/assert"
	"go.opentelemetry.io/otel"
	otelcodes "go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/propagation"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
	oteltrace "go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
	"google.golang.org/grpc/test/bufconn"
	"google.golang.org/protobuf/types/known/wrapperspb"
)

type fakeDiscovery struct {
	mu        sync.Mutex
	instances []model.Instance
	err       error
	params    []vo.SelectInstancesParam
}

func (f *fakeDiscovery) SelectInstances(param vo.SelectInstancesParam) ([]model.Instance, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.params = append(f.params, param)
	if f.err != nil {
		return nil, f.err
	}
	return f.instances, nil
}

func grpcInst(ip string, grpcPort string, healthy, enable bool) model.Instance {
	md := map[string]string{}
	if grpcPort != "" {
		md[constants.GRPCInstanceMetadataPortKey] = grpcPort
	}
	return model.Instance{Ip: ip, Port: 8081, Healthy: healthy, Enable: enable, Metadata: md}
}

func testLogger(t *testing.T) *utils.ZeroLogger {
	t.Helper()
	logger, err := utils.NewZeroLogger(t.TempDir(), true)
	if err != nil {
		t.Fatalf("创建测试日志器失败: %v", err)
	}
	t.Cleanup(func() { _ = logger.Close() })
	return logger
}

func TestPickGRPCTargetFiltersAndRoundRobins(t *testing.T) {
	disc := &fakeDiscovery{instances: []model.Instance{
		grpcInst("10.0.0.1", "18081", true, true),
		grpcInst("10.0.0.1", "18081", true, true),
		grpcInst("10.0.0.2", "18082", true, true),
		grpcInst("10.0.0.3", "", true, true),
		grpcInst("10.0.0.4", "0", true, true),
		grpcInst("10.0.0.5", "70000", true, true),
		grpcInst("10.0.0.6", "abc", true, true),
		grpcInst("10.0.0.7", "18087", false, true),
		grpcInst("10.0.0.8", "18088", true, false),
	}}
	c := NewClient(Config{Discovery: disc})

	got1, err1 := c.pickGRPCTarget("spring")
	got2, err2 := c.pickGRPCTarget("spring")
	got3, err3 := c.pickGRPCTarget("spring")
	assert.NoError(t, err1)
	assert.NoError(t, err2)
	assert.NoError(t, err3)
	assert.ElementsMatch(t, []string{"10.0.0.1:18081", "10.0.0.2:18082"}, []string{got1, got2})
	assert.Equal(t, got1, got3)
	assert.Equal(t, constants.NacosDefaultGroupName, disc.params[0].GroupName)
	assert.True(t, disc.params[0].HealthyOnly)
}

func TestPickGRPCTargetNoInstanceAndDiscoveryError(t *testing.T) {
	c := NewClient(Config{Discovery: &fakeDiscovery{instances: []model.Instance{grpcInst("10.0.0.1", "", true, true)}}})
	_, err := c.pickGRPCTarget("spring")
	var targetErr *TargetNotFoundError
	assert.True(t, errors.As(err, &targetErr))

	c2 := NewClient(Config{Discovery: &fakeDiscovery{err: errors.New("nacos down")}})
	_, err2 := c2.pickGRPCTarget("spring")
	assert.True(t, errors.As(err2, &targetErr))
}

func TestCallWithFallbackPolicy(t *testing.T) {
	logger := testLogger(t)

	cases := []struct {
		name     string
		cfg      Config
		opts     CallOptions
		grpcErr  error
		wantRes  string
		wantErr  bool
		wantGRPC bool
		wantHTTP bool
	}{
		{"开关关闭直接走HTTP", Config{Enabled: false, FallbackHTTP: true}, CallOptions{Idempotent: true}, nil, "http", false, false, true},
		{"gRPC成功直接返回", Config{Enabled: true, FallbackHTTP: true}, CallOptions{Idempotent: true}, nil, "grpc", false, true, false},
		{"只读不可用回退HTTP", Config{Enabled: true, FallbackHTTP: true}, CallOptions{Idempotent: true}, status.Error(codes.Unavailable, "down"), "http", false, true, true},
		{"只读超时回退HTTP", Config{Enabled: true, FallbackHTTP: true}, CallOptions{Idempotent: true}, status.Error(codes.DeadlineExceeded, "timeout"), "http", false, true, true},
		{"寻址失败回退HTTP", Config{Enabled: true, FallbackHTTP: true}, CallOptions{Idempotent: true}, &TargetNotFoundError{Reason: "none"}, "http", false, true, true},
		{"寻址失败但关闭回退", Config{Enabled: true, FallbackHTTP: false}, CallOptions{Idempotent: true}, &TargetNotFoundError{Reason: "none"}, "", true, true, false},
		{"NOT_FOUND业务错误不回退", Config{Enabled: true, FallbackHTTP: true}, CallOptions{Idempotent: true}, status.Error(codes.NotFound, "missing"), "", true, true, false},
		{"INVALID_ARGUMENT业务错误不回退", Config{Enabled: true, FallbackHTTP: true}, CallOptions{Idempotent: true}, status.Error(codes.InvalidArgument, "bad"), "", true, true, false},
		{"非幂等写接口瞬时失败也不回退", Config{Enabled: true, FallbackHTTP: true}, CallOptions{Idempotent: false}, status.Error(codes.Unavailable, "down"), "", true, true, false},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			cfg := tc.cfg
			cfg.Logger = logger
			c := NewClient(cfg)
			grpcCalls, httpCalls := 0, 0
			res, err := CallWithFallback(context.Background(), c, "/test.Service/Method", tc.opts,
				func(context.Context) (string, error) {
					grpcCalls++
					if tc.grpcErr == nil {
						return "grpc", nil
					}
					return "", &CallError{Target: "127.0.0.1:18081", Err: tc.grpcErr}
				},
				func(context.Context) (string, error) {
					httpCalls++
					return "http", nil
				})
			assert.Equal(t, tc.wantRes, res)
			assert.Equal(t, tc.wantErr, err != nil, "err=%v", err)
			assert.Equal(t, tc.wantGRPC, grpcCalls > 0)
			assert.Equal(t, tc.wantHTTP, httpCalls > 0)
		})
	}
}

func TestCallWithFallbackHTTPFailureAndParentCancel(t *testing.T) {
	c := NewClient(Config{Enabled: true, FallbackHTTP: true})
	_, err := CallWithFallback(context.Background(), c, "/test.Service/Method", CallOptions{Idempotent: true},
		func(context.Context) (string, error) { return "", status.Error(codes.Unavailable, "down") },
		func(context.Context) (string, error) { return "", errors.New("http also failed") })
	assert.EqualError(t, err, "http also failed")

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	httpCalled := false
	_, err = CallWithFallback(ctx, c, "/test.Service/Method", CallOptions{Idempotent: true},
		func(context.Context) (string, error) { return "", status.Error(codes.Unavailable, "down") },
		func(context.Context) (string, error) { httpCalled = true; return "http", nil })
	assert.Error(t, err)
	assert.False(t, httpCalled)
}

type bufServerState struct {
	mu          sync.Mutex
	gotMetadata metadata.MD
	mode        string
}

func setupBufConnClient(t *testing.T, cfg Config, state *bufServerState) (*Client, *tracetest.InMemoryExporter) {
	t.Helper()
	lis := bufconn.Listen(1024 * 1024)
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

	desc := &grpc.ServiceDesc{
		ServiceName: "test.Echo",
		HandlerType: (*any)(nil),
		Methods: []grpc.MethodDesc{{
			MethodName: "Ping",
			Handler: func(_ any, ctx context.Context, dec func(any) error, interceptor grpc.UnaryServerInterceptor) (any, error) {
				in := new(wrapperspb.StringValue)
				if err := dec(in); err != nil {
					return nil, err
				}
				h := func(hctx context.Context, _ any) (any, error) {
					state.mu.Lock()
					md, _ := metadata.FromIncomingContext(hctx)
					state.gotMetadata = md.Copy()
					mode := state.mode
					state.mu.Unlock()
					if mode == "block" {
						<-hctx.Done()
						return nil, hctx.Err()
					}
					if mode == "fail" {
						return nil, status.Error(codes.NotFound, "missing item")
					}
					return wrapperspb.String("ok"), nil
				}
				if interceptor == nil {
					return h(ctx, in)
				}
				return interceptor(ctx, in, &grpc.UnaryServerInfo{FullMethod: "/test.Echo/Ping"}, h)
			},
		}},
		Streams: []grpc.StreamDesc{},
	}
	srv := grpc.NewServer()
	srv.RegisterService(desc, struct{}{})
	go func() { _ = srv.Serve(lis) }()

	cfg.Discovery = &fakeDiscovery{instances: []model.Instance{grpcInst("127.0.0.1", "18081", true, true)}}
	cfg.DialOptions = []grpc.DialOption{grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) {
		return lis.DialContext(ctx)
	})}
	c := NewClient(cfg)
	t.Cleanup(func() {
		c.Close()
		srv.Stop()
		_ = lis.Close()
	})
	return c, exporter
}

func TestCallUnaryEndToEndOverBufconnWithOTelAndAuth(t *testing.T) {
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	assert.NoError(t, err)

	state := &bufServerState{}
	c, exporter := setupBufConnClient(t, Config{
		Enabled:           true,
		AccessLog:         true,
		Timeout:           2 * time.Second,
		ServiceName:       "gozero",
		TargetServiceName: "spring",
		TokenGenerator:    tokenUtil.GenerateInternalToken,
		Logger:            testLogger(t),
	}, state)

	ctx := context.WithValue(context.Background(), keys.UserIDKey, int64(77))
	ctx = context.WithValue(ctx, keys.UsernameKey, "alice")
	ctx = context.WithValue(ctx, keys.TokenKey, "user-access-token")

	var out wrapperspb.StringValue
	err = c.CallUnary(ctx, "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true})
	assert.NoError(t, err)
	assert.Equal(t, "ok", out.GetValue())
	assert.Equal(t, 1, c.ConnCount())

	err = c.CallUnary(ctx, "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true})
	assert.NoError(t, err)
	assert.Equal(t, 1, c.ConnCount())

	internalTok := state.gotMetadata.Get("internal-token")
	assert.Len(t, internalTok, 1)
	rawJWT := stripBearerPrefixForTest(internalTok[0])
	claims, vErr := tokenUtil.ValidateInternalToken(rawJWT)
	assert.NoError(t, vErr)
	assert.Equal(t, int64(77), claims.UserID)
	assert.Equal(t, "gozero", claims.ServiceName)
	assert.Equal(t, []string{"77"}, state.gotMetadata.Get("x-user-id"))
	assert.Equal(t, []string{"alice"}, state.gotMetadata.Get("x-username"))
	assert.Equal(t, []string{"Bearer user-access-token"}, state.gotMetadata.Get("authorization"))
	tpVals := state.gotMetadata.Get("traceparent")
	assert.Len(t, tpVals, 1)

	spans := exporter.GetSpans()
	assert.NotEmpty(t, spans)
	lastSpan := spans[len(spans)-1]
	assert.Equal(t, oteltrace.SpanKindClient, lastSpan.SpanKind)
	assert.Equal(t, otelcodes.Ok, lastSpan.Status.Code)

	state.mode = "fail"
	err = c.CallUnary(ctx, "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true})
	assert.Equal(t, codes.NotFound, status.Code(err))
}

func stripBearerPrefixForTest(raw string) string {
	if len(raw) >= 7 && raw[:7] == "Bearer " {
		return raw[7:]
	}
	return raw
}

func TestCallUnaryDisabledAndTimeout(t *testing.T) {
	state := &bufServerState{mode: "block"}
	c, _ := setupBufConnClient(t, Config{Enabled: true, Timeout: 50 * time.Millisecond, ServiceName: "gozero", TokenGenerator: func(int64, string) (string, error) { return "tok", nil }}, state)

	var out wrapperspb.StringValue
	err := c.CallUnary(context.Background(), "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true})
	assert.Equal(t, codes.DeadlineExceeded, status.Code(err))

	c.Configure(Config{Enabled: false})
	err = c.CallUnary(context.Background(), "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true})
	assert.True(t, errors.Is(err, ErrGRPCDisabled))
}

func TestCallUnaryDiscoveryFailureReturnsTargetNotFound(t *testing.T) {
	c := NewClient(Config{Enabled: true, TargetServiceName: "spring", Discovery: &fakeDiscovery{}})
	var out wrapperspb.StringValue
	err := c.CallUnary(context.Background(), "", "/test.Echo/Ping", wrapperspb.String("x"), &out, CallOptions{Idempotent: true})
	var targetErr *TargetNotFoundError
	assert.True(t, errors.As(err, &targetErr))
	assert.Equal(t, "none", TargetFromError(err))
}

func TestResponseItemCountAndConnCloseIdempotent(t *testing.T) {
	assert.Equal(t, 0, ResponseItemCount(nil))
	assert.Equal(t, 0, ResponseItemCount(wrapperspb.String("ok")))

	c := NewClient(Config{})
	c.Close()
	c.Close()
	assert.Equal(t, 0, c.ConnCount())
}
