package client

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"app/common/constants"
	"app/common/keys"
	commontestkit "app/common/testkit"
	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
)

const testCallTokenSecret = "unit-test-secret-unit-test-secret"

// 验证该测试场景的预期行为

func TestCallWithRetryPropagatesContextHeadersAndInternalToken(t *testing.T) {
	var captured http.Header
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		captured = r.Header.Clone()
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(Result{Code: http.StatusOK, Msg: "ok", Data: map[string]any{"id": 1}})
	}))
	defer server.Close()
	sd := newTestServiceDiscovery(t, server, 1)
	ctx := context.WithValue(context.Background(), keys.UserIDKey, int64(7))
	ctx = context.WithValue(ctx, keys.UsernameKey, "alice")
	ctx = context.WithValue(ctx, keys.SessionIDKey, "session-1")
	ctx = context.WithValue(ctx, keys.TokenKey, "access-token")

	result, err := sd.callWithRetry(ctx, "spring", "/resource", RequestOptions{
		Method:  http.MethodGet,
		Headers: map[string]string{"X-Custom": "custom"},
	})
	if err != nil {
		t.Fatalf("远程调用失败: %v", err)
	}
	if result.Code != http.StatusOK {
		t.Fatalf("响应码 = %d, 期望 200", result.Code)
	}
	if captured.Get("X-User-Id") != "7" || captured.Get("X-Username") != "alice" || captured.Get("X-Session-Id") != "session-1" {
		t.Fatalf("用户上下文请求头错误: %+v", captured)
	}
	if captured.Get("Authorization") != "Bearer access-token" || captured.Get("X-Custom") != "custom" {
		t.Fatalf("认证或自定义请求头错误: %+v", captured)
	}
	claims := parseInternalTokenHeader(t, captured.Get("X-Internal-Token"))
	if claims.UserID != 7 || claims.ServiceName != "gozero" {
		t.Fatalf("内部令牌声明错误: %+v", claims)
	}
}

// 验证该测试场景的预期行为

func TestCallWithRetryUsesSystemIdentityWithoutUserContext(t *testing.T) {
	var internalToken string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		internalToken = r.Header.Get("X-Internal-Token")
		_ = json.NewEncoder(w).Encode(Result{Code: http.StatusOK, Msg: "ok"})
	}))
	defer server.Close()
	sd := newTestServiceDiscovery(t, server, 1)

	if _, err := sd.callWithRetry(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet}); err != nil {
		t.Fatalf("系统调用失败: %v", err)
	}
	claims := parseInternalTokenHeader(t, internalToken)
	if claims.UserID != -1 {
		t.Fatalf("未登录系统调用 userId = %d, 期望 -1", claims.UserID)
	}
}

// 验证该测试场景的预期行为

func TestCallWithRetryRetriesServerErrorThenSucceeds(t *testing.T) {
	var attempts atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if attempts.Add(1) < 3 {
			http.Error(w, "temporary", http.StatusServiceUnavailable)
			return
		}
		_ = json.NewEncoder(w).Encode(Result{Code: http.StatusOK, Msg: "ok"})
	}))
	defer server.Close()
	sd := newTestServiceDiscovery(t, server, 3)

	result, err := sd.callWithRetry(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet})
	if err != nil || result.Code != http.StatusOK {
		t.Fatalf("重试后调用失败: result=%+v err=%v", result, err)
	}
	if attempts.Load() != 3 {
		t.Fatalf("调用次数 = %d, 期望 3", attempts.Load())
	}
}

// 验证该测试场景的预期行为

func TestCallWithRetryDoesNotRetryClientError(t *testing.T) {
	var attempts atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		attempts.Add(1)
		http.Error(w, "invalid", http.StatusBadRequest)
	}))
	defer server.Close()
	sd := newTestServiceDiscovery(t, server, 3)

	_, err := sd.callWithRetry(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet})
	var statusErr *httpStatusError
	if !errors.As(err, &statusErr) || statusErr.StatusCode != http.StatusBadRequest {
		t.Fatalf("期望 400 类型化错误，实际为 %v", err)
	}
	if attempts.Load() != 1 {
		t.Fatalf("4xx 调用次数 = %d, 期望 1", attempts.Load())
	}
}

