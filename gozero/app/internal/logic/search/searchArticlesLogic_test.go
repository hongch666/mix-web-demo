package search

import (
	"context"
	"errors"
	"math"
	"testing"
	"time"

	"app/common/cache"
	commonclient "app/common/client"
	"app/common/keys"
	"app/common/utils"
	"app/internal/client/fastapiClient"
	"app/internal/svc"
	"app/internal/types"
	searchmodel "app/model/search"
)

// TestResolveRecallWindow 校验召回窗口解析与深分页降级边界，验证该测试场景的预期行为
func TestResolveRecallWindow(t *testing.T) {
	cases := []struct {
		name          string
		page          int
		size          int
		wantPage      int
		wantRecall    int
		wantAmplified bool
	}{
		{name: "首页放大召回", page: 1, size: 10, wantPage: 1, wantRecall: 100, wantAmplified: true},
		{name: "同档位内各页共享候选集", page: 10, size: 10, wantPage: 1, wantRecall: 100, wantAmplified: true},
		{name: "跨入下一档位", page: 11, size: 10, wantPage: 1, wantRecall: 200, wantAmplified: true},
		{name: "档位上限边界", page: 20, size: 10, wantPage: 1, wantRecall: 200, wantAmplified: true},
		{name: "超出召回上限退化为窗口内重排", page: 21, size: 10, wantPage: 21, wantRecall: 10, wantAmplified: false},
		{name: "大页尺寸单页放大", page: 1, size: 100, wantPage: 1, wantRecall: 100, wantAmplified: true},
		{name: "大页尺寸恰好到上限", page: 2, size: 100, wantPage: 1, wantRecall: 200, wantAmplified: true},
		{name: "大页尺寸超上限退化", page: 5, size: 50, wantPage: 5, wantRecall: 50, wantAmplified: false},
	}

	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			page, recallSize, amplified := resolveRecallWindow(c.page, c.size)
			if page != c.wantPage || recallSize != c.wantRecall || amplified != c.wantAmplified {
				t.Fatalf("resolveRecallWindow(%d, %d) = (%d, %d, %v), 期望 (%d, %d, %v)",
					c.page, c.size, page, recallSize, amplified, c.wantPage, c.wantRecall, c.wantAmplified)
			}

			// 放大开启时召回条数必须覆盖目标页窗口，否则切页会丢候选
			if amplified && recallSize < c.page*c.size {
				t.Fatalf("recallSize %d 无法覆盖 page*size %d", recallSize, c.page*c.size)
			}
		})
	}
}

// TestPageSlice 校验分页切片边界，验证该测试场景的预期行为
func TestPageSlice(t *testing.T) {
	items := make([]types.ArticleEsItem, 25)
	for i := range items {
		items[i].Id = int64(i + 1)
	}

	cases := []struct {
		name      string
		page      int
		size      int
		wantLen   int
		wantFirst int64
	}{
		{name: "首页", page: 1, size: 10, wantLen: 10, wantFirst: 1},
		{name: "末页不足一页", page: 3, size: 10, wantLen: 5, wantFirst: 21},
		{name: "窗口越界返回空列表", page: 4, size: 10, wantLen: 0, wantFirst: 0},
		{name: "单页覆盖全部候选", page: 1, size: 100, wantLen: 25, wantFirst: 1},
	}

	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got := pageSlice(items, c.page, c.size)
			if len(got) != c.wantLen {
				t.Fatalf("pageSlice 长度 = %d, 期望 %d", len(got), c.wantLen)
			}
			if c.wantLen > 0 && got[0].Id != c.wantFirst {
				t.Fatalf("pageSlice 首元素 Id = %d, 期望 %d", got[0].Id, c.wantFirst)
			}
		})
	}
}

