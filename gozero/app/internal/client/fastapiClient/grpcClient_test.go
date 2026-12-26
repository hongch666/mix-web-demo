package fastapiClient

import (
	"context"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"app/common/cache"
	"app/common/client"
	"app/common/keys"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/rpc/fastapi/searchpb"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/status"
)

type fakeSearchNamingClient struct {
	naming_client.INamingClient
	instances []model.Instance
	err       error
}

func (f *fakeSearchNamingClient) SelectInstances(param vo.SelectInstancesParam) ([]model.Instance, error) {
	if f.err != nil {
		return nil, f.err
	}
	return f.instances, nil
}

type fakeSearchGRPServer struct {
	searchpb.UnimplementedSearchInternalServiceServer

	vectorCalls  atomic.Int32
	graphCalls   atomic.Int32
	weightCalls  atomic.Int32
	forceErr     atomic.Bool
	tokenSeen    atomic.Bool
	lastVector   atomic.Value
	notFoundCode atomic.Bool
}

func (s *fakeSearchGRPServer) recordMeta(ctx context.Context) {
	md, ok := metadata.FromIncomingContext(ctx)
	if !ok {
		return
	}
	vals := md.Get("internal-token")
	if len(vals) > 0 && strings.HasPrefix(vals[0], "Bearer ") {
		s.tokenSeen.Store(true)
	}
}

func (s *fakeSearchGRPServer) EnhanceVector(ctx context.Context, req *searchpb.EnhanceVectorRequest) (*searchpb.EnhanceVectorResponse, error) {
	s.vectorCalls.Add(1)
	s.recordMeta(ctx)
	s.lastVector.Store(req.GetBody().GetKeyword())
	if s.forceErr.Load() {
		return nil, status.Error(codes.Unavailable, "forced vector failure")
	}
	return &searchpb.EnhanceVectorResponse{
		Data: &searchpb.VectorSearchEnhanceResp{
			Items: []*searchpb.VectorSearchEnhanceItemDTO{
				{
					ArticleId:   101,
					VectorScore: 0.91,
					Reason:      optionalString("向量匹配"),
					MatchedChunks: []*searchpb.VectorMatchedChunkDTO{
						{ArticleId: 101, Title: optionalString("文章A"), ChunkIndex: optionalInt64(1), Score: 0.88, Content: optionalString("片段内容")},
					},
				},
			},
		},
	}, nil
}

func (s *fakeSearchGRPServer) EnhanceGraph(ctx context.Context, req *searchpb.EnhanceGraphRequest) (*searchpb.EnhanceGraphResponse, error) {
	s.graphCalls.Add(1)
	s.recordMeta(ctx)
	if s.forceErr.Load() {
		return nil, status.Error(codes.Unavailable, "forced graph failure")
	}
	return &searchpb.EnhanceGraphResponse{
		Data: &searchpb.GraphSearchEnhanceResp{
			Items: []*searchpb.GraphSearchEnhanceItemDTO{
				{
					ArticleId:    201,
					GraphScore:   0.77,
					Reason:       "图谱匹配",
					Relations:    []*searchpb.GraphRelationDTO{{Type: "TAG", Name: "Go", Score: 0.5, Reason: "同标签"}},
					MatchedTags:  []string{"Go", "云原生"},
					MatchedPaths: []string{"a-b"},
				},
			},
		},
	}, nil
}

func (s *fakeSearchGRPServer) GetSearchWeights(ctx context.Context, req *searchpb.GetSearchWeightsRequest) (*searchpb.GetSearchWeightsResponse, error) {
	s.weightCalls.Add(1)
	s.recordMeta(ctx)
	if s.forceErr.Load() {
		return nil, status.Error(codes.Unavailable, "forced search config failure")
	}
	return &searchpb.GetSearchWeightsResponse{
		Data: &searchpb.SearchWeightsResponse{
			Weights: []*searchpb.ScoreWeightItem{
				{Key: "es_score_weight", Value: 1.4, Description: optionalString("ES权重")},
				{Key: "vector_score_weight", Value: 0.35, Description: optionalString("向量权重")},
			},
		},
	}, nil
}