// 验证该测试场景的预期行为

func TestCallWithRetryStopsWhenContextIsCanceled(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		t.Fatal("上下文已取消时不应到达服务端")
	}))
	defer server.Close()
	sd := newTestServiceDiscovery(t, server, 3)

	_, err := sd.callWithRetry(ctx, "spring", "/resource", RequestOptions{Method: http.MethodGet})
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("错误 = %v, 期望 context.Canceled", err)
	}
}

func newTestServiceDiscovery(t *testing.T, server *httptest.Server, maxRetries int) *ServiceDiscovery {
	t.Helper()
	parsed, err := url.Parse(server.URL)
	if err != nil {
		t.Fatalf("解析测试服务地址失败: %v", err)
	}
	host, portText, err := net.SplitHostPort(parsed.Host)
	if err != nil {
		t.Fatalf("解析测试服务端口失败: %v", err)
	}
	port, err := strconv.ParseUint(portText, 10, 64)
	if err != nil {
		t.Fatalf("转换测试服务端口失败: %v", err)
	}
	tokenUtil, err := utils.NewInternalTokenUtil(testCallTokenSecret, 60000)
	if err != nil {
		t.Fatalf("创建内部令牌工具失败: %v", err)
	}
	sd := NewServiceDiscovery(nil, RemoteCallConfig{
		Timeout:    time.Second,
		MaxRetries: maxRetries,
	}, nil, tokenUtil)
	sd.httpClient = server.Client()
	sd.serviceMap.Store("spring", &serviceCache{
		instances: []model.Instance{{Ip: host, Port: port}},
		timestamp: time.Now(),
	})
	return sd
}

func parseInternalTokenHeader(t *testing.T, header string) *utils.InternalTokenClaims {
	t.Helper()
	const prefix = "Bearer "
	if len(header) <= len(prefix) || header[:len(prefix)] != prefix {
		t.Fatalf("内部令牌请求头格式错误: %q", header)
	}
	tokenUtil, err := utils.NewInternalTokenUtil(testCallTokenSecret, 60000)
	if err != nil {
		t.Fatalf("创建内部令牌工具失败: %v", err)
	}
	claims, err := tokenUtil.ValidateInternalToken(header[len(prefix):])
	if err != nil {
		t.Fatalf("验证内部令牌失败: %v", err)
	}
	return claims
}

// fakeNamingClient 返回预置实例列表或错误的 Nacos 客户端替身
type fakeNamingClient struct {
	naming_client.INamingClient
	instances []model.Instance
	err       error
	calls     int
}

// SelectInstances 记录查询次数并返回预置实例列表或错误
func (f *fakeNamingClient) SelectInstances(vo.SelectInstancesParam) ([]model.Instance, error) {
	f.calls++
	return f.instances, f.err
}

