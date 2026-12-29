package search

import (
	"context"
	"errors"
	"io"
	"net/http"
	"strings"
	"testing"

	"app/common/client"
	"app/common/constants"
	commontestkit "app/common/testkit"
	"app/internal/client/springClient"
)

// searchSpringClientFake 搜索模型使用的 Spring 客户端替身，记录统计查询参数并返回预置结果
type searchSpringClientFake struct {
	springClient.Client
	stats      springClient.ArticleStats
	statsErr   error
	calls      int
	lastIDs    []int64
	lastAuthor []int64
}

// FetchArticleStats 记录统计查询参数并返回预置统计结果或错误
func (f *searchSpringClientFake) FetchArticleStats(_ context.Context, articleIDs, authorIDs []int64) (springClient.ArticleStats, error) {
	f.calls++
	f.lastIDs = append([]int64(nil), articleIDs...)
	f.lastAuthor = append([]int64(nil), authorIDs...)
	return f.stats, f.statsErr
}

// writeSearchJSON 写出固定 JSON 响应
func writeSearchJSON(w http.ResponseWriter, status int, body string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write([]byte(body))
}

// TestSearchArticleReturnsNilClientError 校验缺少 ES 客户端时搜索与批量查询返回明确错误
func TestSearchArticleReturnsNilClientError(t *testing.T) {
	model := &searchModel{}
	if _, _, err := model.SearchArticle(context.Background(), ArticleSearchDTO{}, "", nil, nil); !errors.Is(err, ErrNilESClient) {
		t.Fatalf("缺少 ES 客户端应返回 ErrNilESClient: %v", err)
	}
	if _, err := model.GetArticlesByIDs(context.Background(), []int64{1}); !errors.Is(err, ErrNilESClient) {
		t.Fatalf("缺少 ES 客户端应返回 ErrNilESClient: %v", err)
	}
}

