package logic

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"app/common/client"
	"app/common/constants"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/client/springClient"
	"app/internal/svc"
	"app/model/search"

	"github.com/olivere/elastic/v7"
)

// 验证该测试场景的预期行为

func TestSyncArticlesToESRejectsMissingClient(t *testing.T) {
	err := SyncArticlesToES(context.Background(), &svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		LoggerContext:         &svc.LoggerContext{},
	})
	if err == nil {
		t.Fatal("missing Elasticsearch client should return an error")
	}
}

// 验证该测试场景的预期行为

func TestNormalizeESDateSupportsISOAndTargetFormats(t *testing.T) {
	tests := []struct{ input, expected string }{
		{"2025-07-16T23:00:50", "2025-07-16 23:00:50"},
		{"2025-07-16T23:00:50Z", "2025-07-16 23:00:50"},
		{"2025-07-16 23:00:50", "2025-07-16 23:00:50"},
		{"invalid", "invalid"},
		{"", ""},
	}
	for _, test := range tests {
		if actual := normalizeESDate(test.input); actual != test.expected {
			t.Fatalf("normalizeESDate(%q) = %q, want %q", test.input, actual, test.expected)
		}
	}
}

// 验证该测试场景的预期行为

func TestToESDatePtrUsesNilForEmptyDate(t *testing.T) {
	if toESDatePtr("") != nil {
		t.Fatal("empty date should map to nil")
	}
	value := toESDatePtr("2025-07-16T23:00:50")
	if value == nil || *value != "2025-07-16 23:00:50" {
		t.Fatalf("unexpected normalized date pointer: %v", value)
	}
}

// 验证该测试场景的预期行为

func TestHashArticleESIsStableAndChangesWithDocument(t *testing.T) {
	first := search.ArticleES{ID: 7, Title: "first"}
	second := search.ArticleES{ID: 7, Title: "second"}
	one, err := hashArticleES(first)
	if err != nil {
		t.Fatal(err)
	}
	two, err := hashArticleES(first)
	if err != nil {
		t.Fatal(err)
	}
	if one != two {
		t.Fatal("same document should produce stable hash")
	}
	three, err := hashArticleES(second)
	if err != nil {
		t.Fatal(err)
	}
	if one == three {
		t.Fatal("different documents should produce different hashes")
	}
}

func TestNonIdempotentESBulkFailuresIgnoresMissingDelete(t *testing.T) {
	tests := []struct {
		name         string
		response     *elastic.BulkResponse
		wantFailures int
	}{
		{
			name: "already deleted document is successful",
			response: &elastic.BulkResponse{
				Items: []map[string]*elastic.BulkResponseItem{{
					"delete": {Status: http.StatusNotFound, Result: "not_found"},
				}},
			},
		},
		{
			name: "other failures remain errors",
			response: &elastic.BulkResponse{
				Items: []map[string]*elastic.BulkResponseItem{
					{"delete": {Status: http.StatusNotFound, Result: "not_found"}},
					{"index": {Status: http.StatusInternalServerError}},
				},
			},
			wantFailures: 1,
		},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			failures := nonIdempotentESBulkFailures(test.response)
			if len(failures) != test.wantFailures {
				t.Fatalf("got %d failures, want %d", len(failures), test.wantFailures)
			}
		})
	}
}

// 验证该测试场景的预期行为

func TestSyncArticleESChangesRejectsMissingClient(t *testing.T) {
	err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, nil, nil, nil), "delete", []int64{1, 2})
	if err == nil {
		t.Fatal("missing Elasticsearch client should return an error")
	}
}

// 验证该测试场景的预期行为

func TestSyncArticleESChangesFallsBackWhenNoIDs(t *testing.T) {
	// 主键为空时退化为全量同步，缺 ES 客户端同样应报错，证明走了全量分支
	err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, nil, nil, nil), "update", nil)
	if err == nil {
		t.Fatal("empty ids should fall back to full sync and fail without a client")
	}
}

// writeESResponse 写出固定 JSON 响应体并设置 JSON 响应头
func writeESResponse(w http.ResponseWriter, status int, body string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write([]byte(body))
}

// esSyncerSpringFake Spring 客户端替身，按场景注入各接口行为并返回预置数据
type esSyncerSpringFake struct {
	springClient.Client
	published     func(ctx context.Context, page, size int) (client.Result, error)
	stats         func(ctx context.Context, articleIDs, authorIDs []int64) (springClient.ArticleStats, error)
	articlesByIDs func(ctx context.Context, ids []int64) (client.Result, error)
	users         func(ctx context.Context, ids []int64) (client.Result, error)
	subCategories func(ctx context.Context, ids []int64) (client.Result, error)
	categories    func(ctx context.Context, ids []int64) (client.Result, error)
}

// GetPublishedArticles 返回预置的分页结果或错误
func (f *esSyncerSpringFake) GetPublishedArticles(ctx context.Context, page, size int) (client.Result, error) {
	if f.published != nil {
		return f.published(ctx, page, size)
	}
	return client.Result{Data: map[string]any{"total": int64(0), "list": []springClient.ArticleVO{}}}, nil
}

// FetchArticleStats 返回预置的统计结果或错误
func (f *esSyncerSpringFake) FetchArticleStats(ctx context.Context, articleIDs, authorIDs []int64) (springClient.ArticleStats, error) {
	if f.stats != nil {
		return f.stats(ctx, articleIDs, authorIDs)
	}
	return springClient.ArticleStats{}, nil
}

// GetArticlesByIDs 返回预置的文章快照或错误
func (f *esSyncerSpringFake) GetArticlesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	if f.articlesByIDs != nil {
		return f.articlesByIDs(ctx, ids)
	}
	return client.Result{Data: []springClient.ArticleVO{}}, nil
}