func (s *fakeSearchGRPServer) GetSearchScript(ctx context.Context, req *searchpb.GetSearchScriptRequest) (*searchpb.GetSearchScriptResponse, error) {
	if s.notFoundCode.Load() {
		return nil, status.Error(codes.NotFound, "script not found")
	}
	if s.forceErr.Load() {
		return nil, status.Error(codes.Unavailable, "forced search config failure")
	}
	return &searchpb.GetSearchScriptResponse{Data: &searchpb.SearchScriptResponse{EsScript: "return doc['score'].value"}}, nil
}

func (s *fakeSearchGRPServer) GetSearchScriptParams(ctx context.Context, req *searchpb.GetSearchScriptParamsRequest) (*searchpb.GetSearchScriptParamsResponse, error) {
	if s.forceErr.Load() {
		return nil, status.Error(codes.Unavailable, "forced search config failure")
	}
	return &searchpb.GetSearchScriptParamsResponse{
		Data: &searchpb.ScriptParamsResponse{
			ScriptParams: []*searchpb.ScriptParamItem{{WeightKey: "es_score_weight", ParamName: "esW", Description: optionalString("参数")}},
		},
	}, nil
}

// optionalString 把字符串装箱为 proto optional 字段指针，空串同样按已设置传递
func optionalString(v string) *string {
	return &v
}

func startFakeSearchGRPCServer(t *testing.T) (*fakeSearchGRPServer, int) {
	t.Helper()
	lis, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("监听本地回环端口失败: %v", err)
	}
	srv := &fakeSearchGRPServer{}
	grpcServer := grpc.NewServer()
	searchpb.RegisterSearchInternalServiceServer(grpcServer, srv)
	go func() {
		_ = grpcServer.Serve(lis)
	}()
	t.Cleanup(func() {
		grpcServer.Stop()
		_ = lis.Close()
	})
	return srv, lis.Addr().(*net.TCPAddr).Port
}

func newTestFastapiClient(t *testing.T, nc *fakeSearchNamingClient, cfg GRPCConfig) *FastapiClient {
	t.Helper()
	logger := commontestkit.NewTestLogger(t)
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	if err != nil {
		t.Fatalf("创建内部令牌工具失败: %v", err)
	}
	c := NewFastapiClient(
		nc,
		client.RemoteCallConfig{Timeout: 3 * time.Second, MaxRetries: 1},
		logger,
		tokenUtil,
		nil,
		cache.TTL{Local: time.Minute},
	)
	c.ConfigureGRPC(cfg)
	t.Cleanup(c.Close)
	return c
}

func instanceWithGRPC(ip string, httpPort int, grpcPortText string) model.Instance {
	md := map[string]string{}
	if grpcPortText != "" {
		md["grpc_port"] = grpcPortText
	}
	return model.Instance{Ip: ip, Port: uint64(httpPort), Healthy: true, Enable: true, Metadata: md}
}

