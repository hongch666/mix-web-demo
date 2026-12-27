package nestjsClient

import (
	"context"
	"strconv"

	"app/common/client"
)

// getSearchHistoryHTTP 通过原 HTTP 内部接口获取用户搜索历史作为兜底路径
func (c *NestjsClient) getSearchHistoryHTTP(ctx context.Context, userID int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/article-logs/internal/search-history/:user_id", client.RequestOptions{
		Method: "GET",
		PathParams: map[string]string{
			"user_id": strconv.FormatInt(userID, 10),
		},
	})
}
