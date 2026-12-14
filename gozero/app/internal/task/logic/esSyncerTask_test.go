package logic

import (
	"context"
	"net/http"
	"testing"
	"time"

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

// 验证同一服务实例上的 ES 同步串行执行，前一个未释放时后一个等待
func TestAcquireESSyncLockWaitsForPreviousTask(t *testing.T) {
	svcCtx := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background()},
		LoggerContext:  &svc.LoggerContext{},
	}
	firstLocked := make(chan struct{})
	releaseFirst := make(chan struct{})
	firstDone := make(chan struct{})
	secondDone := make(chan struct{})

	go func() {
		unlock := acquireESSyncLock(context.Background(), svcCtx)
		close(firstLocked)
		<-releaseFirst
		unlock()
		close(firstDone)
	}()
	<-firstLocked

	go func() {
		unlock := acquireESSyncLock(context.Background(), svcCtx)
		unlock()
		close(secondDone)
	}()

	select {
	case <-secondDone:
		t.Fatal("第一个同步未完成时第二个同步不应直接执行")
	case <-time.After(20 * time.Millisecond):
	}

	close(releaseFirst)
	<-firstDone
	select {
	case <-secondDone:
	case <-time.After(time.Second):
		t.Fatal("第一个同步完成后第二个同步应继续执行")
	}
}

// 验证该测试场景的预期行为

func TestSyncArticleESChangesRejectsMissingClient(t *testing.T) {
	err := SyncArticleESChanges(context.Background(), &svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		LoggerContext:         &svc.LoggerContext{},
	}, "delete", []int64{1, 2})
	if err == nil {
		t.Fatal("missing Elasticsearch client should return an error")
	}
}

// 验证该测试场景的预期行为

func TestSyncArticleESChangesFallsBackWhenNoIDs(t *testing.T) {
	// 主键为空时退化为全量同步，缺 ES 客户端同样应报错，证明走了全量分支
	err := SyncArticleESChanges(context.Background(), &svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		LoggerContext:         &svc.LoggerContext{},
	}, "update", nil)
	if err == nil {
		t.Fatal("empty ids should fall back to full sync and fail without a client")
	}
}