// gRPC 开启时向量与图谱增强走真实回环 gRPC 调用且注入内部令牌，结果与原解析器完全兼容
func TestGRPCEnhanceHappyPathAndTokenMetadata(t *testing.T) {
	srv, grpcPort := startFakeSearchGRPCServer(t)
	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", 1, strconv.Itoa(grpcPort))}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: true, FallbackHTTP: false})

	ctx := context.Background()
	vres, err := c.EnhanceVector(ctx, &VectorEnhanceRequest{UserID: 9, Keyword: "向量词", ArticleIDs: []int64{101}, Limit: 10, TopK: 10, Mode: "hybrid"})
	if err != nil {
		t.Fatalf("gRPC 向量增强失败: %v", err)
	}
	vItems, err := ParseVectorEnhanceResult(vres.Data)
	if err != nil || len(vItems) != 1 {
		t.Fatalf("解析向量增强结果失败: %v, %+v", err, vItems)
	}
	if vItems[0].ArticleID != 101 || vItems[0].MatchedChunks[0].Content != "片段内容" || vItems[0].MatchedChunks[0].ChunkIndex != 1 {
		t.Fatalf("向量结果字段不符: %+v", vItems[0])
	}
	if !srv.tokenSeen.Load() || srv.lastVector.Load() != "向量词" {
		t.Fatalf("内部令牌或请求参数未正确透传: token=%v", srv.tokenSeen.Load())
	}

	gres, err := c.EnhanceGraph(ctx, &GraphEnhanceRequest{Keyword: "图", ArticleIDs: []int64{201}, Limit: 5, Mode: "hybrid"})
	if err != nil {
		t.Fatalf("gRPC 图谱增强失败: %v", err)
	}
	gItems, err := ParseGraphEnhanceResult(gres.Data)
	if err != nil || len(gItems) != 1 {
		t.Fatalf("解析图谱增强结果失败: %v", err)
	}
	if gItems[0].GraphScore != 0.77 || len(gItems[0].Relations) != 1 || len(gItems[0].MatchedTags) != 2 {
		t.Fatalf("图谱结果字段不符: %+v", gItems[0])
	}
}

// 三个算法配置接口走 gRPC 正常拉取，且命中本地缓存时不重复发起 RPC
func TestGRPCWeightsScriptAndParamsAndCache(t *testing.T) {
	srv, grpcPort := startFakeSearchGRPCServer(t)
	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", 1, strconv.Itoa(grpcPort))}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: true, FallbackHTTP: false})

	w, err := c.GetSearchWeights(context.Background())
	if err != nil || w.ESScoreWeight != 1.4 || w.VectorScoreWeight != 0.35 {
		t.Fatalf("gRPC 权重拉取结果不符: %+v, err=%v", w, err)
	}
	_, err = c.GetSearchWeights(context.Background())
	if err != nil {
		t.Fatalf("第二次拉取权重失败: %v", err)
	}
	if srv.weightCalls.Load() != 1 {
		t.Fatalf("权重缓存未生效，期望 1 次 RPC，实际 %d", srv.weightCalls.Load())
	}

	s, err := c.GetSearchScript(context.Background())
	if err != nil || s.EsScript != "return doc['score'].value" {
		t.Fatalf("gRPC 脚本拉取失败: %+v, err=%v", s, err)
	}
	p, err := c.GetSearchScriptParams(context.Background())
	if err != nil || p["es_score_weight"] != "esW" {
		t.Fatalf("gRPC 参数映射拉取失败: %+v, err=%v", p, err)
	}
}

// 关闭 gRPC 开关时直接走原 HTTP 接口且不访问 gRPC 服务
func TestGRPCDisabledUsesOriginalHTTP(t *testing.T) {
	srv, grpcPort := startFakeSearchGRPCServer(t)
	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"items":[{"article_id":303,"vector_score":0.6,"reason":"http","matched_chunks":[]}]}}`))
	}))
	defer httpSrv.Close()
	httpPort := mustServerPort(t, httpSrv.URL)

	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", httpPort, strconv.Itoa(grpcPort))}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: false, FallbackHTTP: false})

	res, err := c.EnhanceVector(context.Background(), &VectorEnhanceRequest{Keyword: "k", ArticleIDs: []int64{303}})
	if err != nil {
		t.Fatalf("HTTP 兜底调用失败: %v", err)
	}
	items, err := ParseVectorEnhanceResult(res.Data)
	if err != nil || items[0].ArticleID != 303 {
		t.Fatalf("HTTP 返回解析不符: %+v, err=%v", items, err)
	}
	if srv.vectorCalls.Load() != 0 || httpHits.Load() == 0 {
		t.Fatalf("开关关闭时不应走 gRPC：grpc=%d, http=%d", srv.vectorCalls.Load(), httpHits.Load())
	}
}

// Nacos 没有 grpc_port 元数据（老实例）时自动回退原 HTTP 接口
func TestGRPCMissingPortMetadataFallsBackToHTTP(t *testing.T) {
	srv, _ := startFakeSearchGRPCServer(t)
	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"weights":[{"key":"es_score_weight","value":2.2,"description":"http"}]}}`))
	}))
	defer httpSrv.Close()
	httpPort := mustServerPort(t, httpSrv.URL)

	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", httpPort, "")}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: true, FallbackHTTP: true})

	w, err := c.GetSearchWeights(context.Background())
	if err != nil || w.ESScoreWeight != 2.2 {
		t.Fatalf("缺 grpc_port 时未正确回退 HTTP: %+v, err=%v", w, err)
	}
	if srv.weightCalls.Load() != 0 || httpHits.Load() == 0 {
		t.Fatalf("期望只走 HTTP 回退：grpc=%d, http=%d", srv.weightCalls.Load(), httpHits.Load())
	}
}

