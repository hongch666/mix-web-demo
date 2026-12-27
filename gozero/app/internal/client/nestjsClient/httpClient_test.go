package nestjsClient

import (
	"context"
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

func newNestjsHTTPTestClient(t *testing.T, handler http.HandlerFunc) *NestjsClient {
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
	nc := &nestFakeNaming{instances: []model.Instance{{Ip: "127.0.0.1", Port: uint64(port), Enable: true, Healthy: true}}}
	c := NewNestjsClient(nc, client.RemoteCallConfig{Timeout: 2 * time.Second, MaxRetries: 1}, logger, nil)
	t.Cleanup(c.Close)
	return c
}

func TestGetSearchHistoryHTTPSuccess(t *testing.T) {
	c := newNestjsHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		assert.Equal(t, http.MethodGet, r.Method)
		assert.Equal(t, "/article-logs/internal/search-history/9", r.URL.Path)
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"code":200,"msg":"success","data":{"keywords":["http词","搜索"]}}`))
	})

	res, err := c.GetSearchHistory(context.Background(), 9)
	require.NoError(t, err)
	assert.Equal(t, constants.HttpOK, res.Code)
	keywords, err := ParseSearchHistoryResult(res.Data)
	require.NoError(t, err)
	assert.Equal(t, []string{"http词", "搜索"}, keywords)
}

func TestGetSearchHistoryHTTPFailure(t *testing.T) {
	c := newNestjsHTTPTestClient(t, func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = w.Write([]byte(`{"code":500,"msg":"fail","data":null}`))
	})

	_, err := c.getSearchHistoryHTTP(context.Background(), 9)
	require.Error(t, err)
	_, err = c.GetSearchHistory(context.Background(), 9)
	require.Error(t, err)
}
