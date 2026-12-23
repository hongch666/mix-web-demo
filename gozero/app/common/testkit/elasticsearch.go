package testkit

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/olivere/elastic/v7"
)

// NewFakeESClient 启动本地假 Elasticsearch 服务并返回指向它的客户端，测试结束时自动关闭客户端与服务
// 路由 "/" 统一返回集群版本信息，其余路径交给传入的 handler 按场景响应
func NewFakeESClient(t *testing.T, handler http.HandlerFunc) *elastic.Client {
	t.Helper()

	const versionBody = `{"name":"fake","cluster_name":"fake","cluster_uuid":"fake","version":{"number":"7.10.0","build_flavor":"default","build_type":"tar","build_hash":"fake","build_date":"2020-01-01T00:00:00.000Z","build_snapshot":false,"lucene_version":"8.7.0","minimum_wire_compatibility_version":"6.8.0","minimum_index_compatibility_version":"6.0.0-beta1"},"tagline":"You Know, for Search"}`

	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.URL.Path == "/" {
			_, _ = w.Write([]byte(versionBody))
			return
		}
		if handler != nil {
			handler(w, r)
			return
		}
		w.WriteHeader(http.StatusNotFound)
		_ = json.NewEncoder(w).Encode(map[string]any{"error": "not found", "status": http.StatusNotFound})
	}))

	client, err := elastic.NewClient(
		elastic.SetURL(server.URL),
		elastic.SetSniff(false),
		elastic.SetHealthcheck(false),
	)
	if err != nil {
		server.Close()
		t.Fatalf("创建测试 ES 客户端失败: %v", err)
	}
	t.Cleanup(func() {
		client.Stop()
		server.Close()
	})
	return client
}