// GetUsersByIDs 返回预置的用户列表或错误
func (f *esSyncerSpringFake) GetUsersByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	if f.users != nil {
		return f.users(ctx, ids)
	}
	return client.Result{Data: []springClient.UserVO{}}, nil
}

// GetSubCategoriesByIDs 返回预置的子分类列表或错误
func (f *esSyncerSpringFake) GetSubCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	if f.subCategories != nil {
		return f.subCategories(ctx, ids)
	}
	return client.Result{Data: []springClient.SubCategoryVO{}}, nil
}

// GetCategoriesByIDs 返回预置的一级分类列表或错误
func (f *esSyncerSpringFake) GetCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	if f.categories != nil {
		return f.categories(ctx, ids)
	}
	return client.Result{Data: []springClient.CategoryVO{}}, nil
}

// esSyncPagesResult 构造分页文章响应
func esSyncPagesResult(total int64, articles ...springClient.ArticleVO) client.Result {
	return client.Result{Data: map[string]any{"total": total, "list": articles}}
}

// newESSyncTestContext 组装 ES 同步测试所需的最小服务上下文
func newESSyncTestContext(t *testing.T, spring springClient.Client, esClient *elastic.Client, logger *utils.ZeroLogger) *svc.ServiceContext {
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	client := commontestkit.NewRESPClient(t, server.Addr)
	return &svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{ESClient: esClient, RedisClient: client},
		ClientContext:         &svc.ClientContext{SpringClient: spring},
		LoggerContext:         &svc.LoggerContext{Logger: logger},
	}
}

// TestSyncArticlesToESAddsUpdatesAndDeletesStaleDocuments 覆盖全量同步的新增、更新与过期删除路径
func TestSyncArticlesToESAddsUpdatesAndDeletesStaleDocuments(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	var mu sync.Mutex
	var bulkBodies []string
	var scrollCalls int

	esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodHead && r.URL.Path == "/"+esArticlesIndexName:
			w.WriteHeader(http.StatusOK)
		case r.URL.Path == "/"+esArticlesIndexName+"/_search" && r.URL.Query().Get("scroll") != "":
			writeESResponse(w, http.StatusOK, `{"_scroll_id":"scroll-1","took":1,"timed_out":false,"hits":{"total":{"value":2,"relation":"eq"},"hits":[{"_index":"articles","_id":"1","_source":{"id":1,"title":"old"}},{"_index":"articles","_id":"99","_source":{"id":99,"title":"stale"}}]}}`)
		case r.URL.Path == "/_search/scroll":
			mu.Lock()
			scrollCalls++
			mu.Unlock()
			writeESResponse(w, http.StatusOK, `{"_scroll_id":"","took":1,"timed_out":false,"hits":{"total":{"value":0,"relation":"eq"},"hits":[]}}`)
		case r.URL.Path == "/_bulk":
			body, _ := io.ReadAll(r.Body)
			mu.Lock()
			bulkBodies = append(bulkBodies, string(body))
			mu.Unlock()
			writeESResponse(w, http.StatusOK, `{"took":1,"errors":false,"items":[]}`)
		default:
			t.Errorf("未预期的 ES 请求: %s %s", r.Method, r.URL.String())
			w.WriteHeader(http.StatusInternalServerError)
		}
	})

	spring := &esSyncerSpringFake{
		published: func(_ context.Context, page, _ int) (client.Result, error) {
			if page == 1 {
				return esSyncPagesResult(2,
					springClient.ArticleVO{ID: 1, Title: "changed", Content: "c1", UserID: 5, Tags: "go", Status: 1, Views: 11, SubCategoryID: 3, CreateAt: "2025-07-16T23:00:50"},
					springClient.ArticleVO{ID: 2, Title: "new", Content: "c2", UserID: 5, Status: 1},
				), nil
			}
			return esSyncPagesResult(2), nil
		},
		users: func(context.Context, []int64) (client.Result, error) {
			return client.Result{Data: []springClient.UserVO{{ID: 5, Name: "Alice"}}}, nil
		},
		subCategories: func(context.Context, []int64) (client.Result, error) {
			return client.Result{Data: []springClient.SubCategoryVO{{ID: 3, Name: "子类", CategoryID: 9}}}, nil
		},
		categories: func(context.Context, []int64) (client.Result, error) {
			return client.Result{Data: []springClient.CategoryVO{{ID: 9, Name: "一级"}}}, nil
		},
		stats: func(context.Context, []int64, []int64) (springClient.ArticleStats, error) {
			return springClient.ArticleStats{
				Likes:    map[int64]int64{1: 2},
				Collects: map[int64]int64{1: 3},
				Follows:  map[int64]int64{5: 4},
				CommentScores: map[int64]map[string]springClient.CommentScoreVO{
					1: {"ai": {AverageScore: 8.5, Count: 2}, "user": {AverageScore: 6.5, Count: 1}},
				},
			}, nil
		},
	}

	if err := SyncArticlesToES(context.Background(), newESSyncTestContext(t, spring, esClient, logger)); err != nil {
		t.Fatalf("全量同步失败: %v", err)
	}
	if scrollCalls == 0 {
		t.Fatal("应执行滚动扫描")
	}
	if len(bulkBodies) != 2 {
		t.Fatalf("应执行 2 次批量请求（写入与删除），实际 %d 次", len(bulkBodies))
	}
	if !strings.Contains(bulkBodies[0], `"_id":"1"`) || !strings.Contains(bulkBodies[0], `"_id":"2"`) {
		t.Fatalf("写入批次应包含新增与更新的文档: %s", bulkBodies[0])
	}
	if !strings.Contains(bulkBodies[1], `"delete"`) || !strings.Contains(bulkBodies[1], `"_id":"99"`) {
		t.Fatalf("删除批次应清理过期文档: %s", bulkBodies[1])
	}
}

