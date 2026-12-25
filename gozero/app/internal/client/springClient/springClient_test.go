package springClient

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
	springarticlepb "app/internal/rpc/spring/articlepb"
	springcategorypb "app/internal/rpc/spring/categorypb"
	springfocuspb "app/internal/rpc/spring/focuspb"
	springuserpb "app/internal/rpc/spring/userpb"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
	"google.golang.org/grpc/test/bufconn"
	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/types/known/structpb"
)

type springFakeNaming struct {
	naming_client.INamingClient
	instances []model.Instance
}

func (f *springFakeNaming) SelectInstances(vo.SelectInstancesParam) ([]model.Instance, error) {
	return f.instances, nil
}

type fakeSpringServer struct {
	springfocuspb.UnimplementedFocusInternalServiceServer
	springarticlepb.UnimplementedArticleInternalServiceServer
	springuserpb.UnimplementedUserInternalServiceServer
	springcategorypb.UnimplementedCategoryInternalServiceServer

	mu       sync.Mutex
	reqs     map[string]any
	failMode map[string]codes.Code
}

func (s *fakeSpringServer) record(rpc string, req any) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.reqs == nil {
		s.reqs = map[string]any{}
	}
	s.reqs[rpc] = req
	if code, ok := s.failMode[rpc]; ok {
		return status.Error(code, "forced rpc error")
	}
	return nil
}

func (s *fakeSpringServer) GetFollowerIds(ctx context.Context, req *springfocuspb.GetFollowerIdsRequest) (*springfocuspb.GetFollowerIdsResponse, error) {
	if err := s.record("GetFollowerIds", req); err != nil {
		return nil, err
	}
	return &springfocuspb.GetFollowerIdsResponse{Data: &springfocuspb.FocusFollowerIdsVO{
		Ids: []int64{11, 12}, NextCursor: proto.Int64(12), HasMore: proto.Bool(true),
	}}, nil
}

func (s *fakeSpringServer) GetPublishedArticles(ctx context.Context, req *springarticlepb.GetPublishedArticlesRequest) (*springarticlepb.GetPublishedArticlesResponse, error) {
	if err := s.record("GetPublishedArticles", req); err != nil {
		return nil, err
	}
	return &springarticlepb.GetPublishedArticlesResponse{Data: &springarticlepb.PageVOArticle{
		Total: proto.Int64(1),
		List:  []*springarticlepb.Article{{Id: proto.Int64(101), Title: proto.String("文章一")}},
	}}, nil
}

func (s *fakeSpringServer) GetArticleStatsBatch(ctx context.Context, req *springarticlepb.GetArticleStatsBatchRequest) (*springarticlepb.GetArticleStatsBatchResponse, error) {
	if err := s.record("GetArticleStatsBatch", req); err != nil {
		return nil, err
	}
	roleScore, _ := structpb.NewValue(map[string]any{"average_score": 4.5, "count": 2})
	return &springarticlepb.GetArticleStatsBatchResponse{Data: &springarticlepb.ArticleStatsBatchVO{
		Views:         []*springarticlepb.IdCountVO{{Id: proto.Int64(101), Count: proto.Int64(9)}},
		Likes:         []*springarticlepb.IdCountVO{},
		Collects:      []*springarticlepb.IdCountVO{},
		Follows:       []*springarticlepb.IdCountVO{},
		CommentScores: []*springarticlepb.ArticleCommentScoresVO{{ArticleId: proto.Int64(101), RoleScores: map[string]*structpb.Value{"admin": roleScore}}},
	}}, nil
}

func (s *fakeSpringServer) GetArticlesByIds(ctx context.Context, req *springarticlepb.GetArticlesByIdsRequest) (*springarticlepb.GetArticlesByIdsResponse, error) {
	if err := s.record("GetArticlesByIds", req); err != nil {
		return nil, err
	}
	return &springarticlepb.GetArticlesByIdsResponse{Data: []*springarticlepb.ArticleWithCategoryVO{
		{Id: proto.Int64(101), Title: proto.String("批量文章")},
	}}, nil
}