// TestFusionMeanFillAndWeights 校验缺失信号均值填充与融合权重归一，验证该测试场景的预期行为
func TestFusionMeanFillAndWeights(t *testing.T) {
	vectorItems := []fastapiClient.VectorEnhanceItem{
		{ArticleID: 1, VectorScore: 0.8},
		{ArticleID: 2, VectorScore: 1.2},
		{ArticleID: 3, VectorScore: -0.2},
	}

	// clamp01 后为 0.8 / 1.0 / 0.0，均值应为 0.6
	if got := meanOfVectorItems(vectorItems); math.Abs(got-0.6) > 1e-9 {
		t.Fatalf("meanOfVectorItems = %v, 期望 0.6", got)
	}

	if got := meanOfVectorItems(nil); got != 0 {
		t.Fatalf("meanOfVectorItems(nil) = %v, 期望 0", got)
	}

	graphItems := []fastapiClient.GraphEnhanceItem{
		{ArticleID: 1, GraphScore: 0.4},
		{ArticleID: 99, GraphScore: 1.0},
	}
	// 99 为图谱扩召回补入、不在候选集内的文章，不参与均值填充
	if got := meanOfGraphItems([]types.ArticleEsItem{{Id: 1}}, graphItems); math.Abs(got-0.4) > 1e-9 {
		t.Fatalf("meanOfGraphItems = %v, 期望 0.4", got)
	}
	if got := meanOfGraphItems(nil, graphItems); got != 0 {
		t.Fatalf("meanOfGraphItems(nil, ...) = %v, 期望 0", got)
	}

	engine := NewFusionEngine(FusionConfig{
		VectorScoreWeight: 0.3,
		GraphScoreWeight:  0.35,
		HybridMinESWeight: 0.1,
		IsLoggedIn:        true,
		HasKeyword:        true,
		VectorEnabled:     true,
		GraphEnabled:      true,
	})

	sum := engine.esWeight + engine.vectorWeight + engine.graphWeight
	if math.Abs(sum-1) > 1e-9 {
		t.Fatalf("融合权重之和 = %v, 期望 1", sum)
	}

	if engine.esWeight < 0.1-1e-9 {
		t.Fatalf("ES 权重 %v 低于最小保护值 0.1", engine.esWeight)
	}
}

// 验证该测试场景的预期行为

func TestSearchArticlesUsesAmplifiedRecallThenSlicesRequestedPage(t *testing.T) {
	mode := "keyword"
	articles := make([]searchmodel.ArticleES, 25)
	for i := range articles {
		articles[i] = searchmodel.ArticleES{ID: int64(i + 1), ESScore: float64(25 - i)}
	}
	model := &searchModelStub{articles: articles, total: 25}
	client := &fastapiClientStub{
		script:   searchmodel.SearchScript{EsScript: "return 1"},
		weights:  searchmodel.SearchWeights{ESScoreWeight: 1},
		paramMap: searchmodel.ScriptParamMapping{"es_score_weight": "esWeight"},
	}
	logic, cleanup := newSearchLogicForTest(t, model, client)
	defer cleanup()

	response, err := logic.SearchArticles(&types.SearchArticlesReq{
		Page: 2,
		Size: 10,
		Mode: &mode,
	})
	if err != nil {
		t.Fatalf("搜索失败: %v", err)
	}
	if model.searchDTO.Page != 1 || model.searchDTO.Size != 100 {
		t.Fatalf("ES 召回窗口 = page %d size %d, 期望 page 1 size 100", model.searchDTO.Page, model.searchDTO.Size)
	}
	if len(response.List) != 10 || response.List[0].Id != 11 || response.List[9].Id != 20 {
		t.Fatalf("目标页切片错误: %+v", response.List)
	}
	if response.Total != 25 {
		t.Fatalf("总数 = %d, 期望 25", response.Total)
	}
}

// 验证该测试场景的预期行为

