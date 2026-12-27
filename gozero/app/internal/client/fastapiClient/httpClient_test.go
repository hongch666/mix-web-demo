package fastapiClient

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"app/common/constants"

	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func newFastapiHTTPTestClient(t *testing.T, handler http.HandlerFunc) *FastapiClient {
	t.Helper()
	httpSrv := httptest.NewServer(handler)
	t.Cleanup(httpSrv.Close)
	httpPort := mustServerPort(t, httpSrv.URL)
	nc := &fakeSearchNamingClient{instances: []model.Instance{instanceWithGRPC("127.0.0.1", httpPort, "")}}
	return newTestFastapiClient(t, nc, GRPCConfig{Enabled: false, FallbackHTTP: false})
}

func TestHTTPEnhanceGraphAndVectorRequestBodies(t *testing.T) {
	c := newFastapiHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/graph-search/internal/enhance":
			assert.Equal(t, http.MethodPost, r.Method)
			var body map[string]any
			require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
			assert.Equal(t, float64(7), body["user_id"])
			assert.Equal(t, "go", body["keyword"])
			assert.Equal(t, []any{float64(201)}, body["article_ids"])
			assert.Equal(t, "分类", body["category_name"])
			assert.Equal(t, "子分类", body["sub_category_name"])
			assert.Equal(t, []any{"Go"}, body["tags"])
			assert.Equal(t, float64(10), body["limit"])
			assert.Equal(t, "hybrid", body["mode"])
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"items":[{"article_id":201,"graph_score":0.7,"reason":"http","relations":[{"type":"TAG","name":"Go","score":0.5,"reason":"同标签"}],"matched_tags":["Go"],"matched_paths":["a-b"]}]}}`))
		case "/vector-search/internal/enhance":
			assert.Equal(t, http.MethodPost, r.Method)
			var body map[string]any
			require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
			assert.Equal(t, float64(7), body["user_id"])
			assert.Equal(t, "go", body["keyword"])
			assert.Equal(t, float64(10), body["limit"])
			assert.Equal(t, float64(3), body["top_k"])
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"items":[{"article_id":301,"vector_score":0.6,"reason":"http","matched_chunks":[{"article_id":301,"title":"文章B","chunk_index":1,"score":0.5,"content":"片段"}]}]}}`))
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	})

	graphRes, err := c.enhanceGraphHTTP(context.Background(), &GraphEnhanceRequest{
		UserID:          7,
		Keyword:         "go",
		ArticleIDs:      []int64{201},
		CategoryName:    "分类",
		SubCategoryName: "子分类",
		Tags:            []string{"Go"},
		Limit:           10,
		Mode:            "hybrid",
	})
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, graphRes.Code)
	graphItems, err := ParseGraphEnhanceResult(graphRes.Data)
	require.NoError(t, err)
	require.Len(t, graphItems, 1)
	assert.Equal(t, int64(201), graphItems[0].ArticleID)
	assert.Equal(t, "Go", graphItems[0].Relations[0].Name)

	vectorRes, err := c.enhanceVectorHTTP(context.Background(), &VectorEnhanceRequest{
		UserID:          7,
		Keyword:         "go",
		ArticleIDs:      []int64{301},
		CategoryName:    "分类",
		SubCategoryName: "子分类",
		Tags:            []string{"Go"},
		Limit:           10,
		TopK:            3,
		Mode:            "hybrid",
	})
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, vectorRes.Code)
	vectorItems, err := ParseVectorEnhanceResult(vectorRes.Data)
	require.NoError(t, err)
	require.Len(t, vectorItems, 1)
	assert.Equal(t, int64(301), vectorItems[0].ArticleID)
	assert.Equal(t, "片段", vectorItems[0].MatchedChunks[0].Content)
}

func TestHTTPEnhanceReturnsErrorWhenServiceUnavailable(t *testing.T) {
	c := newFastapiHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = w.Write([]byte(`{"code":500,"msg":"fail","data":null}`))
	})

	_, err := c.enhanceGraphHTTP(context.Background(), &GraphEnhanceRequest{ArticleIDs: []int64{1}})
	require.Error(t, err)
	_, err = c.enhanceVectorHTTP(context.Background(), &VectorEnhanceRequest{Keyword: "k", ArticleIDs: []int64{1}})
	require.Error(t, err)
}

func TestHTTPEnhanceRejectsEmptyRequests(t *testing.T) {
	c := newFastapiHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		t.Fatalf("参数校验失败时不应发起 HTTP 请求: %s", r.URL.Path)
	})

	_, err := c.EnhanceGraph(context.Background(), &GraphEnhanceRequest{})
	require.Error(t, err)
	_, err = c.EnhanceVector(context.Background(), &VectorEnhanceRequest{ArticleIDs: []int64{1}})
	require.Error(t, err)
	_, err = c.EnhanceVector(context.Background(), &VectorEnhanceRequest{Keyword: "k"})
	require.Error(t, err)
}

func TestHTTPLoadSearchConfigSuccess(t *testing.T) {
	c := newFastapiHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		assert.Equal(t, http.MethodGet, r.Method)
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/algorithm/internal/search/weights":
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"weights":[{"key":"es_score_weight","value":1.4,"description":"ES权重"},{"key":"vector_score_weight","value":0.35,"description":"向量权重"}]}}`))
		case "/algorithm/internal/search/script":
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"es_script":"return doc['score'].value"}}`))
		case "/algorithm/internal/search/script-params":
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"script_params":[{"weight_key":"es_score_weight","param_name":"esW","description":"参数"}]}}`))
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	})

	weights, err := c.loadSearchWeightsHTTP(context.Background())
	require.NoError(t, err)
	assert.Equal(t, 1.4, weights.ESScoreWeight)
	assert.Equal(t, 0.35, weights.VectorScoreWeight)

	script, err := c.loadSearchScriptHTTP(context.Background())
	require.NoError(t, err)
	assert.Equal(t, "return doc['score'].value", script.EsScript)

	params, err := c.loadSearchScriptParamsHTTP(context.Background())
	require.NoError(t, err)
	assert.Equal(t, "esW", params["es_score_weight"])
}

func TestHTTPLoadSearchConfigRejectsInvalidPayloadAndError(t *testing.T) {
	invalid := newFastapiHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{}}`))
	})
	_, err := invalid.loadSearchWeightsHTTP(context.Background())
	require.Error(t, err)
	_, err = invalid.loadSearchScriptHTTP(context.Background())
	require.Error(t, err)
	_, err = invalid.loadSearchScriptParamsHTTP(context.Background())
	require.Error(t, err)

	failing := newFastapiHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = w.Write([]byte(`{"code":500,"msg":"fail","data":null}`))
	})
	_, err = failing.loadSearchWeightsHTTP(context.Background())
	require.Error(t, err)
	_, err = failing.loadSearchScriptHTTP(context.Background())
	require.Error(t, err)
	_, err = failing.loadSearchScriptParamsHTTP(context.Background())
	require.Error(t, err)
}