func (s *fakeSpringServer) IsAdminUser(ctx context.Context, req *springuserpb.IsAdminUserRequest) (*springuserpb.IsAdminUserResponse, error) {
	if err := s.record("IsAdminUser", req); err != nil {
		return nil, err
	}
	return &springuserpb.IsAdminUserResponse{Data: proto.Bool(true)}, nil
}

func (s *fakeSpringServer) GetUsersByIds(ctx context.Context, req *springuserpb.GetUsersByIdsRequest) (*springuserpb.GetUsersByIdsResponse, error) {
	if err := s.record("GetUsersByIds", req); err != nil {
		return nil, err
	}
	return &springuserpb.GetUsersByIdsResponse{Data: []*springuserpb.UserVO{
		{Id: proto.Int64(7), Name: proto.String("小明"), Role: proto.String("admin")},
	}}, nil
}

func (s *fakeSpringServer) GetCategoriesByIds(ctx context.Context, req *springcategorypb.GetCategoriesByIdsRequest) (*springcategorypb.GetCategoriesByIdsResponse, error) {
	if err := s.record("GetCategoriesByIds", req); err != nil {
		return nil, err
	}
	return &springcategorypb.GetCategoriesByIdsResponse{Data: []*springcategorypb.CategoryVO{
		{Id: proto.Int64(3), Name: proto.String("后端")},
	}}, nil
}

func (s *fakeSpringServer) GetSubCategoriesByIds(ctx context.Context, req *springcategorypb.GetSubCategoriesByIdsRequest) (*springcategorypb.GetSubCategoriesByIdsResponse, error) {
	if err := s.record("GetSubCategoriesByIds", req); err != nil {
		return nil, err
	}
	return &springcategorypb.GetSubCategoriesByIdsResponse{Data: []*springcategorypb.SubCategoryVO{
		{Id: proto.Int64(4), Name: proto.String("Go"), CategoryId: proto.Int64(3)},
	}}, nil
}

func startSpringBufServer(t *testing.T, impl *fakeSpringServer) (*bufconn.Listener, *grpc.Server) {
	t.Helper()
	lis := bufconn.Listen(1024 * 1024)
	srv := grpc.NewServer()
	springfocuspb.RegisterFocusInternalServiceServer(srv, impl)
	springarticlepb.RegisterArticleInternalServiceServer(srv, impl)
	springuserpb.RegisterUserInternalServiceServer(srv, impl)
	springcategorypb.RegisterCategoryInternalServiceServer(srv, impl)
	go func() { _ = srv.Serve(lis) }()
	t.Cleanup(func() {
		srv.Stop()
		_ = lis.Close()
	})
	return lis, srv
}

func newSpringTestClient(t *testing.T, lis *bufconn.Listener, httpPort int, cfg GRPCConfig) (*SpringClient, *utils.ZeroLogger) {
	t.Helper()
	logger, err := utils.NewZeroLogger(t.TempDir(), true)
	assert.NoError(t, err)
	t.Cleanup(func() { _ = logger.Close() })
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	assert.NoError(t, err)

	nc := &springFakeNaming{instances: []model.Instance{{
		Ip: "127.0.0.1", Port: uint64(httpPort), Enable: true, Healthy: true,
		Metadata: map[string]string{"grpc_port": "18081"},
	}}}
	c := NewSpringClient(nc, client.RemoteCallConfig{Timeout: 2 * time.Second, MaxRetries: 1}, logger, tokenUtil)
	c.ConfigureGRPC(cfg)
	snap := c.rpcClient.Snapshot()
	snap.DialOptions = []grpc.DialOption{
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) { return lis.DialContext(ctx) }),
	}
	c.rpcClient.Configure(snap)
	t.Cleanup(c.Close)
	return c, logger
}