// TestSyncArticlesToESReturnsEarlyErrors 覆盖索引检查、远程分页、统计与批量写入错误分支
func TestSyncArticlesToESReturnsEarlyErrors(t *testing.T) {
	emptyScrollHandler := func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodHead && r.URL.Path == "/"+esArticlesIndexName:
			w.WriteHeader(http.StatusOK)
		case r.URL.Path == "/"+esArticlesIndexName+"/_search":
			writeESResponse(w, http.StatusOK, `{"_scroll_id":"","took":1,"timed_out":false,"hits":{"total":{"value":0,"relation":"eq"},"hits":[]}}`)
		default:
			writeESResponse(w, http.StatusInternalServerError, `{"error":"unexpected"}`)
		}
	}

	t.Run("索引检查失败", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
			writeESResponse(w, http.StatusInternalServerError, `{"error":"index failed"}`)
		})
		err := SyncArticlesToES(context.Background(), newESSyncTestContext(t, &esSyncerSpringFake{}, esClient, nil))
		if err == nil || !strings.Contains(err.Error(), constants.INDEX_CHECK_ERROR_MESSAGE) {
			t.Fatalf("应按索引检查错误包装返回: %v", err)
		}
	})

	t.Run("远程分页失败", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		esClient := commontestkit.NewFakeESClient(t, emptyScrollHandler)
		spring := &esSyncerSpringFake{published: func(context.Context, int, int) (client.Result, error) {
			return client.Result{}, io.ErrUnexpectedEOF
		}}
		err := SyncArticlesToES(context.Background(), newESSyncTestContext(t, spring, esClient, logger))
		if err == nil || !strings.Contains(err.Error(), constants.ES_BULK_SYNC_ERROR_MESSAGE) {
			t.Fatalf("应按远程调用错误包装返回: %v", err)
		}
	})

	t.Run("分页解析失败", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, emptyScrollHandler)
		spring := &esSyncerSpringFake{published: func(context.Context, int, int) (client.Result, error) {
			return client.Result{}, nil
		}}
		err := SyncArticlesToES(context.Background(), newESSyncTestContext(t, spring, esClient, nil))
		if err == nil || !strings.Contains(err.Error(), constants.ES_BULK_SYNC_ERROR_MESSAGE) {
			t.Fatalf("应按分页解析错误包装返回: %v", err)
		}
	})

	t.Run("统计查询失败", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		esClient := commontestkit.NewFakeESClient(t, emptyScrollHandler)
		spring := &esSyncerSpringFake{
			published: func(context.Context, int, int) (client.Result, error) {
				return esSyncPagesResult(1, springClient.ArticleVO{ID: 1, Title: "t", UserID: 5}), nil
			},
			stats: func(context.Context, []int64, []int64) (springClient.ArticleStats, error) {
				return springClient.ArticleStats{}, io.ErrUnexpectedEOF
			},
		}
		err := SyncArticlesToES(context.Background(), newESSyncTestContext(t, spring, esClient, logger))
		if err == nil || !strings.Contains(err.Error(), constants.ARTICLE_STATS_QUERY_ERROR) {
			t.Fatalf("应按统计查询错误包装返回: %v", err)
		}
	})

	t.Run("批量写入失败", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			switch {
			case r.Method == http.MethodHead:
				w.WriteHeader(http.StatusOK)
			case r.URL.Path == "/"+esArticlesIndexName+"/_search":
				writeESResponse(w, http.StatusOK, `{"_scroll_id":"","took":1,"timed_out":false,"hits":{"total":{"value":0,"relation":"eq"},"hits":[]}}`)
			case r.URL.Path == "/_bulk":
				writeESResponse(w, http.StatusInternalServerError, `{"error":"bulk failed"}`)
			default:
				w.WriteHeader(http.StatusNotFound)
			}
		})
		spring := &esSyncerSpringFake{published: func(context.Context, int, int) (client.Result, error) {
			return esSyncPagesResult(1, springClient.ArticleVO{ID: 1, Title: "t", UserID: 5}), nil
		}}
		err := SyncArticlesToES(context.Background(), newESSyncTestContext(t, spring, esClient, nil))
		if err == nil || !strings.Contains(err.Error(), constants.ES_BULK_SYNC_ERROR_MESSAGE) {
			t.Fatalf("应按批量写入错误包装返回: %v", err)
		}
	})

	t.Run("无数据可同步", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		esClient := commontestkit.NewFakeESClient(t, emptyScrollHandler)
		err := SyncArticlesToES(context.Background(), newESSyncTestContext(t, &esSyncerSpringFake{}, esClient, logger))
		if err != nil {
			t.Fatalf("空数据同步不应报错: %v", err)
		}
	})
}

// TestEnsureArticlesIndexBranches 覆盖索引存在、缺失创建与失败分支
func TestEnsureArticlesIndexBranches(t *testing.T) {
	t.Run("索引已存在", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusOK)
				return
			}
			t.Fatalf("索引已存在时不应创建: %s %s", r.Method, r.URL.Path)
		})
		if err := ensureArticlesIndex(context.Background(), newESSyncTestContext(t, nil, esClient, nil)); err != nil {
			t.Fatalf("索引存在时不应报错: %v", err)
		}
	})

	t.Run("索引缺失时创建", func(t *testing.T) {
		created := false
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusNotFound)
				return
			}
			if r.Method == http.MethodPut && r.URL.Path == "/"+esArticlesIndexName {
				created = true
				writeESResponse(w, http.StatusOK, `{"acknowledged":true}`)
				return
			}
			w.WriteHeader(http.StatusNotFound)
		})
		if err := ensureArticlesIndex(context.Background(), newESSyncTestContext(t, nil, esClient, nil)); err != nil {
			t.Fatalf("创建索引失败: %v", err)
		}
		if !created {
			t.Fatal("索引缺失时应发起创建请求")
		}
	})

	t.Run("索引创建失败", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusNotFound)
				return
			}
			writeESResponse(w, http.StatusInternalServerError, `{"error":"create failed"}`)
		})
		err := ensureArticlesIndex(context.Background(), newESSyncTestContext(t, nil, esClient, nil))
		if err == nil || !strings.Contains(err.Error(), constants.INDEX_CREATION_ERROR_MESSAGE) {
			t.Fatalf("应按索引创建错误包装返回: %v", err)
		}
	})
}