// TestSearchArticleBuildsQueryAndFillsStats 覆盖带关键词、脚本打分、高亮与实时统计回填的检索路径
func TestSearchArticleBuildsQueryAndFillsStats(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	var capturedBody string
	esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost || r.URL.Path != "/"+articlesIndexName+"/_search" {
			t.Errorf("未预期的 ES 请求: %s %s", r.Method, r.URL.Path)
		}
		body, _ := io.ReadAll(r.Body)
		capturedBody = string(body)
		writeSearchJSON(w, http.StatusOK, `{"took":1,"timed_out":false,"hits":{"total":{"value":2,"relation":"eq"},"hits":[{"_index":"articles","_id":"1","_score":3.5,"_source":{"id":1,"title":"snap","content":"snapc","user_id":5,"tags":"snap","status":1,"views":1,"like_count":1,"collect_count":1,"author_follow_count":1,"ai_score":1,"user_score":1,"ai_comment_count":1,"user_comment_count":1},"highlight":{"title":["<em>t</em>"],"content":["<em>c</em>"],"tags":["<em>g</em>"]}},{"_index":"articles","_id":"2","_source":{"id":2,"title":"second","user_id":6,"status":1,"views":9}}]}}`)
	})
	spring := &searchSpringClientFake{stats: springClient.ArticleStats{
		Views:         map[int64]int{1: 100},
		Likes:         map[int64]int64{1: 11},
		Collects:      map[int64]int64{1: 22},
		Follows:       map[int64]int64{5: 33},
		CommentScores: map[int64]map[string]springClient.CommentScoreVO{1: {"ai": {AverageScore: 8, Count: 2}, "user": {AverageScore: 7, Count: 1}}},
	}}
	model := &searchModel{esClient: esClient, springClient: spring, logger: logger}
	userID := uint64(5)
	start := "2026-01-01 00:00:00"
	end := "2026-01-02 00:00:00"

	articles, total, err := model.SearchArticle(context.Background(), ArticleSearchDTO{
		Keyword: "mysql", UserID: &userID, Username: "ali", CategoryName: "技术", SubCategoryName: "后端",
		StartDate: &start, EndDate: &end, Page: 2, Size: 5,
	}, "return 1", &SearchWeights{ESScoreWeight: 0.5}, ScriptParamMapping{
		"es_score_weight": "w_es", "ai_rating_weight": "", "views_weight": "w_views",
	})
	if err != nil {
		t.Fatalf("搜索失败: %v", err)
	}
	if spring.calls != 0 {
		t.Fatalf("SearchArticle 不应同步执行统计回填，应交给上层并发编排: calls=%d", spring.calls)
	}
	model.FillArticleStats(context.Background(), articles, []int64{articles[0].ID, articles[1].ID})
	if total != 2 || len(articles) != 2 {
		t.Fatalf("结果数量不正确: total=%d len=%d", total, len(articles))
	}
	first := articles[0]
	if first.Title != "<em>t</em>" || first.Content != "<em>c</em>" || first.Tags != "<em>g</em>" {
		t.Fatalf("高亮结果未覆盖: %+v", first)
	}
	if first.ESScore != 3.5 || first.Views != 100 || first.LikeCount != 11 || first.CollectCount != 22 ||
		first.AuthorFollowCount != 33 || first.AIScore != 8 || first.AICommentCount != 2 ||
		first.UserScore != 7 || first.UserCommentCount != 1 {
		t.Fatalf("实时统计回填不正确: %+v", first)
	}
	if articles[1].Views != 9 || articles[1].Title != "second" {
		t.Fatalf("未命中统计的文章应保留 ES 原值: %+v", articles[1])
	}
	if !strings.Contains(capturedBody, `"script_score"`) || !strings.Contains(capturedBody, `"highlight"`) ||
		!strings.Contains(capturedBody, `"from":5`) || !strings.Contains(capturedBody, `"size":5`) {
		t.Fatalf("搜索请求体不符合预期: %s", capturedBody)
	}
	if spring.calls != 1 || len(spring.lastIDs) != 2 || spring.lastIDs[0] != 1 || len(spring.lastAuthor) != 2 {
		t.Fatalf("实时统计查询参数不正确: calls=%d ids=%v authors=%v", spring.calls, spring.lastIDs, spring.lastAuthor)
	}
}

// TestSearchArticleDefaultsPagingAndSortingBranches 覆盖无关键词排序、默认分页、非法日期与分值跟踪分支
func TestSearchArticleDefaultsPagingAndSortingBranches(t *testing.T) {
	emptyHits := `{"took":1,"timed_out":false,"hits":{"total":{"value":0,"relation":"eq"},"hits":[]}}`
	var capturedBody string
	esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		capturedBody = string(body)
		writeSearchJSON(w, http.StatusOK, emptyHits)
	})
	model := &searchModel{esClient: esClient}
	badStart, badEnd := "bad-start", "bad-end"

	if _, _, err := model.SearchArticle(context.Background(), ArticleSearchDTO{StartDate: &badStart, EndDate: &badEnd}, "", nil, nil); err != nil {
		t.Fatalf("非法日期不应阻断检索: %v", err)
	}
	if !strings.Contains(capturedBody, `"sort"`) || strings.Contains(capturedBody, `"highlight"`) {
		t.Fatalf("无关键词应按创建时间排序且不加高亮: %s", capturedBody)
	}
	if !strings.Contains(capturedBody, `"from":0`) || !strings.Contains(capturedBody, `"size":10`) {
		t.Fatalf("默认分页应为第一页每页 10 条: %s", capturedBody)
	}

	if _, _, err := model.SearchArticle(context.Background(), ArticleSearchDTO{}, "return 1", &SearchWeights{ESScoreWeight: 0.4}, nil); err != nil {
		t.Fatalf("无关键词脚本检索失败: %v", err)
	}
	if !strings.Contains(capturedBody, `"track_scores":true`) || !strings.Contains(capturedBody, `"script_score"`) {
		t.Fatalf("无关键词脚本检索应开启 track_scores: %s", capturedBody)
	}
}

