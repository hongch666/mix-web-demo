package rpcclient

import (
	"context"
	"errors"
	"net"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"app/common/constants"
	"app/common/keys"
	"app/common/metrics"
	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"github.com/prometheus/client_golang/prometheus"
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

func TestResolveTimeoutUsesHTTPRemoteCallFallback(t *testing.T) {
	assert.Equal(t, 2*time.Second, resolveTimeout(Config{Timeout: 2 * time.Second, HTTPTimeout: 45 * time.Second}))
	assert.Equal(t, 45*time.Second, resolveTimeout(Config{Timeout: 0, HTTPTimeout: 45 * time.Second}))
	assert.Equal(t, 45*time.Second, resolveTimeout(Config{Timeout: -time.Second, HTTPTimeout: 45 * time.Second}))
	assert.Equal(t, 30*time.Second, resolveTimeout(Config{}))
	assert.Equal(t, int64(30000), NewClient(Config{}).timeoutMs(Config{}))

	// Timeout 为 0 时实际 RPC deadline 沿用 HTTPTimeout，而非固定 3 秒
	state := &bufServerState{mode: "block"}
	c, _ := setupBufConnClient(t, Config{
		Enabled: true, Timeout: 0, HTTPTimeout: 80 * time.Millisecond, ServiceName: "gozero",
		TokenGenerator: func(int64, string) (string, error) { return "tok", nil },
	}, state)
	var out wrapperspb.StringValue
	start := time.Now()
	err := c.CallUnary(context.Background(), "spring", "/test.Echo/Ping", wrapperspb.String("x"), &out, CallOptions{})
	assert.Equal(t, codes.DeadlineExceeded, status.Code(err))
	assert.Less(t, time.Since(start), 2*time.Second)
}

func TestIsFallbackableErrorResourceExhaustedAndNonIdempotent(t *testing.T) {
	assert.True(t, IsFallbackableError(status.Error(codes.ResourceExhausted, "msg size")))
	assert.True(t, IsFallbackableError(&CallError{Target: "t", Err: status.Error(codes.ResourceExhausted, "msg size")}))
	assert.False(t, IsFallbackableError(nil))
	assert.False(t, IsFallbackableError(status.Error(codes.Internal, "err")))

	c := NewClient(Config{Enabled: true, FallbackHTTP: true, TargetServiceName: "spring"})
	// 只读遇到 ResourceExhausted 回退 HTTP
	httpCalled := 0
	res, err := CallWithFallback(context.Background(), c, "/test.Service/Big", CallOptions{Idempotent: true},
		func(context.Context) (string, error) { return "", status.Error(codes.ResourceExhausted, "big") },
		func(context.Context) (string, error) { httpCalled++; return "http-ok", nil })
	assert.NoError(t, err)
	assert.Equal(t, "http-ok", res)
	assert.Equal(t, 1, httpCalled)

	// 非幂等即使 ResourceExhausted 也不回退
	_, err = CallWithFallback(context.Background(), c, "/test.Service/Write", CallOptions{Idempotent: false},
		func(context.Context) (string, error) { return "", status.Error(codes.ResourceExhausted, "big") },
		func(context.Context) (string, error) { httpCalled++; return "http-ok", nil })
	assert.Equal(t, codes.ResourceExhausted, status.Code(err))
	assert.Equal(t, 1, httpCalled)

	// ErrGRPCDisabled 分支回退 HTTP，client 为 nil 与开关关闭直接走 HTTP
	res, err = CallWithFallback(context.Background(), c, "/test.Service/Disabled", CallOptions{Idempotent: true},
		func(context.Context) (string, error) { return "", ErrGRPCDisabled },
		func(context.Context) (string, error) { return "http-disabled", nil })
	assert.NoError(t, err)
	assert.Equal(t, "http-disabled", res)
	res, err = CallWithFallback(context.Background(), nil, "/test.Service/Nil", CallOptions{}, nil, func(context.Context) (string, error) { return "nil-client", nil })
	assert.NoError(t, err)
	assert.Equal(t, "nil-client", res)

	// 普通非 status 错误摘要与寻址错误码文本可读
	assert.Equal(t, "target_not_found", grpcCodeForLog(&TargetNotFoundError{ServiceName: "spring", Reason: "no instance"}))
	assert.Equal(t, "no instance", grpcFailureSummary(&TargetNotFoundError{Reason: "no instance"}))
	plainErr := errors.New("plain failure")
	assert.Equal(t, "plain failure", grpcFailureSummary(plainErr))
	assert.Equal(t, "plain failure", (&CallError{Target: "target", Err: plainErr}).Error())
	assert.Equal(t, "target", TargetFromError(&CallError{Target: "target"}))
}

func TestTargetCacheTTLRoundRobinAndLazyEviction(t *testing.T) {
	instA1 := grpcInst("10.0.0.1", "18081", true, true)
	instA2 := grpcInst("10.0.0.2", "18082", true, true)
	disc := &fakeDiscovery{instances: []model.Instance{instA1, instA2}}
	c := NewClient(Config{Discovery: disc})
	currentTime := time.Now()
	c.now = func() time.Time { return currentTime }

	got1, err1 := c.pickGRPCTarget("spring")
	got2, err2 := c.pickGRPCTarget("spring")
	assert.NoError(t, err1)
	assert.NoError(t, err2)
	assert.NotEqual(t, got1, got2)
	disc.mu.Lock()
	assert.Len(t, disc.params, 1, "5 秒 TTL 内只查询一次 Nacos")
	disc.mu.Unlock()

	// TTL 内即使实例变更也不查询 Nacos
	_, err := c.getConn("10.0.0.1:18081")
	assert.NoError(t, err)
	_, err = c.getConn("10.0.0.2:18082")
	assert.NoError(t, err)
	assert.Equal(t, 2, c.ConnCount())
	currentTime = currentTime.Add(4 * time.Second)
	_, err = c.pickGRPCTarget("spring")
	assert.NoError(t, err)
	disc.mu.Lock()
	assert.Len(t, disc.params, 1)
	disc.instances = []model.Instance{grpcInst("10.0.0.3", "18083", true, true)}
	disc.mu.Unlock()

	// 过期刷新后不再出现在新目标集合中的 t1/t2 惰性关闭淘汰
	currentTime = currentTime.Add(2 * time.Second)
	newTarget, err := c.pickGRPCTarget("spring")
	assert.NoError(t, err)
	assert.Equal(t, "10.0.0.3:18083", newTarget)
	assert.Equal(t, 0, c.ConnCount(), "旧 target 连接应在刷新后全部淘汰")

	// 空目标刷新会淘汰全部本服务连接并返回 TargetNotFoundError，TTL 内缓存命中同样报错不重复查 Nacos
	c2 := NewClient(Config{Discovery: &fakeDiscovery{instances: []model.Instance{instA1}}})
	tNow := time.Now()
	c2.now = func() time.Time { return tNow }
	_, err = c2.pickGRPCTarget("spring")
	assert.NoError(t, err)
	_, err = c2.getConn("10.0.0.1:18081")
	assert.NoError(t, err)
	c2.mu.Lock()
	c2.cfg.Discovery = &fakeDiscovery{instances: nil}
	c2.mu.Unlock()
	tNow = tNow.Add(6 * time.Second)
	_, err = c2.pickGRPCTarget("spring")
	assert.Error(t, err)
	assert.Equal(t, 0, c2.ConnCount())
	_, err = c2.pickGRPCTarget("spring")
	var targetErr *TargetNotFoundError
	assert.True(t, errors.As(err, &targetErr))

	// nil 连接占位在 Close 时清理，now 为 nil 时回退 time.Now 正常寻址
	c2.mu.Lock()
	c2.conns["nil-conn"] = nil
	c2.now = nil
	c2.mu.Unlock()
	c2.Close()
	assert.Equal(t, 0, c2.ConnCount())
}

func TestTargetEvictionSkipsTargetsSharedWithOtherService(t *testing.T) {
	shared := grpcInst("10.0.0.9", "18099", true, true)
	discA := &fakeDiscovery{instances: []model.Instance{grpcInst("10.0.0.1", "18081", true, true), shared}}
	discB := &fakeDiscovery{instances: []model.Instance{shared}}
	c := NewClient(Config{Discovery: discA})
	nowTime := time.Now()
	c.now = func() time.Time { return nowTime }
	_, err := c.pickGRPCTarget("spring")
	assert.NoError(t, err)
	c.Configure(Config{Discovery: discB})
	_, err = c.pickGRPCTarget("nestjs")
	assert.NoError(t, err)

	_, err = c.getConn("10.0.0.1:18081")
	assert.NoError(t, err)
	_, err = c.getConn("10.0.0.9:18099")
	assert.NoError(t, err)
	assert.Equal(t, 2, c.ConnCount())

	// A 刷新去掉 10.0.0.1，但保留共享的 10.0.0.9 因 B 仍引用而被保留
	c.mu.Lock()
	c.cfg.Discovery = discA
	c.mu.Unlock()
	discA.mu.Lock()
	discA.instances = []model.Instance{shared}
	discA.mu.Unlock()
	nowTime = nowTime.Add(6 * time.Second)
	_, err = c.pickGRPCTarget("spring")
	assert.NoError(t, err)
	assert.Equal(t, 1, c.ConnCount(), "仍被其它服务缓存引用的共享 target 不应被淘汰")

	// 过期缓存目标同样由 TTL 控制，nil 接收方 Snapshot/ConnCount 安全
	var nilClient *Client
	assert.Equal(t, Config{}, nilClient.Snapshot())
	assert.Equal(t, 0, nilClient.ConnCount())
	assert.Equal(t, "spring", c.logTargetService(Config{TargetServiceName: "spring"}))
}

func TestClientConcurrentCacheRefreshAndClose(t *testing.T) {
	disc := &fakeDiscovery{instances: []model.Instance{grpcInst("127.0.0.1", "18081", true, true), grpcInst("127.0.0.2", "18082", true, true)}}
	c := NewClient(Config{Enabled: true, FallbackHTTP: true, Discovery: disc, TargetServiceName: "spring"})
	var clock atomic.Int64
	clock.Store(time.Now().UnixNano())
	c.now = func() time.Time { return time.Unix(0, clock.Load()) }

	var wg sync.WaitGroup
	for g := 0; g < 12; g++ {
		wg.Add(1)
		go func(id int) {
			defer wg.Done()
			for i := 0; i < 80; i++ {
				if id%3 == 0 {
					clock.Add(int64(2 * time.Second))
					disc.mu.Lock()
					if (i+id)%2 == 0 {
						disc.instances = []model.Instance{grpcInst("127.0.0.1", "18081", true, true)}
					} else {
						disc.instances = []model.Instance{grpcInst("127.0.0.1", "18081", true, true), grpcInst("127.0.0.2", "18082", true, true)}
					}
					disc.mu.Unlock()
				}
				target, _ := c.pickGRPCTarget("spring")
				if target != "" {
					_, _ = c.getConn(target)
				}
				_ = c.Snapshot()
				if i%17 == 0 {
					c.Close()
				}
			}
		}(g)
	}
	wg.Wait()
	c.Close()
	c.Close()
	assert.Equal(t, 0, c.ConnCount())
}

func gatherFamilyValue(t *testing.T, familyName string, labels map[string]string) (float64, bool) {
	t.Helper()
	families, err := prometheus.DefaultGatherer.Gather()
	if err != nil {
		t.Fatalf("采集指标失败: %v", err)
	}
	for _, fam := range families {
		if fam.GetName() != familyName {
			continue
		}
		for _, m := range fam.GetMetric() {
			got := map[string]string{}
			for _, lp := range m.GetLabel() {
				got[lp.GetName()] = lp.GetValue()
			}
			match := true
			for k, v := range labels {
				if got[k] != v {
					match = false
					break
				}
			}
			if !match {
				continue
			}
			if m.GetCounter() != nil {
				return m.GetCounter().GetValue(), true
			}
			if m.GetHistogram() != nil {
				return float64(m.GetHistogram().GetSampleCount()), true
			}
			return 0, false
		}
	}
	return 0, false
}

func TestGRPCPrometheusMetricsExportNamesLabelsAndValues(t *testing.T) {
	rpcMetricsInitOnce.Do(metrics.Init)

	// 确认默认注册表导出的 5 个精确指标名且无 _total_total
	metrics.GRPCServerRequests.WithLabelValues("/test.Init/Warmup", "ok").Inc()
	metrics.GRPCServerDuration.WithLabelValues("/test.Init/Warmup").Observe(0.01)
	families, err := prometheus.DefaultGatherer.Gather()
	assert.NoError(t, err)
	seenNames := map[string]bool{}
	for _, fam := range families {
		seenNames[fam.GetName()] = true
		assert.False(t, strings.HasSuffix(fam.GetName(), "_total_total"), "指标名不应叠加 _total_total")
	}
	for _, want := range []string{
		"mix_grpc_client_requests_total",
		"mix_grpc_client_request_duration_seconds",
		"mix_grpc_fallback_total",
		"mix_grpc_server_requests_total",
		"mix_grpc_server_request_duration_seconds",
	} {
		assert.True(t, seenNames[want], "指标 %s 应被正确导出", want)
	}

	state := &bufServerState{}
	c, _ := setupBufConnClient(t, Config{Enabled: true, FallbackHTTP: true, ServiceName: "gozero", TargetServiceName: "spring"}, state)
	var out wrapperspb.StringValue
	err = c.CallUnary(context.Background(), "spring", "/test.Echo/Ping", wrapperspb.String("ok"), &out, CallOptions{Idempotent: true})
	assert.NoError(t, err)

	// 失败尝试（NotFound）记 failure 与对应 grpc_code，即使不触发回退
	state.mu.Lock()
	state.mode = "fail"
	state.mu.Unlock()
	err = c.CallUnary(context.Background(), "spring", "/test.Echo/Ping", wrapperspb.String("x"), &out, CallOptions{Idempotent: true})
	assert.Error(t, err)
	state.mu.Lock()
	state.mode = ""
	state.mu.Unlock()

	// 寻址失败记 unavailable 并触发回退计数
	cNoTarget := NewClient(Config{Enabled: true, FallbackHTTP: true, TargetServiceName: "spring", Discovery: &fakeDiscovery{}})
	err = cNoTarget.CallUnary(context.Background(), "spring", "/test.Metric/NoTarget", wrapperspb.String("x"), &out, CallOptions{Idempotent: true})
	assert.Error(t, err)
	_, err = CallWithFallback(context.Background(), cNoTarget, "/test.Metric/NoTarget", CallOptions{Idempotent: true},
		func(context.Context) (string, error) {
			return "", &TargetNotFoundError{ServiceName: "spring", Reason: "no healthy instance"}
		},
		func(context.Context) (string, error) { return "http-fallback-ok", nil })
	assert.NoError(t, err)

	succCount, ok := gatherFamilyValue(t, "mix_grpc_client_requests_total", map[string]string{
		"target_service": "spring", "rpc_method": "/test.Echo/Ping", "grpc_code": "ok",
	})
	assert.True(t, ok)
	assert.GreaterOrEqual(t, succCount, float64(1))

	notFoundCount, ok := gatherFamilyValue(t, "mix_grpc_client_requests_total", map[string]string{
		"target_service": "spring", "rpc_method": "/test.Echo/Ping", "grpc_code": "not_found",
	})
	assert.True(t, ok)
	assert.GreaterOrEqual(t, notFoundCount, float64(1))

	discoveryCount, ok := gatherFamilyValue(t, "mix_grpc_client_requests_total", map[string]string{
		"target_service": "spring", "rpc_method": "/test.Metric/NoTarget", "grpc_code": "unavailable",
	})
	assert.True(t, ok)
	assert.GreaterOrEqual(t, discoveryCount, float64(1))

	clientReqGRPC, ok := gatherFamilyValue(t, "mix_client_requests_total", map[string]string{
		"target_service": "spring", "method": "gRPC", "outcome": "success",
	})
	assert.True(t, ok)
	assert.GreaterOrEqual(t, clientReqGRPC, float64(1))
	clientFailGRPC, ok := gatherFamilyValue(t, "mix_client_requests_total", map[string]string{
		"target_service": "spring", "method": "gRPC", "outcome": "failure",
	})
	assert.True(t, ok)
	assert.GreaterOrEqual(t, clientFailGRPC, float64(2), "NotFound 与寻址失败都应记为 gRPC failure")

	durCount, ok := gatherFamilyValue(t, "mix_grpc_client_request_duration_seconds", map[string]string{
		"target_service": "spring", "rpc_method": "/test.Echo/Ping",
	})
	assert.True(t, ok)
	assert.GreaterOrEqual(t, durCount, float64(1))

	fbCount, ok := gatherFamilyValue(t, "mix_grpc_fallback_total", map[string]string{
		"target_service": "spring", "rpc_method": "/test.Metric/NoTarget",
	})
	assert.True(t, ok)
	assert.GreaterOrEqual(t, fbCount, float64(1))
}

var rpcMetricsInitOnce sync.Once

func TestGRPCClientMaxMessageSizeResolutionAndPreserve(t *testing.T) {
	assert.Equal(t, 32<<20, resolveMaxMessageSize(0))
	assert.Equal(t, 32<<20, resolveMaxMessageSize(-1))
	assert.Equal(t, 1024, resolveMaxMessageSize(1024))

	pool := NewClient(Config{MaxMessageSize: 4096})
	t.Cleanup(pool.Close)
	pool.Configure(Config{Enabled: true})
	assert.Equal(t, 4096, pool.Snapshot().MaxMessageSize)
	assert.Equal(t, 4096, resolveMaxMessageSize(pool.Snapshot().MaxMessageSize))
}

type multiTargetServer struct {
	lis   *bufconn.Listener
	calls atomic.Int32
	code  codes.Code
	srv   *grpc.Server
}

func setupMultiTargetClient(t *testing.T, cfg Config, orderedTargets []string, codesByTarget map[string]codes.Code) (*Client, map[string]*multiTargetServer) {
	t.Helper()
	servers := make(map[string]*multiTargetServer, len(orderedTargets))
	instances := make([]model.Instance, 0, len(orderedTargets))
	dialers := make(map[string]*bufconn.Listener, len(orderedTargets))

	for _, target := range orderedTargets {
		host, portText, err := net.SplitHostPort(target)
		assert.NoError(t, err)
		port, err := strconv.Atoi(portText)
		assert.NoError(t, err)
		inst := grpcInst(host, strconv.Itoa(port), true, true)
		instances = append(instances, inst)

		lis := bufconn.Listen(1024 * 1024)
		code := codesByTarget[target]
		mts := &multiTargetServer{lis: lis, code: code}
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
					mts.calls.Add(1)
					if mts.code != codes.OK {
						return nil, status.Error(mts.code, "injected failure")
					}
					return wrapperspb.String("ok"), nil
				},
			}},
			Streams: []grpc.StreamDesc{},
		}
		srv := grpc.NewServer()
		srv.RegisterService(desc, struct{}{})
		mts.srv = srv
		go func() { _ = srv.Serve(lis) }()
		servers[target] = mts
		dialers[target] = lis
	}

	cfg.Discovery = &fakeDiscovery{instances: instances}
	cfg.DialOptions = []grpc.DialOption{grpc.WithContextDialer(func(ctx context.Context, addr string) (net.Conn, error) {
		key := strings.TrimPrefix(addr, "dns:///")
		if lis, ok := dialers[key]; ok {
			return lis.DialContext(ctx)
		}
		return nil, errors.New("no test server for target")
	})}
	c := NewClient(cfg)
	t.Cleanup(func() {
		c.Close()
		for _, mts := range servers {
			mts.srv.Stop()
			_ = mts.lis.Close()
		}
	})
	return c, servers
}