// TestCallServiceSuccessAndBusinessErrors 覆盖统一入口成功、业务错误与响应解析失败分支
func TestCallServiceSuccessAndBusinessErrors(t *testing.T) {
	t.Run("调用成功返回业务数据", func(t *testing.T) {
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if r.URL.Path != "/resource/7" || r.URL.Query().Get("page") != "2" {
				t.Errorf("请求路径或查询参数不正确: %s", r.URL.String())
			}
			if !strings.HasPrefix(r.Header.Get("Content-Type"), constants.ContentTypeJSON) {
				t.Errorf("请求 Content-Type 不正确: %s", r.Header.Get("Content-Type"))
			}
			if !strings.HasPrefix(r.Header.Get("Authorization"), "Bearer ") {
				t.Errorf("Authorization 头不正确: %s", r.Header.Get("Authorization"))
			}
			var body map[string]any
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body["id"] == nil {
				t.Errorf("请求体不正确: %v err=%v", body, err)
			}
			_ = json.NewEncoder(w).Encode(Result{Code: 200, Msg: "ok", Data: map[string]any{"id": 1}})
		}))
		defer server.Close()
		sd := newTestServiceDiscovery(t, server, 1)
		ctx := context.WithValue(context.Background(), keys.TokenKey, "token")
		result, err := sd.CallService(ctx, "spring", "/resource/:id", RequestOptions{
			Method: http.MethodPost, PathParams: map[string]string{"id": "7"},
			QueryParams: url.Values{"page": {"2"}}, BodyData: map[string]any{"id": 1},
		})
		if err != nil || result.Code != 200 {
			t.Fatalf("调用失败: result=%+v err=%v", result, err)
		}
	})

	t.Run("业务错误码返回错误并记录日志", func(t *testing.T) {
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			_ = json.NewEncoder(w).Encode(Result{Code: 500, Msg: "business failed"})
		}))
		defer server.Close()
		sd := newTestServiceDiscovery(t, server, 1)
		if _, err := sd.CallService(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet}); err == nil || !strings.Contains(err.Error(), "business failed") {
			t.Fatalf("业务错误应返回错误: %v", err)
		}
		sd.logger = commontestkit.NewTestLogger(t)
		if _, err := sd.CallService(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet}); err == nil {
			t.Fatal("带日志实例时业务错误也应返回错误")
		}
	})

	t.Run("非法响应体返回解析错误", func(t *testing.T) {
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			_, _ = w.Write([]byte("not-json"))
		}))
		defer server.Close()
		sd := newTestServiceDiscovery(t, server, 1)
		if _, err := sd.CallService(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet}); err == nil {
			t.Fatal("非法响应体应返回错误")
		}
	})

	t.Run("没有可用实例返回服务发现错误", func(t *testing.T) {
		sd := NewServiceDiscovery(&fakeNamingClient{err: errors.New("nacos failed")}, RemoteCallConfig{Timeout: time.Second, MaxRetries: 1}, nil, nil)
		if _, err := sd.CallService(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet}); err == nil {
			t.Fatal("服务发现失败应返回错误")
		}
		sd2 := NewServiceDiscovery(&fakeNamingClient{instances: []model.Instance{}}, RemoteCallConfig{Timeout: time.Second, MaxRetries: 1}, nil, nil)
		if _, err := sd2.CallService(context.Background(), "spring", "/resource", RequestOptions{Method: http.MethodGet}); err == nil {
			t.Fatal("无可用实例应返回错误")
		}
	})
}

// TestGetInstanceRoundRobinAndCacheBranches 覆盖实例缓存命中、过期刷新、非缓存类型与轮询负载均衡分支
func TestGetInstanceRoundRobinAndCacheBranches(t *testing.T) {
	first := model.Instance{Ip: "10.0.0.1", Port: 8081}
	second := model.Instance{Ip: "10.0.0.2", Port: 8082}
	naming := &fakeNamingClient{instances: []model.Instance{first, second}}
	sd := NewServiceDiscovery(naming, RemoteCallConfig{Timeout: time.Second}, nil, nil)

	instance, err := sd.GetInstance("spring")
	if err != nil || instance.Ip != first.Ip {
		t.Fatalf("首次应返回第一个实例: %+v err=%v", instance, err)
	}
	instance, err = sd.GetInstance("spring")
	if err != nil || instance.Ip != second.Ip {
		t.Fatalf("第二次应轮询到第二个实例: %+v err=%v", instance, err)
	}
	instance, err = sd.GetInstance("spring")
	if err != nil || instance.Ip != first.Ip {
		t.Fatalf("第三次应回到第一个实例: %+v err=%v", instance, err)
	}
	if naming.calls != 1 {
		t.Fatalf("缓存有效期内只应查询一次 Nacos，实际 %d", naming.calls)
	}

	sd.serviceMap.Store("stale", &serviceCache{instances: []model.Instance{first}, timestamp: time.Now().Add(-time.Minute)})
	if _, err := sd.GetInstance("stale"); err != nil || naming.calls != 2 {
		t.Fatalf("缓存过期应重新查询: calls=%d err=%v", naming.calls, err)
	}
	sd.serviceMap.Store("weird", "not-cache")
	if _, err := sd.GetInstance("weird"); err != nil || naming.calls != 3 {
		t.Fatalf("非缓存值应触发远程查询: calls=%d err=%v", naming.calls, err)
	}
}

