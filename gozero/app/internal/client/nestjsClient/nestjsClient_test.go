package nestjsClient

import (
	"context"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strconv"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"app/common/client"
	"app/common/utils"
	"app/internal/rpc/nestjs/logpb"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"github.com/stretchr/testify/assert"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
	"google.golang.org/grpc/test/bufconn"
)

type nestFakeNaming struct {
	naming_client.INamingClient
	instances []model.Instance
}

func (f *nestFakeNaming) SelectInstances(vo.SelectInstancesParam) ([]model.Instance, error) {
	return f.instances, nil
}

type fakeNestLogServer struct {
	logpb.UnimplementedLogInternalServiceServer
	mu       sync.Mutex
	lastUser string
	errCode  codes.Code
}

func (s *fakeNestLogServer) GetSearchHistory(ctx context.Context, req *logpb.GetSearchHistoryRequest) (*logpb.GetSearchHistoryResponse, error) {
	s.mu.Lock()
	s.lastUser = req.GetUserId()
	code := s.errCode
	s.mu.Unlock()
	if code != codes.OK {
		return nil, status.Error(code, "forced nest error")
	}
	return &logpb.GetSearchHistoryResponse{Data: &logpb.GetSearchHistoryData{Keywords: []string{"go", "gRPC"}}}, nil
}

func TestNestjsGetSearchHistoryGRPCAndFallback(t *testing.T) {
	impl := &fakeNestLogServer{}
	lis := bufconn.Listen(1024 * 1024)
	srv := grpc.NewServer()
	logpb.RegisterLogInternalServiceServer(srv, impl)
	go func() { _ = srv.Serve(lis) }()
	defer func() { srv.Stop(); _ = lis.Close() }()

	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		assert.Equal(t, "/article-logs/internal/search-history/9", r.URL.Path)
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"keywords":["http词"]}}`))
	}))
	defer httpSrv.Close()
	u, _ := url.Parse(httpSrv.URL)
	httpPort, _ := strconv.Atoi(u.Port())

	logger, _ := utils.NewZeroLogger(t.TempDir(), true)
	defer logger.Close()
	tokenUtil, _ := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	nc := &nestFakeNaming{instances: []model.Instance{{
		Ip: "127.0.0.1", Port: uint64(httpPort), Enable: true, Healthy: true,
		Metadata: map[string]string{"grpc_port": "18083"},
	}}}
	c := NewNestjsClient(nc, client.RemoteCallConfig{Timeout: 2 * time.Second, MaxRetries: 1}, logger, tokenUtil)
	c.ConfigureGRPC(GRPCConfig{Enabled: true, FallbackHTTP: true, AccessLog: true})
	snap := c.rpcClient.Snapshot()
	snap.DialOptions = []grpc.DialOption{
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) { return lis.DialContext(ctx) }),
	}
	c.rpcClient.Configure(snap)
	defer c.Close()

	// gRPC 成功路径：强类型 data.keywords 经 ProtoToMap 转换后可被 ParseSearchHistoryResult 正常解析
	res, err := c.GetSearchHistory(context.Background(), 9)
	assert.NoError(t, err)
	keywords, err := ParseSearchHistoryResult(res.Data)
	assert.NoError(t, err)
	assert.Equal(t, []string{"go", "gRPC"}, keywords)
	assert.Equal(t, "9", impl.lastUser)
	assert.Equal(t, int32(0), httpHits.Load())

	// UNAVAILABLE 瞬时失败回退 HTTP
	impl.errCode = codes.Unavailable
	res, err = c.GetSearchHistory(context.Background(), 9)
	assert.NoError(t, err)
	keywords, err = ParseSearchHistoryResult(res.Data)
	assert.NoError(t, err)
	assert.Equal(t, []string{"http词"}, keywords)
	assert.Equal(t, int32(1), httpHits.Load())

	// 业务 INVALID_ARGUMENT 错误不回退 HTTP
	impl.errCode = codes.InvalidArgument
	_, err = c.GetSearchHistory(context.Background(), 9)
	assert.Equal(t, codes.InvalidArgument, status.Code(err))
	assert.Equal(t, int32(1), httpHits.Load())
}
