package springClient

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strconv"
	"testing"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
)

func newSpringHTTPTestClient(t *testing.T, handler http.HandlerFunc) *SpringClient {
	t.Helper()
	httpSrv := httptest.NewServer(handler)
	t.Cleanup(httpSrv.Close)
	u, err := url.Parse(httpSrv.URL)
	require.NoError(t, err)
	port, err := strconv.Atoi(u.Port())
	require.NoError(t, err)
	logger, err := utils.NewZeroLogger(t.TempDir(), true)
	require.NoError(t, err)
	t.Cleanup(func() { _ = logger.Close() })
	nc := &springFakeNaming{instances: []model.Instance{{Ip: "127.0.0.1", Port: uint64(port), Enable: true, Healthy: true}}}
	c := NewSpringClient(nc, client.RemoteCallConfig{Timeout: 2 * time.Second, MaxRetries: 1}, logger, nil)
	t.Cleanup(c.Close)
	return c
}

func TestSpringAllEightHTTPHelpers(t *testing.T) {
	c := newSpringHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/focus/internal/follower-ids/42":
			assert.Equal(t, http.MethodGet, r.Method)
			assert.Equal(t, "10", r.URL.Query().Get("after_id"))
			assert.Equal(t, "5", r.URL.Query().Get("limit"))
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"ids":[11,12],"next_cursor":12,"has_more":true}}`))
		case "/articles/internal/list":
			assert.Equal(t, http.MethodGet, r.Method)
			assert.Equal(t, "2", r.URL.Query().Get("page"))
			assert.Equal(t, "10", r.URL.Query().Get("size"))
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"total":1,"list":[]}}`))
		case "/articles/internal/stats/batch":
			assert.Equal(t, http.MethodPost, r.Method)
			assertBatchBody(t, r, "ids", "author_ids", []any{float64(101)}, []any{float64(42)})
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"views":[{"id":101,"count":9}]}}`))
		case "/articles/internal/batch":
			assert.Equal(t, http.MethodPost, r.Method)
			assertBatchBody(t, r, "ids", "", []any{float64(101)}, nil)
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":[]}`))
		case "/users/internal/is-admin/7":
			assert.Equal(t, http.MethodGet, r.Method)
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":true}`))
		case "/users/internal/batch":
			assert.Equal(t, http.MethodPost, r.Method)
			assertBatchBody(t, r, "ids", "", []any{float64(7)}, nil)
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":[]}`))
		case "/category/internal/batch":
			assert.Equal(t, http.MethodPost, r.Method)
			assertBatchBody(t, r, "ids", "", []any{float64(3)}, nil)
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":[]}`))
		case "/category/internal/sub/batch":
			assert.Equal(t, http.MethodPost, r.Method)
			assertBatchBody(t, r, "ids", "", []any{float64(4)}, nil)
			_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":[]}`))
		default:
			w.WriteHeader(http.StatusNotFound)
		}
	})
	ctx := context.Background()

	res, err := c.getFollowerIDsHTTP(ctx, 42, 10, 5)
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)

	res, err = c.getPublishedArticlesHTTP(ctx, 2, 10)
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)

	res, err = c.getArticleStatsBatchHTTP(ctx, []int64{101}, []int64{42})
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)

	res, err = c.getArticlesByIDsHTTP(ctx, []int64{101})
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)

	res, err = c.isAdminUserHTTP(ctx, 7)
	require.NoError(t, err)
	assert.Equal(t, true, res.Data)

	res, err = c.getUsersByIDsHTTP(ctx, []int64{7})
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)

	res, err = c.getCategoriesByIDsHTTP(ctx, []int64{3})
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)

	res, err = c.getSubCategoriesByIDsHTTP(ctx, []int64{4})
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)
}

func assertBatchBody(t *testing.T, r *http.Request, firstKey, secondKey string, firstWant, secondWant []any) {
	t.Helper()
	var body map[string]any
	require.NoError(t, json.NewDecoder(r.Body).Decode(&body))
	assert.Equal(t, firstWant, body[firstKey])
	if secondKey != "" {
		assert.Equal(t, secondWant, body[secondKey])
	} else {
		assert.Len(t, body, 1)
	}
}

func TestSpringHTTPHelpersPropagateFailure(t *testing.T) {
	cases := []struct {
		name string
		call func(context.Context, *SpringClient) (client.Result, error)
	}{
		{"followerIDs", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.getFollowerIDsHTTP(ctx, 42, 10, 5)
		}},
		{"publishedArticles", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.getPublishedArticlesHTTP(ctx, 1, 10)
		}},
		{"articleStatsBatch", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.getArticleStatsBatchHTTP(ctx, []int64{101}, []int64{42})
		}},
		{"articlesByIDs", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.getArticlesByIDsHTTP(ctx, []int64{101})
		}},
		{"isAdminUser", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.isAdminUserHTTP(ctx, 7)
		}},
		{"usersByIDs", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.getUsersByIDsHTTP(ctx, []int64{7})
		}},
		{"categoriesByIDs", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.getCategoriesByIDsHTTP(ctx, []int64{3})
		}},
		{"subCategoriesByIDs", func(ctx context.Context, c *SpringClient) (client.Result, error) {
			return c.getSubCategoriesByIDsHTTP(ctx, []int64{4})
		}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			c := newSpringHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
				w.WriteHeader(http.StatusInternalServerError)
				_, _ = w.Write([]byte(`{"code":500,"msg":"fail","data":null}`))
			})
			_, err := tc.call(context.Background(), c)
			require.Error(t, err)
		})
	}
}