// TestServiceCacheAndCloseBranches 覆盖 httpc 服务缓存复用与关闭空指针保护分支
func TestServiceCacheAndCloseBranches(t *testing.T) {
	sd := NewServiceDiscovery(nil, RemoteCallConfig{Timeout: time.Second}, nil, nil)
	first := sd.service("spring")
	second := sd.service("spring")
	if first == nil || second == nil {
		t.Fatal("应返回 httpc 服务实例")
	}
	sd.Close()
	var nilSD *ServiceDiscovery
	nilSD.Close()
	(&ServiceDiscovery{}).Close()
}

// TestInjectContextHeadersBranches 覆盖无令牌工具、无授权令牌与内部令牌生成分支
func TestInjectContextHeadersBranches(t *testing.T) {
	sd := NewServiceDiscovery(nil, RemoteCallConfig{}, nil, nil)
	ctx := context.WithValue(context.Background(), keys.UserIDKey, int64(7))
	ctx = context.WithValue(ctx, keys.UsernameKey, "alice")
	ctx = context.WithValue(ctx, keys.SessionIDKey, "session-1")
	request := httptest.NewRequest(http.MethodGet, "/", nil).WithContext(ctx)
	result := sd.injectContextHeaders(request)
	if result.Header.Get("X-User-Id") != "7" || result.Header.Get("Authorization") != "" || result.Header.Get("X-Internal-Token") != "" {
		t.Fatalf("无令牌工具时请求头不正确: %+v", result.Header)
	}

	tokenCtx := context.WithValue(ctx, keys.TokenKey, "token")
	request = httptest.NewRequest(http.MethodGet, "/", nil).WithContext(tokenCtx)
	sd.injectContextHeaders(request)
	if request.Header.Get("Authorization") != "Bearer token" {
		t.Fatalf("访问令牌未注入: %q", request.Header.Get("Authorization"))
	}
}

// TestBuildRequestBodyBranches 覆盖各类请求体序列化与序列化失败分支
func TestBuildRequestBodyBranches(t *testing.T) {
	if body, contentType, err := buildRequestBody(nil); body != nil || contentType != "" || err != nil {
		t.Fatalf("nil 请求体不应序列化: %v %q %v", body, contentType, err)
	}
	if body, contentType, err := buildRequestBody(map[string]any{"a": 1}); err != nil || string(body) != `{"a":1}` || contentType != constants.ContentTypeJSON {
		t.Fatalf("map 请求体不正确: %s %q %v", body, contentType, err)
	}
	if body, contentType, err := buildRequestBody("raw"); err != nil || string(body) != "raw" || contentType != constants.ContentTypeJSON {
		t.Fatalf("字符串请求体不正确: %s %q %v", body, contentType, err)
	}
	if body, contentType, err := buildRequestBody([]byte("bytes")); err != nil || string(body) != "bytes" || contentType != constants.ContentTypeJSON {
		t.Fatalf("字节请求体不正确: %s %q %v", body, contentType, err)
	}
	if body, contentType, err := buildRequestBody(url.Values{"a": {"b c"}}); err != nil || string(body) != "a=b+c" || contentType != constants.ContentTypeFormURLEncoded {
		t.Fatalf("表单请求体不正确: %s %q %v", body, contentType, err)
	}
	if body, contentType, err := buildRequestBody(struct {
		Name string `json:"name"`
	}{Name: "x"}); err != nil || string(body) != `{"name":"x"}` || contentType != constants.ContentTypeJSON {
		t.Fatalf("结构体请求体不正确: %s %q %v", body, contentType, err)
	}
	if _, _, err := buildRequestBody(map[string]any{"bad": make(chan int)}); err == nil {
		t.Fatal("不可序列化值应返回错误")
	}
	if _, _, err := buildRequestBody(make(chan int)); err == nil {
		t.Fatal("不可序列化类型应返回错误")
	}
}