// TestSearchArticleErrorBranches 覆盖 ES 查询失败、命中为空、文档解析失败与空结果分支
func TestSearchArticleErrorBranches(t *testing.T) {
	cases := []struct {
		name       string
		status     int
		body       string
		wantErr    bool
		wantErrIs  error
		wantLength int
	}{
		{name: "ES 查询失败", status: http.StatusInternalServerError, body: `{"error":"search failed"}`, wantErr: true},
		{name: "命中结构缺失", status: http.StatusOK, body: `{"took":1,"timed_out":false}`, wantErr: true, wantErrIs: ErrSearchHitsEmpty},
		{name: "文档来源非法", status: http.StatusOK, body: `{"took":1,"timed_out":false,"hits":{"total":{"value":1,"relation":"eq"},"hits":[{"_index":"articles","_id":"1","_source":"bad"}]}}`, wantErr: true},
		{name: "空命中列表", status: http.StatusOK, body: `{"took":1,"timed_out":false,"hits":{"total":{"value":0,"relation":"eq"},"hits":[]}}`, wantLength: 0},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
				writeSearchJSON(w, c.status, c.body)
			})
			model := &searchModel{esClient: esClient}
			articles, total, err := model.SearchArticle(context.Background(), ArticleSearchDTO{Keyword: "x"}, "", nil, nil)
			if c.wantErr {
				if err == nil {
					t.Fatal("应返回错误")
				}
				if c.wantErrIs != nil && !errors.Is(err, c.wantErrIs) {
					t.Fatalf("错误类型不正确: %v", err)
				}
				return
			}
			if err != nil || len(articles) != c.wantLength || total != 0 {
				t.Fatalf("空结果分支不正确: articles=%v total=%d err=%v", articles, total, err)
			}
		})
	}
}

// TestFillArticleStatsHandlesNilAndErrors 覆盖统计回填的入参为空、查询失败降级与日志缺失分支
func TestFillArticleStatsHandlesNilAndErrors(t *testing.T) {
	model := &searchModel{}
	model.fillArticleStats(context.Background(), nil, nil)
	model.fillArticleStats(context.Background(), []ArticleES{{ID: 1}}, []int64{1})

	failing := &searchSpringClientFake{statsErr: errors.New("stats failed")}
	model.springClient = failing
	model.fillArticleStats(context.Background(), []ArticleES{{ID: 1, Views: 5}}, []int64{1})

	model.logger = commontestkit.NewTestLogger(t)
	model.fillArticleStats(context.Background(), []ArticleES{{ID: 1, Views: 5}}, []int64{1})
	if failing.calls != 2 {
		t.Fatalf("统计查询次数不正确: %d", failing.calls)
	}
}

// TestGetArticlesByIDsBranches 覆盖空主键、文档缺失、未发布过滤、来源非法与查询失败分支
func TestGetArticlesByIDsBranches(t *testing.T) {
	esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/_mget" {
			t.Errorf("未预期的 ES 请求: %s %s", r.Method, r.URL.Path)
		}
		writeSearchJSON(w, http.StatusOK, `{"docs":[{"_index":"articles","_id":"1","found":true,"_source":{"id":1,"user_id":5,"status":1,"title":"ok"}},{"_index":"articles","_id":"2","found":false},{"_index":"articles","_id":"3","found":true,"_source":"bad"},{"_index":"articles","_id":"4","found":true,"_source":{"id":4,"status":0}}]}`)
	})
	spring := &searchSpringClientFake{stats: springClient.ArticleStats{Views: map[int64]int{1: 10}}}
	model := &searchModel{esClient: esClient, springClient: spring}

	empty, err := model.GetArticlesByIDs(context.Background(), nil)
	if err != nil || len(empty) != 0 {
		t.Fatalf("空主键应返回空结果: %v %v", empty, err)
	}
	articles, err := model.GetArticlesByIDs(context.Background(), []int64{1, 2, 3, 4})
	if err != nil || len(articles) != 1 || articles[0].ID != 1 || articles[0].Views != 10 {
		t.Fatalf("批量查询结果不正确: articles=%v err=%v", articles, err)
	}
	if len(spring.lastIDs) != 1 || spring.lastIDs[0] != 1 {
		t.Fatalf("统计回填应只使用已发布文档: %v", spring.lastIDs)
	}

	failingClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
		writeSearchJSON(w, http.StatusInternalServerError, `{"error":"mget failed"}`)
	})
	if _, err := (&searchModel{esClient: failingClient}).GetArticlesByIDs(context.Background(), []int64{1}); err == nil {
		t.Fatal("多文档查询失败应返回错误")
	}
}