func TestSearchArticlesDegradesToRequestedESPageWhenScriptFetchFails(t *testing.T) {
	model := &searchModelStub{
		articles: []searchmodel.ArticleES{{ID: 31, ESScore: 2}, {ID: 32, ESScore: 1}},
		total:    12,
	}
	client := &fastapiClientStub{scriptErr: errors.New("script unavailable")}
	logic, cleanup := newSearchLogicForTest(t, model, client)
	defer cleanup()

	response, err := logic.SearchArticles(&types.SearchArticlesReq{Page: 3, Size: 5})
	if err != nil {
		t.Fatalf("降级搜索失败: %v", err)
	}
	if model.searchDTO.Page != 3 || model.searchDTO.Size != 5 {
		t.Fatalf("降级查询分页 = page %d size %d, 期望 page 3 size 5", model.searchDTO.Page, model.searchDTO.Size)
	}
	if model.esScript != "" || model.weights != nil {
		t.Fatalf("降级查询不应传入脚本和权重: script=%q weights=%+v", model.esScript, model.weights)
	}
	if len(response.List) != 2 || response.List[0].Id != 31 {
		t.Fatalf("降级结果不应再次切页: %+v", response.List)
	}
}

// 相同用户与相同查询条件在缓存 TTL 内只回源检索一次
func TestSearchArticlesReusesCachedResultForSameQuery(t *testing.T) {
	model := &searchModelStub{
		articles: []searchmodel.ArticleES{{ID: 1, Title: "a", ESScore: 1}},
		total:    1,
	}
	client := &fastapiClientStub{
		script:   searchmodel.SearchScript{EsScript: "return 1"},
		weights:  searchmodel.SearchWeights{ESScoreWeight: 1},
		paramMap: searchmodel.ScriptParamMapping{"es_score_weight": "esWeight"},
	}
	logic, cleanup := newSearchLogicForTest(t, model, client)
	defer cleanup()
	logic.svcCtx.SearchResultCache = cache.NewMultiLevelCache[*types.SearchArticlesResp](cache.Options{})

	req := &types.SearchArticlesReq{Page: 1, Size: 10}
	if _, err := logic.SearchArticles(req); err != nil {
		t.Fatalf("首次搜索失败: %v", err)
	}
	if _, err := logic.SearchArticles(req); err != nil {
		t.Fatalf("二次搜索失败: %v", err)
	}

	if model.searchCalls != 1 {
		t.Fatalf("ES 检索次数 = %d, 期望命中缓存后仍为 1", model.searchCalls)
	}
}

// 图谱扩召回返回的候选集外文章按 id 从 ES 补齐后参与融合排序
func TestSearchArticlesAppendsGraphRecallItems(t *testing.T) {
	mode := "hybrid"
	model := &searchModelStub{
		articles: []searchmodel.ArticleES{
			{ID: 1, ESScore: 3},
			{ID: 2, ESScore: 2},
		},
		total:        2,
		byIDArticles: []searchmodel.ArticleES{{ID: 9}},
	}
	client := &fastapiClientStub{
		script:   searchmodel.SearchScript{EsScript: "return 1"},
		weights:  searchmodel.SearchWeights{ESScoreWeight: 1, GraphScoreWeight: 0.5, HybridMinESWeight: 0.1},
		paramMap: searchmodel.ScriptParamMapping{"es_score_weight": "esWeight"},
		graphData: map[string]any{
			"items": []any{
				map[string]any{"article_id": 1, "graph_score": 0.1},
				map[string]any{"article_id": 2, "graph_score": 0.1},
				map[string]any{"article_id": 9, "graph_score": 0.9},
			},
		},
	}
	logic, cleanup := newSearchLogicForTest(t, model, client)
	defer cleanup()
	// 登录用户才启用图谱权重
	logic.ctx = context.WithValue(context.Background(), keys.UserIDKey, int64(7))

	response, err := logic.SearchArticles(&types.SearchArticlesReq{Page: 1, Size: 10, Mode: &mode})
	if err != nil {
		t.Fatalf("搜索失败: %v", err)
	}

	if len(model.requestedIDs) != 1 || model.requestedIDs[0] != 9 {
		t.Fatalf("扩召回补取 id = %v, 期望 [9]", model.requestedIDs)
	}
	if len(response.List) != 3 {
		t.Fatalf("结果条数 = %d, 期望 3", len(response.List))
	}
	if response.List[0].Id != 9 {
		t.Fatalf("图谱分最高的扩召回文章应排在首位, 实际首位 = %d", response.List[0].Id)
	}
	// total 始终由 ES 决定，扩召回不改变总数
	if response.Total != 2 {
		t.Fatalf("total = %d, 期望仍为 ES 的 2", response.Total)
	}
}

