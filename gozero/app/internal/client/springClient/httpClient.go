package springClient

import (
	"context"
	"strconv"

	"app/common/client"
)

// getFollowerIDsHTTP 通过原 HTTP 内部接口游标分页获取作者粉丝用户 ID 作为兜底路径
func (c *SpringClient) getFollowerIDsHTTP(ctx context.Context, authorID int64, afterID uint64, limit int) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/focus/internal/follower-ids/:user_id", client.RequestOptions{
		Method:     "GET",
		PathParams: map[string]string{"user_id": strconv.FormatInt(authorID, 10)},
		QueryParams: map[string][]string{
			"after_id": {strconv.FormatUint(afterID, 10)},
			"limit":    {strconv.Itoa(limit)},
		},
	})
}

// getPublishedArticlesHTTP 通过原 HTTP 内部接口分页获取已发布文章列表作为兜底路径
func (c *SpringClient) getPublishedArticlesHTTP(ctx context.Context, page, size int) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/articles/internal/list", client.RequestOptions{
		Method: "GET",
		QueryParams: map[string][]string{
			"page": {strconv.Itoa(page)},
			"size": {strconv.Itoa(size)},
		},
	})
}

// getArticleStatsBatchHTTP 通过原 HTTP 内部接口批量获取文章统计数据作为兜底路径
func (c *SpringClient) getArticleStatsBatchHTTP(ctx context.Context, articleIDs, authorIDs []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/articles/internal/stats/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": articleIDs, "author_ids": authorIDs},
	})
}

// getArticlesByIDsHTTP 通过原 HTTP 内部接口批量查询文章作为兜底路径
func (c *SpringClient) getArticlesByIDsHTTP(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/articles/internal/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}

// isAdminUserHTTP 通过原 HTTP 内部接口判断指定用户是否为管理员作为兜底路径
func (c *SpringClient) isAdminUserHTTP(ctx context.Context, id int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/users/internal/is-admin/:id", client.RequestOptions{
		Method: "GET",
		PathParams: map[string]string{
			"id": strconv.FormatInt(id, 10),
		},
	})
}

// getUsersByIDsHTTP 通过原 HTTP 内部接口批量查询用户作为兜底路径
func (c *SpringClient) getUsersByIDsHTTP(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/users/internal/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}

// getCategoriesByIDsHTTP 通过原 HTTP 内部接口批量查询分类作为兜底路径
func (c *SpringClient) getCategoriesByIDsHTTP(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/category/internal/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}

// getSubCategoriesByIDsHTTP 通过原 HTTP 内部接口批量查询子分类作为兜底路径
func (c *SpringClient) getSubCategoriesByIDsHTTP(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/category/internal/sub/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}