// TestLoadExistingESArticlesBranches 覆盖索引不存在、滚动失败与非法文档解析分支
func TestLoadExistingESArticlesBranches(t *testing.T) {
	t.Run("索引不存在返回空映射", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusNotFound)
				return
			}
			w.WriteHeader(http.StatusNotFound)
		})
		docs, err := loadExistingESArticles(context.Background(), newESSyncTestContext(t, nil, esClient, nil))
		if err != nil || len(docs) != 0 {
			t.Fatalf("索引不存在应返回空映射: docs=%v err=%v", docs, err)
		}
	})

	t.Run("滚动查询失败", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusOK)
				return
			}
			writeESResponse(w, http.StatusInternalServerError, `{"error":"scroll failed"}`)
		})
		_, err := loadExistingESArticles(context.Background(), newESSyncTestContext(t, nil, esClient, nil))
		if err == nil || !strings.Contains(err.Error(), constants.ES_BULK_SYNC_ERROR_MESSAGE) {
			t.Fatalf("应按滚动查询错误包装返回: %v", err)
		}
	})

	t.Run("文档内容非法", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusOK)
				return
			}
			writeESResponse(w, http.StatusOK, `{"_scroll_id":"s","took":1,"timed_out":false,"hits":{"total":{"value":1,"relation":"eq"},"hits":[{"_index":"articles","_id":"1","_source":"not-an-object"}]}}`)
		})
		_, err := loadExistingESArticles(context.Background(), newESSyncTestContext(t, nil, esClient, nil))
		if err == nil || !strings.Contains(err.Error(), constants.ES_BULK_SYNC_ERROR_MESSAGE) {
			t.Fatalf("非法文档应返回解析错误: %v", err)
		}
	})
}

// TestExecuteESBulkBranches 覆盖批量请求空、成功、忽略已删除与失败分支
func TestExecuteESBulkBranches(t *testing.T) {
	t.Run("无批量动作直接返回", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
			t.Fatal("无批量动作时不应发起请求")
		})
		if err := executeESBulk(context.Background(), newESSyncTestContext(t, nil, esClient, nil), esClient.Bulk()); err != nil {
			t.Fatalf("无批量动作应返回 nil: %v", err)
		}
	})

	cases := []struct {
		name      string
		body      string
		status    int
		wantError bool
	}{
		{name: "全部成功", body: `{"took":1,"errors":false,"items":[]}`, status: http.StatusOK},
		{name: "重复删除可忽略", body: `{"took":1,"errors":true,"items":[{"delete":{"_id":"1","status":404,"result":"not_found"}}]}`, status: http.StatusOK},
		{name: "真实失败项", body: `{"took":1,"errors":true,"items":[{"index":{"_id":"1","status":500,"result":"error","error":{"type":"x","reason":"boom"}}}]}`, status: http.StatusOK, wantError: true},
		{name: "请求失败", body: `{"error":"bulk failed"}`, status: http.StatusInternalServerError, wantError: true},
	}
	for _, test := range cases {
		t.Run(test.name, func(t *testing.T) {
			esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
				writeESResponse(w, test.status, test.body)
			})
			bulk := esClient.Bulk().Add(elastic.NewBulkIndexRequest().Index(esArticlesIndexName).Id("1").Doc(map[string]any{"id": 1}))
			err := executeESBulk(context.Background(), newESSyncTestContext(t, nil, esClient, nil), bulk)
			if test.wantError && err == nil {
				t.Fatal("应返回错误")
			}
			if !test.wantError && err != nil {
				t.Fatalf("不应返回错误: %v", err)
			}
		})
	}
}

// TestDeleteStaleESArticlesBranches 覆盖空映射与批量删除失败分支
func TestDeleteStaleESArticlesBranches(t *testing.T) {
	if count, err := deleteStaleESArticles(context.Background(), newESSyncTestContext(t, nil, nil, nil), nil); err != nil || count != 0 {
		t.Fatalf("空映射应直接返回 0: count=%d err=%v", count, err)
	}
	esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
		writeESResponse(w, http.StatusInternalServerError, `{"error":"delete failed"}`)
	})
	count, err := deleteStaleESArticles(context.Background(), newESSyncTestContext(t, nil, esClient, nil), map[int64]string{1: "h"})
	if err == nil || count != 0 {
		t.Fatalf("批量删除失败应返回错误: count=%d err=%v", count, err)
	}
}