type searchModelStub struct {
	articles     []searchmodel.ArticleES
	total        int
	err          error
	searchDTO    searchmodel.ArticleSearchDTO
	esScript     string
	weights      *searchmodel.SearchWeights
	searchCalls  int
	byIDArticles []searchmodel.ArticleES
	byIDErr      error
	requestedIDs []int64
	fillStats    func(context.Context, []searchmodel.ArticleES, []int64)
}

func (s *searchModelStub) SearchArticle(
	_ context.Context,
	searchDTO searchmodel.ArticleSearchDTO,
	esScript string,
	weights *searchmodel.SearchWeights,
	_ searchmodel.ScriptParamMapping,
) ([]searchmodel.ArticleES, int, error) {
	s.searchCalls++
	s.searchDTO = searchDTO
	s.esScript = esScript
	s.weights = weights
	return s.articles, s.total, s.err
}

func (s *searchModelStub) GetArticlesByIDs(
	_ context.Context,
	articleIDs []int64,
) ([]searchmodel.ArticleES, error) {
	s.requestedIDs = append(s.requestedIDs, articleIDs...)
	return s.byIDArticles, s.byIDErr
}

func (s *searchModelStub) FillArticleStats(ctx context.Context, articles []searchmodel.ArticleES, articleIDs []int64) {
	if s.fillStats != nil {
		s.fillStats(ctx, articles, articleIDs)
	}
}

type fastapiClientStub struct {
	script        searchmodel.SearchScript
	weights       searchmodel.SearchWeights
	paramMap      searchmodel.ScriptParamMapping
	scriptErr     error
	graphData     any
	enhanceVector func(context.Context, *fastapiClient.VectorEnhanceRequest) (commonclient.Result, error)
	enhanceGraph  func(context.Context, *fastapiClient.GraphEnhanceRequest) (commonclient.Result, error)
}

func (s *fastapiClientStub) GetSearchScript(context.Context) (searchmodel.SearchScript, error) {
	return s.script, s.scriptErr
}

func (s *fastapiClientStub) GetSearchWeights(context.Context) (searchmodel.SearchWeights, error) {
	return s.weights, nil
}

func (s *fastapiClientStub) GetSearchScriptParams(context.Context) (searchmodel.ScriptParamMapping, error) {
	return s.paramMap, nil
}

func (s *fastapiClientStub) EnhanceGraph(ctx context.Context, req *fastapiClient.GraphEnhanceRequest) (commonclient.Result, error) {
	if s.enhanceGraph != nil {
		return s.enhanceGraph(ctx, req)
	}
	return commonclient.Result{Data: s.graphData}, nil
}

func (s *fastapiClientStub) EnhanceVector(ctx context.Context, req *fastapiClient.VectorEnhanceRequest) (commonclient.Result, error) {
	if s.enhanceVector != nil {
		return s.enhanceVector(ctx, req)
	}
	return commonclient.Result{}, nil
}