// TestGetParamNameBranches 覆盖脚本参数映射缺失、空值与正常映射分支
func TestGetParamNameBranches(t *testing.T) {
	if got := getParamName(nil, "key"); got != "key" {
		t.Fatalf("映射缺失应返回原 key: %s", got)
	}
	if got := getParamName(ScriptParamMapping{}, "key"); got != "key" {
		t.Fatalf("未配置映射应返回原 key: %s", got)
	}
	if got := getParamName(ScriptParamMapping{"key": ""}, "key"); got != "key" {
		t.Fatalf("空映射值应返回原 key: %s", got)
	}
	if got := getParamName(ScriptParamMapping{"key": "mapped"}, "key"); got != "mapped" {
		t.Fatalf("应返回映射后的参数名: %s", got)
	}
}

// TestSearchStatsFillMetricsAreUnique 校验回填指标名无重复且覆盖评论评分，指标名与检索时的并行拉取顺序一一对应，重复或缺失会导致降级日志错位
func TestSearchStatsFillMetricsAreUnique(t *testing.T) {
	seen := make(map[string]bool, len(constants.SEARCH_STATS_FILL_METRICS))
	for _, metric := range constants.SEARCH_STATS_FILL_METRICS {
		if seen[metric] {
			t.Fatalf("回填指标名重复: %s", metric)
		}
		seen[metric] = true
	}

	if !seen["comment_scores"] {
		t.Fatal("回填指标名缺少 comment_scores")
	}
}

// TestApplyCommentScoresOverwritesSnapshot 校验 AI 与用户评分被 Spring 实时值覆盖
func TestApplyCommentScoresOverwritesSnapshot(t *testing.T) {
	article := ArticleES{ID: 1, AIScore: 1.5, AICommentCount: 1, UserScore: 2.5, UserCommentCount: 2}

	applyCommentScores(&article, map[string]springClient.CommentScoreVO{
		"ai":   {AverageScore: 8.6, Count: 9},
		"user": {AverageScore: 6.1, Count: 3},
	})

	if article.AIScore != 8.6 || article.AICommentCount != 9 {
		t.Fatalf("AI 评分回填结果 = (%v, %d)，期望 (8.6, 9)", article.AIScore, article.AICommentCount)
	}
	if article.UserScore != 6.1 || article.UserCommentCount != 3 {
		t.Fatalf("用户评分回填结果 = (%v, %d)，期望 (6.1, 3)", article.UserScore, article.UserCommentCount)
	}
}

// TestApplyCommentScoresKeepsSnapshotWhenScoresMissing 校验缺失的评分类型保留 ES 文档原值
func TestApplyCommentScoresKeepsSnapshotWhenScoresMissing(t *testing.T) {
	cases := []struct {
		name   string
		scores map[string]springClient.CommentScoreVO
	}{
		{name: "评分为空", scores: nil},
		{name: "只有AI评分", scores: map[string]springClient.CommentScoreVO{"ai": {AverageScore: 7, Count: 2}}},
		{name: "只有用户评分", scores: map[string]springClient.CommentScoreVO{"user": {AverageScore: 7, Count: 2}}},
	}

	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			article := ArticleES{ID: 1, AIScore: 1.5, AICommentCount: 1, UserScore: 2.5, UserCommentCount: 2}

			applyCommentScores(&article, c.scores)

			if _, ok := c.scores["ai"]; !ok && (article.AIScore != 1.5 || article.AICommentCount != 1) {
				t.Fatalf("AI 评分缺失时应保留 ES 文档原值，实际 = (%v, %d)", article.AIScore, article.AICommentCount)
			}
			if _, ok := c.scores["user"]; !ok && (article.UserScore != 2.5 || article.UserCommentCount != 2) {
				t.Fatalf("用户评分缺失时应保留 ES 文档原值，实际 = (%v, %d)", article.UserScore, article.UserCommentCount)
			}
		})
	}
}