func TestSpringAllEightMethodsOverGRPC(t *testing.T) {
	impl := &fakeSpringServer{}
	lis, _ := startSpringBufServer(t, impl)
	c, _ := newSpringTestClient(t, lis, 1, GRPCConfig{Enabled: true, FallbackHTTP: true, AccessLog: true})
	ctx := context.Background()

	fids, err := c.GetFollowerIDs(ctx, 42, 10, 5)
	assert.NoError(t, err)
	assert.Equal(t, []int64{11, 12}, fids.IDs)
	assert.True(t, fids.HasMore)

	pageRes, err := c.GetPublishedArticles(ctx, 2, 10)
	assert.NoError(t, err)
	items, total, err := ParseArticlePage(pageRes)
	assert.NoError(t, err)
	assert.Equal(t, int64(1), total)
	assert.Equal(t, "文章一", items[0].Title)

	stats, err := c.FetchArticleStats(ctx, []int64{101}, []int64{42})
	assert.NoError(t, err)
	assert.Equal(t, map[int64]int{101: 9}, stats.Views)
	assert.Equal(t, int64(2), stats.CommentScores[101]["admin"].Count)
	assert.Equal(t, 4.5, stats.CommentScores[101]["admin"].AverageScore)

	articlesRes, err := c.GetArticlesByIDs(ctx, []int64{101})
	assert.NoError(t, err)
	vos, err := ParseArticleVOs(articlesRes)
	assert.NoError(t, err)
	assert.Equal(t, int64(101), vos[0].ID)

	isAdmin, err := c.IsAdminUser(ctx, 7)
	assert.NoError(t, err)
	assert.True(t, isAdmin)

	usersRes, err := c.GetUsersByIDs(ctx, []int64{7})
	assert.NoError(t, err)
	users, err := ParseUserVOs(usersRes)
	assert.NoError(t, err)
	assert.Equal(t, "小明", users[0].Name)

	catsRes, err := c.GetCategoriesByIDs(ctx, []int64{3})
	assert.NoError(t, err)
	cats, err := ParseCategoryVOs(catsRes)
	assert.NoError(t, err)
	assert.Equal(t, "后端", cats[0].Name)

	subsRes, err := c.GetSubCategoriesByIDs(ctx, []int64{4})
	assert.NoError(t, err)
	subs, err := ParseSubCategoryVOs(subsRes)
	assert.NoError(t, err)
	assert.Equal(t, int64(3), subs[0].CategoryID)

	// 校验服务端收到的是强类型字段（路径、查询 optional 指针与 body DTO）
	fReq := impl.reqs["GetFollowerIds"].(*springfocuspb.GetFollowerIdsRequest)
	assert.Equal(t, int64(42), fReq.UserId)
	require.NotNil(t, fReq.AfterId)
	assert.Equal(t, int64(10), *fReq.AfterId)
	require.NotNil(t, fReq.Limit)
	assert.Equal(t, int64(5), *fReq.Limit)
	pReq := impl.reqs["GetPublishedArticles"].(*springarticlepb.GetPublishedArticlesRequest)
	assert.Equal(t, int64(2), pReq.GetPage())
	assert.Equal(t, int64(10), pReq.GetSize())
	assert.Equal(t, int64(7), impl.reqs["IsAdminUser"].(*springuserpb.IsAdminUserRequest).Id)

	statsReq := impl.reqs["GetArticleStatsBatch"].(*springarticlepb.GetArticleStatsBatchRequest)
	require.NotNil(t, statsReq.Body)
	assert.Equal(t, []int64{101}, statsReq.Body.Ids)
	assert.Equal(t, []int64{42}, statsReq.Body.AuthorIds)
	assert.Equal(t, []int64{101}, impl.reqs["GetArticlesByIds"].(*springarticlepb.GetArticlesByIdsRequest).GetBody().GetIds())
	assert.Equal(t, []int64{7}, impl.reqs["GetUsersByIds"].(*springuserpb.GetUsersByIdsRequest).GetBody().GetIds())
	assert.Equal(t, []int64{3}, impl.reqs["GetCategoriesByIds"].(*springcategorypb.GetCategoriesByIdsRequest).GetBody().GetIds())
	assert.Equal(t, []int64{4}, impl.reqs["GetSubCategoriesByIds"].(*springcategorypb.GetSubCategoriesByIdsRequest).GetBody().GetIds())
}