// gRPC 调用执行失败且开启回退时自动切到 HTTP 完成请求
func TestGRPCExecutionErrorFallsBackToHTTP(t *testing.T) {
	srv, grpcPort := startFakeSearchGRPCServer(t)
	srv.forceErr.Store(true)
	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"es_script":"http script"}}`))
	}))
	defer httpSrv.Close()
	httpPort := mustServerPort(t, httpSrv.URL)

	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", httpPort, strconv.Itoa(grpcPort))}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: true, FallbackHTTP: true})

	script, err := c.GetSearchScript(context.Background())
	if err != nil || script.EsScript != "http script" {
		t.Fatalf("gRPC 报错后未正确回退 HTTP 脚本: %+v, err=%v", script, err)
	}
	if httpHits.Load() == 0 {
		t.Fatal("期望触发 HTTP 兜底")
	}
}

// 关闭回退时 gRPC 失败直接返回错误且不会打 HTTP 兜底
func TestGRPCFailureWithoutFallbackReturnsError(t *testing.T) {
	srv, grpcPort := startFakeSearchGRPCServer(t)
	srv.forceErr.Store(true)
	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		_, _ = w.Write([]byte(`{"code":200}`))
	}))
	defer httpSrv.Close()
	httpPort := mustServerPort(t, httpSrv.URL)

	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", httpPort, strconv.Itoa(grpcPort))}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: true, FallbackHTTP: false})

	_, err := c.EnhanceGraph(context.Background(), &GraphEnhanceRequest{Keyword: "k", ArticleIDs: []int64{1}})
	if err == nil {
		t.Fatal("关闭回退且 gRPC 失败时应返回错误")
	}
	if httpHits.Load() != 0 {
		t.Fatalf("关闭回退时不应调用 HTTP：http=%d", httpHits.Load())
	}
}

// 同一目标 gRPC 连接复用且 Close 释放全部连接
func TestGRPCConnectionReuseAndClose(t *testing.T) {
	_, grpcPort := startFakeSearchGRPCServer(t)
	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", 1, strconv.Itoa(grpcPort))}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: true, FallbackHTTP: false})

	for i := 0; i < 2; i++ {
		if _, err := c.EnhanceVector(context.Background(), &VectorEnhanceRequest{Keyword: "k", ArticleIDs: []int64{101}}); err != nil {
			t.Fatalf("第 %d 次调用失败: %v", i+1, err)
		}
	}
	connCount := c.rpcClient.ConnCount()
	if connCount != 1 {
		t.Fatalf("期望复用 1 条连接，实际 %d", connCount)
	}
	c.Close()
	afterClose := c.rpcClient.ConnCount()
	if afterClose != 0 {
		t.Fatalf("Close 后连接应清空，剩余 %d", afterClose)
	}
}

func mustServerPort(t *testing.T, rawURL string) int {
	t.Helper()
	u, err := url.Parse(rawURL)
	if err != nil {
		t.Fatalf("解析测试 HTTP 地址失败: %v", err)
	}
	port, err := strconv.Atoi(u.Port())
	if err != nil {
		t.Fatalf("解析测试 HTTP 端口失败: %v", err)
	}
	return port
}

// 业务 NOT_FOUND 状态码不触发 HTTP 回退，避免对确定性业务错误重复重发
func TestGRPCNotFoundDoesNotFallbackToHTTP(t *testing.T) {
	srv, grpcPort := startFakeSearchGRPCServer(t)
	srv.notFoundCode.Store(true)
	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"es_script":"http script"}}`))
	}))
	defer httpSrv.Close()
	httpPort := mustServerPort(t, httpSrv.URL)

	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", httpPort, strconv.Itoa(grpcPort))}}
	c := newTestFastapiClient(t, nc, GRPCConfig{Enabled: true, FallbackHTTP: true, AccessLog: true})

	_, err := c.GetSearchScript(context.Background())
	if status.Code(err) != codes.NotFound {
		t.Fatalf("期望返回 NOT_FOUND 原错误，实际 %v", err)
	}
	if httpHits.Load() != 0 {
		t.Fatalf("NOT_FOUND 不应触发 HTTP 回退，实际 HTTP 调用 %d 次", httpHits.Load())
	}
}