// TestCalculateBackoffCapsAtMax 覆盖退避翻倍与超过上限封顶分支
func TestCalculateBackoffCapsAtMax(t *testing.T) {
	if got := calculateBackoff(1, 10*time.Millisecond, time.Second); got != 10*time.Millisecond {
		t.Fatalf("首次退避不正确: %v", got)
	}
	if got := calculateBackoff(2, 10*time.Millisecond, time.Second); got != 20*time.Millisecond {
		t.Fatalf("第二次退避不正确: %v", got)
	}
	if got := calculateBackoff(10, 10*time.Millisecond, time.Second); got != time.Second {
		t.Fatalf("超过上限应封顶: %v", got)
	}
}

// instanceFromServerURL 从 httptest 服务地址构造 Nacos 实例描述
func instanceFromServerURL(t *testing.T, rawURL string) model.Instance {
	t.Helper()
	parsed, err := url.Parse(rawURL)
	if err != nil {
		t.Fatalf("解析测试服务地址失败: %v", err)
	}
	host, portText, err := net.SplitHostPort(parsed.Host)
	if err != nil {
		t.Fatalf("解析测试服务端口失败: %v", err)
	}
	port, err := strconv.ParseUint(portText, 10, 64)
	if err != nil {
		t.Fatalf("转换测试服务端口失败: %v", err)
	}
	return model.Instance{Ip: host, Port: port}
}

func newFailoverServiceDiscovery(naming naming_client.INamingClient, maxRetries int, httpClient *http.Client, serviceName string, cached []model.Instance) *ServiceDiscovery {
	sd := NewServiceDiscovery(naming, RemoteCallConfig{Timeout: time.Second, MaxRetries: maxRetries}, nil, nil)
	sd.httpClient = httpClient
	if cached != nil {
		sd.serviceMap.Store(serviceName, &serviceCache{instances: cached, timestamp: time.Now()})
	}
	return sd
}

func TestCallWithRetryPrefersUntriedInstances(t *testing.T) {
	var hits1, hits2, hits3 atomic.Int32
	srv1 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits1.Add(1)
		http.Error(w, "down-1", http.StatusServiceUnavailable)
	}))
	defer srv1.Close()
	srv2 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits2.Add(1)
		http.Error(w, "down-2", http.StatusServiceUnavailable)
	}))
	defer srv2.Close()
	srv3 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits3.Add(1)
		http.Error(w, "down-3", http.StatusServiceUnavailable)
	}))
	defer srv3.Close()

	i1, i2, i3 := instanceFromServerURL(t, srv1.URL), instanceFromServerURL(t, srv2.URL), instanceFromServerURL(t, srv3.URL)
	naming := &fakeNamingClient{instances: []model.Instance{i1, i2, i3}}
	const svcName = "spring-retry-distinct"
	sd := newFailoverServiceDiscovery(naming, 3, srv1.Client(), svcName, nil)
	defer sd.Close()

	_, err := sd.callWithRetry(context.Background(), svcName, "/resource", RequestOptions{Method: http.MethodGet})
	var statusErr *httpStatusError
	if !errors.As(err, &statusErr) || statusErr.StatusCode != http.StatusServiceUnavailable {
		t.Fatalf("全部实例 503 时应返回最后的 HTTP 状态错误: %v", err)
	}
	if hits1.Load() != 1 || hits2.Load() != 1 || hits3.Load() != 1 {
		t.Fatalf("MaxRetries 内应优先覆盖 3 个不同实例而非重复命中同一实例: hits=%d,%d,%d", hits1.Load(), hits2.Load(), hits3.Load())
	}
	if naming.calls != 1 {
		t.Fatalf("30 秒缓存内不应重复查询 Nacos: calls=%d", naming.calls)
	}
}