// TestApplyCommentScoresKeepsSnapshotOnParseFailure 校验统计接口降级（无有效数据）时保留 ES 文档原值
func TestApplyCommentScoresKeepsSnapshotOnParseFailure(t *testing.T) {
	stats, err := springClient.ParseArticleStats(client.Result{})
	if err == nil {
		t.Fatal("空响应应返回解析错误")
	}

	article := ArticleES{ID: 1, AIScore: 1.5, AICommentCount: 1, UserScore: 2.5, UserCommentCount: 2}
	applyCommentScores(&article, stats.CommentScores[article.ID])

	if article.AIScore != 1.5 || article.AICommentCount != 1 {
		t.Fatalf("接口降级时 AI 评分应保留原值，实际 = (%v, %d)", article.AIScore, article.AICommentCount)
	}
	if article.UserScore != 2.5 || article.UserCommentCount != 2 {
		t.Fatalf("接口降级时用户评分应保留原值，实际 = (%v, %d)", article.UserScore, article.UserCommentCount)
	}
}

// TestApplyCommentScoresFromSpringResponse 校验合并统计响应中的评分可按角色回填到文章
func TestApplyCommentScoresFromSpringResponse(t *testing.T) {
	// Spring 的 /articles/internal/stats/batch 在 comment_scores 里返回 [{article_id, role_scores}] 列表
	result := client.Result{Data: map[string]any{
		"views":    []any{},
		"likes":    []any{},
		"collects": []any{},
		"follows":  []any{},
		"comment_scores": []any{
			map[string]any{
				"article_id": 1,
				"role_scores": map[string]any{
					"ai":   map[string]any{"average_score": 8.5, "count": 4},
					"user": map[string]any{"average_score": 6.0, "count": 2},
				},
			},
		},
	}}

	stats, err := springClient.ParseArticleStats(result)
	if err != nil {
		t.Fatal(err)
	}

	article := ArticleES{ID: 1}
	applyCommentScores(&article, stats.CommentScores[article.ID])

	if article.AIScore != 8.5 || article.AICommentCount != 4 {
		t.Fatalf("AI 评分解析回填结果 = (%v, %d)，期望 (8.5, 4)", article.AIScore, article.AICommentCount)
	}
	if article.UserScore != 6.0 || article.UserCommentCount != 2 {
		t.Fatalf("用户评分解析回填结果 = (%v, %d)，期望 (6, 2)", article.UserScore, article.UserCommentCount)
	}
}

// TestEffectiveEsScoreWeight 校验脚本里 ES 相关度分量的实际权重取值
// 无关键词时 _score 恒为 0，sigmoid(_score) 退化成常数项，保留权重只会给所有候选加同一个固定分，故必须归零
func TestEffectiveEsScoreWeight(t *testing.T) {
	cases := []struct {
		name    string
		keyword string
		weights *SearchWeights
		want    float64
	}{
		{name: "有关键词保留配置权重", keyword: "mysql", weights: &SearchWeights{ESScoreWeight: 0.25}, want: 0.25},
		{name: "无关键词权重归零", keyword: "", weights: &SearchWeights{ESScoreWeight: 0.25}, want: 0},
		{name: "权重缺失返回零", keyword: "mysql", weights: nil, want: 0},
	}

	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if got := effectiveEsScoreWeight(c.keyword, c.weights); got != c.want {
				t.Fatalf("effectiveEsScoreWeight(%q) = %v，期望 %v", c.keyword, got, c.want)
			}
		})
	}
}