func TestSpringFallbackOnlyOnTransientAndDiscoveryFailure(t *testing.T) {
	impl := &fakeSpringServer{failMode: map[string]codes.Code{"IsAdminUser": codes.Unavailable}}
	lis, _ := startSpringBufServer(t, impl)
	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		assert.Contains(t, r.URL.Path, "/users/internal/is-admin/7")
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":false}`))
	}))
	defer httpSrv.Close()
	u, err := url.Parse(httpSrv.URL)
	assert.NoError(t, err)
	httpPort, _ := strconv.Atoi(u.Port())

	c, _ := newSpringTestClient(t, lis, httpPort, GRPCConfig{Enabled: true, FallbackHTTP: true})
	admin, err := c.IsAdminUser(context.Background(), 7)
	assert.NoError(t, err)
	assert.False(t, admin)
	assert.Equal(t, int32(1), httpHits.Load())

	// 业务 NOT_FOUND 不回退 HTTP
	impl.mu.Lock()
	impl.failMode["IsAdminUser"] = codes.NotFound
	impl.mu.Unlock()
	_, err = c.IsAdminUser(context.Background(), 7)
	assert.Equal(t, codes.NotFound, status.Code(err))
	assert.Equal(t, int32(1), httpHits.Load())

	// 寻址失败（无 grpc_port 实例）回退 HTTP
	nc := c.namingClient.(*springFakeNaming)
	nc.instances[0].Metadata = map[string]string{}
	impl.failMode["IsAdminUser"] = codes.Unavailable
	admin, err = c.IsAdminUser(context.Background(), 7)
	assert.NoError(t, err)
	assert.False(t, admin)
	assert.Equal(t, int32(2), httpHits.Load())
}

func TestSpringDefaultDisabledKeepsHTTP(t *testing.T) {
	var httpHits atomic.Int32
	httpSrv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		httpHits.Add(1)
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":true}`))
	}))
	defer httpSrv.Close()
	u, _ := url.Parse(httpSrv.URL)
	httpPort, _ := strconv.Atoi(u.Port())

	logger, _ := utils.NewZeroLogger(t.TempDir(), true)
	defer logger.Close()
	nc := &springFakeNaming{instances: []model.Instance{{Ip: "127.0.0.1", Port: uint64(httpPort), Enable: true, Healthy: true}}}
	c := NewSpringClient(nc, client.RemoteCallConfig{Timeout: time.Second, MaxRetries: 1}, logger, nil)
	defer c.Close()

	admin, err := c.IsAdminUser(context.Background(), 7)
	assert.NoError(t, err)
	assert.True(t, admin)
	assert.Equal(t, int32(1), httpHits.Load())
}

func TestGRPCZeroTimeoutInheritsHTTPRemoteCallTimeout(t *testing.T) {
	logger, err := utils.NewZeroLogger(t.TempDir(), true)
	require.NoError(t, err)
	defer logger.Close()

	c := NewSpringClient(nil, client.RemoteCallConfig{Timeout: 45 * time.Second}, logger, nil)
	c.ConfigureGRPC(GRPCConfig{Enabled: true, FallbackHTTP: true, Timeout: 0, AccessLog: true})
	snap := c.rpcClient.Snapshot()
	assert.Equal(t, time.Duration(0), snap.Timeout)
	assert.Equal(t, 45*time.Second, snap.HTTPTimeout)
	assert.True(t, snap.Enabled)
	c.Close()
}