// TestBuildArticleESBatchFromRemoteBranches 覆盖远程补齐用户、分类、统计与降级分支
func TestBuildArticleESBatchFromRemoteBranches(t *testing.T) {
	articles := []springClient.ArticleVO{{
		ID: 1, Title: "标题", Content: "正文", UserID: 5, Tags: "go", Status: 1, Views: 9,
		SubCategoryID: 3, CreateAt: "2025-07-16T23:00:50",
	}}

	t.Run("完整补齐关联数据与评分", func(t *testing.T) {
		spring := &esSyncerSpringFake{
			users: func(context.Context, []int64) (client.Result, error) {
				return client.Result{Data: []springClient.UserVO{{ID: 5, Name: "Alice"}}}, nil
			},
			subCategories: func(context.Context, []int64) (client.Result, error) {
				return client.Result{Data: []springClient.SubCategoryVO{{ID: 3, Name: "子类", CategoryID: 9}}}, nil
			},
			categories: func(context.Context, []int64) (client.Result, error) {
				return client.Result{Data: []springClient.CategoryVO{{ID: 9, Name: "一级"}}}, nil
			},
			stats: func(context.Context, []int64, []int64) (springClient.ArticleStats, error) {
				return springClient.ArticleStats{
					Likes: map[int64]int64{1: 2}, Collects: map[int64]int64{1: 3}, Follows: map[int64]int64{5: 4},
					CommentScores: map[int64]map[string]springClient.CommentScoreVO{
						1: {"ai": {AverageScore: 8, Count: 2}, "user": {AverageScore: 6, Count: 1}},
					},
				}, nil
			},
		}
		docs, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, nil), articles,
			map[int64]string{}, map[int64]string{}, map[int64]string{}, map[int64]string{})
		if err != nil || len(docs) != 1 {
			t.Fatalf("构建文档失败: docs=%v err=%v", docs, err)
		}
		doc := docs[0]
		if doc.Username != "Alice" || doc.CategoryName != "一级" || doc.SubCategoryName != "子类" ||
			doc.LikeCount != 2 || doc.CollectCount != 3 || doc.AuthorFollowCount != 4 ||
			doc.AIScore != 8 || doc.AICommentCount != 2 || doc.UserScore != 6 || doc.UserCommentCount != 1 ||
			doc.CreateAt == nil || *doc.CreateAt != "2025-07-16 23:00:50" {
			t.Fatalf("文档字段不正确: %+v", doc)
		}
	})

	t.Run("缓存命中时不重复请求用户与分类", func(t *testing.T) {
		spring := &esSyncerSpringFake{
			users: func(context.Context, []int64) (client.Result, error) {
				t.Fatal("用户缓存命中时不应请求")
				return client.Result{}, nil
			},
			subCategories: func(context.Context, []int64) (client.Result, error) {
				t.Fatal("子分类缓存命中时不应请求")
				return client.Result{}, nil
			},
		}
		docs, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, nil), articles,
			map[int64]string{5: "Alice"}, map[int64]string{3: "一级"}, map[int64]string{9: "一级"}, map[int64]string{3: "子类"})
		if err != nil || len(docs) != 1 || docs[0].Username != "Alice" || docs[0].CategoryName != "一级" || docs[0].SubCategoryName != "子类" {
			t.Fatalf("缓存命中结果不正确: docs=%v err=%v", docs, err)
		}
	})

	t.Run("用户与子分类失败时记日志并继续", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		spring := &esSyncerSpringFake{
			users: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, io.ErrUnexpectedEOF
			},
			subCategories: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, io.ErrUnexpectedEOF
			},
		}
		docs, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, logger), articles,
			map[int64]string{}, map[int64]string{}, map[int64]string{}, map[int64]string{})
		if err != nil || len(docs) != 1 || docs[0].Username != "" {
			t.Fatalf("关联查询失败应降级继续: docs=%v err=%v", docs, err)
		}
	})

	t.Run("用户与子分类响应解析失败时忽略", func(t *testing.T) {
		spring := &esSyncerSpringFake{
			users: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, nil
			},
			subCategories: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, nil
			},
		}
		docs, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, nil), articles,
			map[int64]string{}, map[int64]string{}, map[int64]string{}, map[int64]string{})
		if err != nil || len(docs) != 1 {
			t.Fatalf("解析失败应静默降级: docs=%v err=%v", docs, err)
		}
	})

	t.Run("一级分类查询与解析失败时降级", func(t *testing.T) {
		for _, categoryResult := range []struct {
			name string
			fn   func(context.Context, []int64) (client.Result, error)
		}{
			{name: "查询失败", fn: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, io.ErrUnexpectedEOF
			}},
			{name: "解析失败", fn: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, nil
			}},
		} {
			t.Run(categoryResult.name, func(t *testing.T) {
				logger := commontestkit.NewTestLogger(t)
				spring := &esSyncerSpringFake{
					subCategories: func(context.Context, []int64) (client.Result, error) {
						return client.Result{Data: []springClient.SubCategoryVO{{ID: 3, Name: "子类", CategoryID: 9}}}, nil
					},
					categories: categoryResult.fn,
				}
				docs, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, logger), articles,
					map[int64]string{}, map[int64]string{}, map[int64]string{}, map[int64]string{})
				if err != nil || len(docs) != 1 || docs[0].CategoryName != "" || docs[0].SubCategoryName != "子类" {
					t.Fatalf("一级分类失败应降级: docs=%v err=%v", docs, err)
				}
			})
		}
	})

	t.Run("子分类命中已知一级分类时不再查询分类", func(t *testing.T) {
		spring := &esSyncerSpringFake{
			subCategories: func(context.Context, []int64) (client.Result, error) {
				return client.Result{Data: []springClient.SubCategoryVO{
					{ID: 3, Name: "子类", CategoryID: 9},
					{ID: 4, Name: "未知分类子类", CategoryID: 10},
				}}, nil
			},
			categories: func(context.Context, []int64) (client.Result, error) {
				return client.Result{Data: []springClient.CategoryVO{}}, nil
			},
		}
		docs, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, nil), articles,
			map[int64]string{}, map[int64]string{}, map[int64]string{9: "已有分类"}, map[int64]string{})
		if err != nil || len(docs) != 1 || docs[0].CategoryName != "已有分类" {
			t.Fatalf("已知一级分类应复用: docs=%v err=%v", docs, err)
		}
	})

	t.Run("统计查询失败返回错误", func(t *testing.T) {
		spring := &esSyncerSpringFake{stats: func(context.Context, []int64, []int64) (springClient.ArticleStats, error) {
			return springClient.ArticleStats{}, io.ErrUnexpectedEOF
		}}
		_, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, nil), articles,
			map[int64]string{}, map[int64]string{}, map[int64]string{}, map[int64]string{})
		if err == nil || !strings.Contains(err.Error(), constants.ARTICLE_STATS_QUERY_ERROR) {
			t.Fatalf("统计查询失败应返回错误: %v", err)
		}
	})
}