func TestCallWithRetryRefreshesStaleCacheWhenAllCachedTried(t *testing.T) {
	var deadHits, liveHits atomic.Int32
	deadSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		deadHits.Add(1)
		http.Error(w, "stale instance down", http.StatusServiceUnavailable)
	}))
	defer deadSrv.Close()
	liveSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		liveHits.Add(1)
		_ = json.NewEncoder(w).Encode(Result{Code: http.StatusOK, Msg: "ok"})
	}))
	defer liveSrv.Close()

	deadInst := instanceFromServerURL(t, deadSrv.URL)
	liveInst := instanceFromServerURL(t, liveSrv.URL)
	// 30 秒缓存内只有已故障实例，但 Nacos 上已有新健康实例
	naming := &fakeNamingClient{instances: []model.Instance{deadInst, liveInst}}
	const svcName = "spring-stale-cache-refresh"
	sd := newFailoverServiceDiscovery(naming, 2, deadSrv.Client(), svcName, []model.Instance{deadInst})
	defer sd.Close()

	result, err := sd.callWithRetry(context.Background(), svcName, "/resource", RequestOptions{Method: http.MethodGet})
	if err != nil || result.Code != http.StatusOK {
		t.Fatalf("刷新缓存后应命中新健康实例: result=%+v err=%v", result, err)
	}
	if deadHits.Load() != 1 || liveHits.Load() != 1 {
		t.Fatalf("实例命中次数不符合预期: dead=%d live=%d", deadHits.Load(), liveHits.Load())
	}
	if naming.calls != 1 {
		t.Fatalf("单次逻辑调用最多强制刷新缓存一次: calls=%d", naming.calls)
	}
	if _, err := sd.GetInstance(svcName); err != nil || naming.calls != 1 {
		t.Fatalf("刷新后的缓存应可继续复用: err=%v calls=%d", err, naming.calls)
	}
}

func TestCallWithRetryReusesInstancesWhenCandidatesFewerThanRetries(t *testing.T) {
	var hits atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		if hits.Add(1) < 3 {
			http.Error(w, "temporary down", http.StatusServiceUnavailable)
			return
		}
		_ = json.NewEncoder(w).Encode(Result{Code: http.StatusOK, Msg: "ok"})
	}))
	defer srv.Close()

	onlyInst := instanceFromServerURL(t, srv.URL)
	naming := &fakeNamingClient{instances: []model.Instance{onlyInst}}
	const svcName = "spring-retry-reuse-single"
	sd := newFailoverServiceDiscovery(naming, 3, srv.Client(), svcName, nil)
	defer sd.Close()

	result, err := sd.callWithRetry(context.Background(), svcName, "/resource", RequestOptions{Method: http.MethodGet})
	if err != nil || result.Code != http.StatusOK {
		t.Fatalf("候选少于重试次数时应允许复用实例: result=%+v err=%v", result, err)
	}
	if hits.Load() != 3 {
		t.Fatalf("实例应被尝试 3 次: hits=%d", hits.Load())
	}
	// 首次缓存加载 1 次 + 首次耗尽候选强制刷新 1 次，后续复用不再重复刷新
	if naming.calls != 2 {
		t.Fatalf("Nacos 查询次数 = %d, 期望首次加载 1 次加单次刷新 1 次", naming.calls)
	}
}

func TestCallWithRetryFallsBackToCacheWhenRefreshFails(t *testing.T) {
	var hits atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		hits.Add(1)
		http.Error(w, "still down", http.StatusServiceUnavailable)
	}))
	defer srv.Close()

	onlyInst := instanceFromServerURL(t, srv.URL)
	naming := &fakeNamingClient{err: errors.New("nacos temporarily unavailable")}
	const svcName = "spring-retry-refresh-fail"
	sd := newFailoverServiceDiscovery(naming, 2, srv.Client(), svcName, []model.Instance{onlyInst})
	defer sd.Close()

	_, err := sd.callWithRetry(context.Background(), svcName, "/resource", RequestOptions{Method: http.MethodGet})
	var statusErr *httpStatusError
	if !errors.As(err, &statusErr) || statusErr.StatusCode != http.StatusServiceUnavailable {
		t.Fatalf("刷新失败时应沿用缓存实例重试并返回原 HTTP 错误: %v", err)
	}
	if hits.Load() != 2 || naming.calls != 1 {
		t.Fatalf("缓存实例复用或刷新次数异常: hits=%d calls=%d", hits.Load(), naming.calls)
	}
}