// accessLog 开关控制成功访问日志，失败 WARNING 日志不受开关影响且不含令牌原文
func TestGRPCAccessLogSwitchAndNoTokenLeak(t *testing.T) {
	srv, grpcPort := startFakeSearchGRPCServer(t)
	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", 1, strconv.Itoa(grpcPort))}}
	logDir := t.TempDir()
	logger, err := utils.NewZeroLogger(logDir, true)
	if err != nil {
		t.Fatalf("创建测试日志器失败: %v", err)
	}
	t.Cleanup(func() { _ = logger.Close() })
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	if err != nil {
		t.Fatalf("创建内部令牌工具失败: %v", err)
	}
	c := NewFastapiClient(nc, client.RemoteCallConfig{Timeout: 3 * time.Second, MaxRetries: 1}, logger, tokenUtil, nil, cache.TTL{Local: time.Minute})
	c.ConfigureGRPC(GRPCConfig{Enabled: true, FallbackHTTP: false, AccessLog: true})
	t.Cleanup(c.Close)

	ctx := context.WithValue(context.Background(), keys.UserIDKey, int64(42))
	if _, callErr := c.EnhanceVector(ctx, &VectorEnhanceRequest{Keyword: "k", ArticleIDs: []int64{101}}); callErr != nil {
		t.Fatalf("开启 accessLog 时 gRPC 调用失败: %v", callErr)
	}
	logFile := filepath.Join(logDir, fmt.Sprintf("app_%s.log", time.Now().Format("2006-01-02")))
	contentOn := readTestLog(t, logFile)
	rpcPath := searchpb.SearchInternalService_EnhanceVector_FullMethodName
	if !strings.Contains(contentOn, rpcPath) || !strings.Contains(contentOn, "status=OK") {
		t.Fatalf("accessLog=true 时日志应包含完整路径与成功标记，实际内容: %s", contentOn)
	}
	if strings.Contains(contentOn, "unit-test-secret") || strings.Contains(contentOn, "eyJ") {
		t.Fatal("日志中不得出现令牌原文或片段")
	}

	c.ConfigureGRPC(GRPCConfig{Enabled: true, FallbackHTTP: false, AccessLog: false})
	srv.forceErr.Store(true)
	_, err = c.EnhanceGraph(ctx, &GraphEnhanceRequest{Keyword: "g", ArticleIDs: []int64{201}})
	if err == nil {
		t.Fatal("强制失败场景应返回错误")
	}
	contentOff := readTestLog(t, logFile)
	if strings.Count(contentOff, "status=OK") != strings.Count(contentOn, "status=OK") {
		t.Fatal("accessLog=false 时不应再打印新的成功日志")
	}
	if !strings.Contains(contentOff, searchpb.SearchInternalService_EnhanceGraph_FullMethodName) {
		t.Fatalf("accessLog=false 时失败 WARNING 日志仍应输出完整路径，内容: %s", contentOff)
	}
}

func readTestLog(t *testing.T, path string) string {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("读取测试日志失败: %v", err)
	}
	return string(b)
}