// TestLoadESArticlesByIDsBranches 覆盖空主键、搜索结果解析与查询失败降级分支
func TestLoadESArticlesByIDsBranches(t *testing.T) {
	if hashes, err := loadESArticlesByIDs(context.Background(), newESSyncTestContext(t, nil, nil, nil), nil); err != nil || len(hashes) != 0 {
		t.Fatalf("空主键应返回空映射: hashes=%v err=%v", hashes, err)
	}

	t.Run("解析合法文档并跳过非法文档", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.URL.Path == "/_mget" {
				t.Fatalf("按主键批量写回不应走多文档查询: %s", r.URL.Path)
			}
			writeESResponse(w, http.StatusOK, `{"took":1,"timed_out":false,"hits":{"total":{"value":2,"relation":"eq"},"hits":[{"_index":"articles","_id":"5","_source":{"id":5,"title":"t"}},{"_index":"articles","_id":"6","_source":"bad"}]}}`)
		})
		hashes, err := loadESArticlesByIDs(context.Background(), newESSyncTestContext(t, nil, esClient, nil), []int64{5, 6})
		if err != nil || len(hashes) != 1 || hashes[5] == "" {
			t.Fatalf("应只保留合法文档哈希: hashes=%v err=%v", hashes, err)
		}
	})

	t.Run("搜索失败返回空映射", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
			writeESResponse(w, http.StatusInternalServerError, `{"error":"search failed"}`)
		})
		hashes, err := loadESArticlesByIDs(context.Background(), newESSyncTestContext(t, nil, esClient, nil), []int64{5})
		if err != nil || len(hashes) != 0 {
			t.Fatalf("搜索失败应降级为空映射: hashes=%v err=%v", hashes, err)
		}
	})
}

// TestSyncArticleESChangesExactFlows 覆盖精确删除、补全 upsert、内容未变跳过与异常分支
func TestSyncArticleESChangesExactFlows(t *testing.T) {
	t.Run("删除变更写入批量删除", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		var bulkBody string
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			switch {
			case r.Method == http.MethodHead:
				w.WriteHeader(http.StatusOK)
			case r.URL.Path == "/_bulk":
				body, _ := io.ReadAll(r.Body)
				bulkBody = string(body)
				writeESResponse(w, http.StatusOK, `{"took":1,"errors":false,"items":[]}`)
			default:
				w.WriteHeader(http.StatusNotFound)
			}
		})
		err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, &esSyncerSpringFake{}, esClient, logger), esChangeTypeDelete, []int64{3})
		if err != nil {
			t.Fatalf("精确删除失败: %v", err)
		}
		if !strings.Contains(bulkBody, `"delete"`) || !strings.Contains(bulkBody, `"_id":"3"`) {
			t.Fatalf("删除批次内容不正确: %s", bulkBody)
		}
	})

	t.Run("主键为空退化为全量同步并自动建索引", func(t *testing.T) {
		created := false
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			switch {
			case r.Method == http.MethodHead:
				w.WriteHeader(http.StatusNotFound)
			case r.Method == http.MethodPut && r.URL.Path == "/"+esArticlesIndexName:
				created = true
				writeESResponse(w, http.StatusOK, `{"acknowledged":true}`)
			case r.URL.Path == "/"+esArticlesIndexName+"/_search":
				writeESResponse(w, http.StatusOK, `{"_scroll_id":"","took":1,"timed_out":false,"hits":{"total":{"value":0,"relation":"eq"},"hits":[]}}`)
			default:
				w.WriteHeader(http.StatusNotFound)
			}
		})
		err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, &esSyncerSpringFake{}, esClient, nil), "update", nil)
		if err != nil || !created {
			t.Fatalf("空主键应退化为全量同步并创建索引: created=%v err=%v", created, err)
		}
	})

	t.Run("更新变更写入缺失文档", func(t *testing.T) {
		var bulkBody string
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			switch {
			case r.Method == http.MethodHead:
				w.WriteHeader(http.StatusOK)
			case r.URL.Path == "/"+esArticlesIndexName+"/_search":
				writeESResponse(w, http.StatusOK, `{"took":1,"timed_out":false,"hits":{"total":{"value":0,"relation":"eq"},"hits":[]}}`)
			case r.URL.Path == "/_bulk":
				body, _ := io.ReadAll(r.Body)
				bulkBody = string(body)
				writeESResponse(w, http.StatusOK, `{"took":1,"errors":false,"items":[]}`)
			default:
				w.WriteHeader(http.StatusNotFound)
			}
		})
		spring := &esSyncerSpringFake{
			articlesByIDs: func(context.Context, []int64) (client.Result, error) {
				return client.Result{Data: []springClient.ArticleVO{{ID: 5, Title: "t", Content: "c", UserID: 1, Tags: "x", Status: 1, Views: 10}}}, nil
			},
			stats: func(context.Context, []int64, []int64) (springClient.ArticleStats, error) {
				return springClient.ArticleStats{
					Likes: map[int64]int64{5: 2}, Collects: map[int64]int64{5: 3}, Follows: map[int64]int64{1: 4},
					CommentScores: map[int64]map[string]springClient.CommentScoreVO{
						5: {"ai": {AverageScore: 8, Count: 2}},
					},
				}, nil
			},
		}
		err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, spring, esClient, nil), "insert", []int64{5})
		if err != nil {
			t.Fatalf("精确更新失败: %v", err)
		}
		if !strings.Contains(bulkBody, `"_id":"5"`) || !strings.Contains(bulkBody, `"index"`) {
			t.Fatalf("更新批次内容不正确: %s", bulkBody)
		}
	})

	t.Run("内容未变化的文档不重复写入", func(t *testing.T) {
		expectedDoc := search.ArticleES{
			ID: 5, Title: "t", Content: "c", UserID: 1, Tags: "x", Status: 1, Views: 10,
			LikeCount: 2, CollectCount: 3, AuthorFollowCount: 4,
			AIScore: 8, AICommentCount: 2,
		}
		source, err := json.Marshal(expectedDoc)
		if err != nil {
			t.Fatal(err)
		}
		searchBody := `{"took":1,"timed_out":false,"hits":{"total":{"value":1,"relation":"eq"},"hits":[{"_index":"articles","_id":"5","_source":` + string(source) + `}]}}`
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			switch {
			case r.Method == http.MethodHead:
				w.WriteHeader(http.StatusOK)
			case r.URL.Path == "/"+esArticlesIndexName+"/_search":
				writeESResponse(w, http.StatusOK, searchBody)
			case r.URL.Path == "/_bulk":
				t.Fatal("内容未变化时不应发起批量写入")
			default:
				w.WriteHeader(http.StatusNotFound)
			}
		})
		spring := &esSyncerSpringFake{
			articlesByIDs: func(context.Context, []int64) (client.Result, error) {
				return client.Result{Data: []springClient.ArticleVO{{ID: 5, Title: "t", Content: "c", UserID: 1, Tags: "x", Status: 1, Views: 10}}}, nil
			},
			stats: func(context.Context, []int64, []int64) (springClient.ArticleStats, error) {
				return springClient.ArticleStats{
					Likes: map[int64]int64{5: 2}, Collects: map[int64]int64{5: 3}, Follows: map[int64]int64{1: 4},
					CommentScores: map[int64]map[string]springClient.CommentScoreVO{
						5: {"ai": {AverageScore: 8, Count: 2}},
					},
				}, nil
			},
		}
		if err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, spring, esClient, nil), "update", []int64{5}); err != nil {
			t.Fatalf("内容未变化时不应报错: %v", err)
		}
	})

	t.Run("文章查询与解析失败返回错误", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusOK)
				return
			}
			w.WriteHeader(http.StatusInternalServerError)
		})
		for _, spring := range []*esSyncerSpringFake{
			{articlesByIDs: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, io.ErrUnexpectedEOF
			}},
			{articlesByIDs: func(context.Context, []int64) (client.Result, error) {
				return client.Result{}, nil
			}},
		} {
			err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, spring, esClient, nil), "update", []int64{5})
			if err == nil || !strings.Contains(err.Error(), constants.ES_BULK_SYNC_ERROR_MESSAGE) {
				t.Fatalf("应按批量同步错误包装返回: %v", err)
			}
		}
	})

	t.Run("无文章快照时直接返回", func(t *testing.T) {
		esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusOK)
				return
			}
			w.WriteHeader(http.StatusNotFound)
		})
		spring := &esSyncerSpringFake{articlesByIDs: func(context.Context, []int64) (client.Result, error) {
			return client.Result{Data: []springClient.ArticleVO{}}, nil
		}}
		if err := SyncArticleESChanges(context.Background(), newESSyncTestContext(t, spring, esClient, nil), "update", []int64{5}); err != nil {
			t.Fatalf("无文章快照时不应报错: %v", err)
		}
	})
}