func newSearchLogicForTest(
	t *testing.T,
	model searchmodel.SearchModel,
	client fastapiClient.Client,
) (*SearchArticlesLogic, func()) {
	t.Helper()
	logger, err := utils.NewZeroLogger(t.TempDir())
	if err != nil {
		t.Fatalf("创建测试日志失败: %v", err)
	}
	serviceContext := &svc.ServiceContext{
		ModelContext:  &svc.ModelContext{SearchModel: model},
		ClientContext: &svc.ClientContext{FastapiClient: client},
		LoggerContext: &svc.LoggerContext{Logger: logger},
	}
	logic := &SearchArticlesLogic{
		ctx:        context.Background(),
		svcCtx:     serviceContext,
		ZeroLogger: logger,
	}
	return logic, func() {
		_ = logger.Close()
	}
}

// TestSearchArticlesRunsStatsVectorAndGraphConcurrentlyWithPassedCtx 校验统计回填、向量与图谱增强三路并发且透传 search 的 ctx
func TestSearchArticlesRunsStatsVectorAndGraphConcurrentlyWithPassedCtx(t *testing.T) {
	type ctxKey struct{}
	requestCtx := context.WithValue(context.Background(), keys.UserIDKey, int64(7))
	requestCtx = context.WithValue(requestCtx, ctxKey{}, "trace-marker")

	arrived := make(chan string, 3)
	release := make(chan struct{})
	checkCtx := func(ctx context.Context, name string) {
		t.Helper()
		if ctx.Value(ctxKey{}) != "trace-marker" {
			t.Errorf("%s 未透传 search 的 ctx", name)
		}
		arrived <- name
		<-release
	}

	model := &searchModelStub{
		articles: []searchmodel.ArticleES{{ID: 1, ESScore: 3, Tags: "go"}},
		total:    1,
		fillStats: func(ctx context.Context, articles []searchmodel.ArticleES, articleIDs []int64) {
			checkCtx(ctx, "stats")
			if len(articleIDs) != 1 || articleIDs[0] != 1 {
				t.Errorf("统计回填文章 ID 不正确: %v", articleIDs)
			}
			articles[0].Views = 99
		},
	}
	client := &fastapiClientStub{
		script:   searchmodel.SearchScript{EsScript: "return 1"},
		weights:  searchmodel.SearchWeights{ESScoreWeight: 1, VectorScoreWeight: 0.3, GraphScoreWeight: 0.3, HybridMinESWeight: 0.1},
		paramMap: searchmodel.ScriptParamMapping{"es_score_weight": "esWeight"},
		enhanceVector: func(ctx context.Context, _ *fastapiClient.VectorEnhanceRequest) (commonclient.Result, error) {
			checkCtx(ctx, "vector")
			return commonclient.Result{Data: map[string]any{
				"items": []any{map[string]any{"article_id": 1, "vector_score": 0.9}},
			}}, nil
		},
		enhanceGraph: func(ctx context.Context, _ *fastapiClient.GraphEnhanceRequest) (commonclient.Result, error) {
			checkCtx(ctx, "graph")
			return commonclient.Result{}, nil
		},
	}
	logic, cleanup := newSearchLogicForTest(t, model, client)
	defer cleanup()
	logic.ctx = requestCtx

	type result struct {
		resp *types.SearchArticlesResp
		err  error
	}
	done := make(chan result, 1)
	keyword := "mysql"
	mode := "hybrid"
	go func() {
		resp, err := logic.SearchArticles(&types.SearchArticlesReq{Page: 1, Size: 10, Keyword: &keyword, Mode: &mode})
		done <- result{resp: resp, err: err}
	}()

	for i := 0; i < 3; i++ {
		select {
		case <-arrived:
		case <-time.After(time.Second):
			close(release)
			t.Fatalf("统计回填、向量与图谱增强未并发执行，已到达 %d 路", i)
		}
	}
	close(release)
	got := <-done
	if got.err != nil || len(got.resp.List) != 1 || got.resp.List[0].Views != 99 {
		t.Fatalf("并发增强结果不正确: %+v, %v", got.resp, got.err)
	}
}