func TestCallUnaryIdempotentSwitchesTargetWithoutHTTPFallbackSwitch(t *testing.T) {
	for _, firstCode := range []codes.Code{codes.Unavailable, codes.DeadlineExceeded, codes.ResourceExhausted} {
		t.Run(firstCode.String(), func(t *testing.T) {
			t1, t2 := "127.0.0.1:18081", "127.0.0.1:18082"
			c, servers := setupMultiTargetClient(t, Config{
				Enabled: true, FallbackHTTP: false, Timeout: 2 * time.Second,
				ServiceName: "gozero", TargetServiceName: "spring", Logger: testLogger(t),
			}, []string{t1, t2}, map[string]codes.Code{t1: firstCode, t2: codes.OK})

			var out wrapperspb.StringValue
			err := c.CallUnary(context.Background(), "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true})
			assert.NoError(t, err)
			assert.Equal(t, "ok", out.GetValue())
			assert.Equal(t, int32(1), servers[t1].calls.Load())
			assert.Equal(t, int32(1), servers[t2].calls.Load())
		})
	}
}

func TestCallUnaryNonIdempotentDoesNotSwitchTarget(t *testing.T) {
	t1, t2 := "127.0.0.1:18081", "127.0.0.1:18082"
	c, servers := setupMultiTargetClient(t, Config{
		Enabled: true, FallbackHTTP: true, Timeout: 2 * time.Second,
		ServiceName: "gozero", TargetServiceName: "spring", Logger: testLogger(t),
	}, []string{t1, t2}, map[string]codes.Code{t1: codes.Unavailable, t2: codes.OK})

	httpCalls := 0
	res, err := CallWithFallback(context.Background(), c, "/test.Echo/Ping", CallOptions{Idempotent: false, HTTPMethod: "POST", HTTPPath: "/write"},
		func(callCtx context.Context) (string, error) {
			var out wrapperspb.StringValue
			if err := c.CallUnary(callCtx, "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: false}); err != nil {
				return "", err
			}
			return "grpc", nil
		},
		func(context.Context) (string, error) { httpCalls++; return "http", nil })
	assert.Error(t, err)
	assert.Equal(t, codes.Unavailable, status.Code(err))
	assert.Empty(t, res)
	assert.Equal(t, int32(1), servers[t1].calls.Load())
	assert.Equal(t, int32(0), servers[t2].calls.Load())
	assert.Equal(t, 0, httpCalls)
}

func TestCallUnaryAllTargetsFailFallsBackHTTPOnce(t *testing.T) {
	rpcMetricsInitOnce.Do(metrics.Init)
	targets := []string{"127.0.0.1:18081", "127.0.0.1:18082", "127.0.0.1:18083"}
	codesMap := map[string]codes.Code{targets[0]: codes.Unavailable, targets[1]: codes.DeadlineExceeded, targets[2]: codes.ResourceExhausted}
	rpcPath := "/test.Multi/FallbackOnce"

	t.Run("回退开关开启时全目标失败后只回退一次HTTP", func(t *testing.T) {
		c, servers := setupMultiTargetClient(t, Config{
			Enabled: true, FallbackHTTP: true, Timeout: 2 * time.Second,
			ServiceName: "gozero", TargetServiceName: "spring", Logger: testLogger(t),
		}, targets, codesMap)
		before, _ := gatherFamilyValue(t, "mix_grpc_fallback_total", map[string]string{"target_service": "spring", "rpc_method": rpcPath})

		httpCalls := 0
		res, err := CallWithFallback(context.Background(), c, rpcPath, CallOptions{Idempotent: true, HTTPMethod: "GET", HTTPPath: "/fallback"},
			func(callCtx context.Context) (string, error) {
				var out wrapperspb.StringValue
				if err := c.CallUnary(callCtx, "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true}); err != nil {
					return "", err
				}
				return "grpc", nil
			},
			func(context.Context) (string, error) { httpCalls++; return "http-ok", nil })

		assert.NoError(t, err)
		assert.Equal(t, "http-ok", res)
		assert.Equal(t, 1, httpCalls)
		for _, target := range targets {
			assert.Equal(t, int32(1), servers[target].calls.Load(), "每个候选目标在单次逻辑调用内最多尝试一次")
		}
		after, _ := gatherFamilyValue(t, "mix_grpc_fallback_total", map[string]string{"target_service": "spring", "rpc_method": rpcPath})
		assert.Equal(t, float64(1), after-before, "grpc_fallback 计数只在真正回退 HTTP 时增加一次")
	})

	t.Run("回退开关关闭时不回退HTTP并返回最后gRPC错误", func(t *testing.T) {
		c, servers := setupMultiTargetClient(t, Config{
			Enabled: true, FallbackHTTP: false, Timeout: 2 * time.Second,
			ServiceName: "gozero", TargetServiceName: "spring", Logger: testLogger(t),
		}, targets, codesMap)
		before, _ := gatherFamilyValue(t, "mix_grpc_fallback_total", map[string]string{"target_service": "spring", "rpc_method": rpcPath})

		httpCalls := 0
		res, err := CallWithFallback(context.Background(), c, rpcPath, CallOptions{Idempotent: true, HTTPMethod: "GET", HTTPPath: "/fallback"},
			func(callCtx context.Context) (string, error) {
				var out wrapperspb.StringValue
				if err := c.CallUnary(callCtx, "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true}); err != nil {
					return "", err
				}
				return "grpc", nil
			},
			func(context.Context) (string, error) { httpCalls++; return "http-ok", nil })

		assert.Error(t, err)
		assert.Empty(t, res)
		assert.Equal(t, codes.ResourceExhausted, status.Code(err), "全部目标失败后返回最后一次 gRPC 错误")
		assert.Equal(t, 0, httpCalls)
		for _, target := range targets {
			assert.Equal(t, int32(1), servers[target].calls.Load())
		}
		after, _ := gatherFamilyValue(t, "mix_grpc_fallback_total", map[string]string{"target_service": "spring", "rpc_method": rpcPath})
		assert.Equal(t, before, after)
	})
}

func TestCallUnaryBusinessCodesDoNotSwitchTargetOrFallback(t *testing.T) {
	for _, businessCode := range []codes.Code{codes.InvalidArgument, codes.Unauthenticated, codes.PermissionDenied, codes.NotFound} {
		t.Run(businessCode.String(), func(t *testing.T) {
			t1, t2 := "127.0.0.1:18081", "127.0.0.1:18082"
			c, servers := setupMultiTargetClient(t, Config{
				Enabled: true, FallbackHTTP: true, Timeout: 2 * time.Second,
				ServiceName: "gozero", TargetServiceName: "spring", Logger: testLogger(t),
			}, []string{t1, t2}, map[string]codes.Code{t1: businessCode, t2: codes.OK})

			httpCalls := 0
			_, err := CallWithFallback(context.Background(), c, "/test.Echo/Ping", CallOptions{Idempotent: true, HTTPMethod: "GET", HTTPPath: "/biz"},
				func(callCtx context.Context) (string, error) {
					var out wrapperspb.StringValue
					if err := c.CallUnary(callCtx, "spring", "/test.Echo/Ping", wrapperspb.String("hi"), &out, CallOptions{Idempotent: true}); err != nil {
						return "", err
					}
					return "grpc", nil
				},
				func(context.Context) (string, error) { httpCalls++; return "http", nil })

			assert.Error(t, err)
			assert.Equal(t, businessCode, status.Code(err))
			assert.Equal(t, int32(1), servers[t1].calls.Load())
			assert.Equal(t, int32(0), servers[t2].calls.Load())
			assert.Equal(t, 0, httpCalls)
		})
	}
}