// TestLogAndWrapErrorHandlesNilLogger 校验日志实例缺失时仍返回包装错误
func TestLogAndWrapErrorHandlesNilLogger(t *testing.T) {
	cause := io.ErrUnexpectedEOF
	err := logAndWrapError(nil, "包装失败", cause)
	if err == nil || !strings.Contains(err.Error(), "包装失败") || !strings.Contains(err.Error(), cause.Error()) {
		t.Fatalf("包装错误不正确: %v", err)
	}
}

// TestBuildArticleESBatchFetchesStatsConcurrentlyWithUsersAndSubCategories 验证统计与用户、子分类三路并发且一级分类仍串行依赖子分类结果
func TestBuildArticleESBatchFetchesStatsConcurrentlyWithUsersAndSubCategories(t *testing.T) {
	articles := []springClient.ArticleVO{{ID: 1, Title: "标题", UserID: 5, SubCategoryID: 3, Status: 1}}
	arrived := make(chan string, 3)
	release := make(chan struct{})
	barrier := func(name string) {
		arrived <- name
		<-release
	}
	spring := &esSyncerSpringFake{
		users: func(context.Context, []int64) (client.Result, error) {
			barrier("users")
			return client.Result{Data: []springClient.UserVO{{ID: 5, Name: "Alice"}}}, nil
		},
		subCategories: func(context.Context, []int64) (client.Result, error) {
			barrier("subCategories")
			return client.Result{Data: []springClient.SubCategoryVO{{ID: 3, Name: "子类", CategoryID: 9}}}, nil
		},
		categories: func(context.Context, []int64) (client.Result, error) {
			barrier("categories")
			return client.Result{Data: []springClient.CategoryVO{{ID: 9, Name: "一级"}}}, nil
		},
		stats: func(context.Context, []int64, []int64) (springClient.ArticleStats, error) {
			barrier("stats")
			return springClient.ArticleStats{Likes: map[int64]int64{1: 7}}, nil
		},
	}

	type result struct {
		docs []search.ArticleES
		err  error
	}
	done := make(chan result, 1)
	go func() {
		docs, err := buildArticleESBatchFromRemote(context.Background(), newESSyncTestContext(t, spring, nil, nil), articles,
			map[int64]string{}, map[int64]string{}, map[int64]string{}, map[int64]string{})
		done <- result{docs: docs, err: err}
	}()

	for i := 0; i < 3; i++ {
		select {
		case <-arrived:
		case <-time.After(time.Second):
			close(release)
			t.Fatalf("统计与用户、子分类未并发执行，已到达 %d 路", i)
		}
	}
	select {
	case name := <-arrived:
		close(release)
		t.Fatalf("一级分类依赖子分类结果，不应提前执行: %s", name)
	default:
	}
	close(release)

	got := <-done
	if got.err != nil || len(got.docs) != 1 {
		t.Fatalf("构建文档失败: docs=%v err=%v", got.docs, got.err)
	}
	if got.docs[0].Username != "Alice" || got.docs[0].CategoryName != "一级" || got.docs[0].SubCategoryName != "子类" || got.docs[0].LikeCount != 7 {
		t.Fatalf("并发补齐后的文档字段不正确: %+v", got.docs[0])
	}
}

// TestMarkDeletedArticleIDsUsesPipelineWithTTL 验证删除墓碑通过 Redis pipeline 批量写入并保留 TTL 与错误语义
func TestMarkDeletedArticleIDsUsesPipelineWithTTL(t *testing.T) {
	t.Run("批量写入保留 TTL", func(t *testing.T) {
		server := commontestkit.NewRESPServer(t, func(args []string) []byte {
			switch strings.ToLower(args[0]) {
			case "multi", "set":
				return commontestkit.RESPOK()
			case "exec":
				return []byte("*2\r\n+OK\r\n+OK\r\n")
			default:
				return commontestkit.RESPError("ERR unknown command")
			}
		})
		client := commontestkit.NewRESPClient(t, server.Addr)
		svcCtx := newESSyncTestContext(t, &esSyncerSpringFake{}, nil, commontestkit.NewTestLogger(t))
		svcCtx.InfrastructureContext.RedisClient = client

		markDeletedArticleIDs(context.Background(), svcCtx, []int64{11, 22})

		var setCommands [][]string
		for _, cmd := range server.Commands() {
			if strings.EqualFold(cmd[0], "set") {
				setCommands = append(setCommands, cmd)
			}
		}
		if len(setCommands) != 2 {
			t.Fatalf("应通过单次 pipeline 批量写入两条墓碑: sets=%d", len(setCommands))
		}
		for i, id := range []int64{11, 22} {
			cmd := setCommands[i]
			if len(cmd) < 5 || cmd[1] != constants.ArticleDeletedKey(id) || cmd[2] != "1" || cmd[3] != "ex" || cmd[4] != "3600" {
				t.Fatalf("墓碑写入参数不正确: %v", cmd)
			}
		}
	})

	t.Run("Pipeline 执行失败记录告警", func(t *testing.T) {
		logDir := t.TempDir()
		logger, err := utils.NewZeroLogger(logDir)
		if err != nil {
			t.Fatalf("创建测试日志失败: %v", err)
		}
		server := commontestkit.NewRESPServer(t, func(args []string) []byte {
			if strings.EqualFold(args[0], "set") {
				return commontestkit.RESPError("ERR set failed")
			}
			return commontestkit.RESPError("ERR unknown command")
		})
		client := commontestkit.NewRESPClient(t, server.Addr)
		svcCtx := newESSyncTestContext(t, &esSyncerSpringFake{}, nil, logger)
		svcCtx.InfrastructureContext.RedisClient = client

		markDeletedArticleIDs(context.Background(), svcCtx, []int64{11, 22})
		_ = logger.Close()
		logFile := filepath.Join(logDir, fmt.Sprintf("app_%s.log", time.Now().Format("2006-01-02")))
		content, err := os.ReadFile(logFile)
		if err != nil || !strings.Contains(string(content), "写入文章删除墓碑失败") {
			t.Fatalf("Pipeline 失败应记录告警日志: err=%v content=%s", err, string(content))
		}
	})
}

// TestSyncArticleESChangesLockContentionReturnsRetryableError 校验精确同步在锁被占用或 Redis 缺失时快速返回临时错误而不执行主体
func TestSyncArticleESChangesLockContentionReturnsRetryableError(t *testing.T) {
	originalWait := eventSyncLockWaitTimeout
	eventSyncLockWaitTimeout = 120 * time.Millisecond
	t.Cleanup(func() { eventSyncLockWaitTimeout = originalWait })

	t.Run("分布式锁被占用时快速失败且使用同一锁 key", func(t *testing.T) {
		server := commontestkit.NewRESPServer(t, func(args []string) []byte {
			if strings.EqualFold(args[0], "set") {
				return commontestkit.RESPInt(0)
			}
			return commontestkit.RESPInt(1)
		})
		svcCtx := newESSyncTestContext(t, &esSyncerSpringFake{}, nil, nil)
		svcCtx.InfrastructureContext.RedisClient = commontestkit.NewRESPClient(t, server.Addr)

		started := time.Now()
		err := SyncArticleESChanges(context.Background(), svcCtx, esChangeTypeDelete, []int64{7})
		if err == nil || !strings.Contains(err.Error(), constants.LOCK_TASK_ES_SYNC) {
			t.Fatalf("锁竞争应返回含锁 key 的临时错误: %v", err)
		}
		if time.Since(started) > 2*time.Second {
			t.Fatal("精确同步锁等待未受短超时约束")
		}
	})

	t.Run("Redis 缺失时不绕过锁直接执行", func(t *testing.T) {
		svcCtx := newESSyncTestContext(t, &esSyncerSpringFake{}, nil, nil)
		svcCtx.InfrastructureContext.RedisClient = nil
		err := SyncArticleESChanges(context.Background(), svcCtx, esChangeTypeDelete, []int64{7})
		if err == nil || !strings.Contains(err.Error(), constants.LOCK_TASK_ES_SYNC) {
			t.Fatalf("Redis 缺失应返回锁不可用错误而非直接同步: %v", err)
		}
	})
}
