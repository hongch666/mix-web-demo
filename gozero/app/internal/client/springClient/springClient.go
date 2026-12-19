package springClient

import (
	"context"
	"strconv"

	"app/common/client"
	"app/common/constants"
	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
)

// SpringClient Spring Boot 服务客户端，提供 MySQL 数据查询能力
type SpringClient struct {
	serviceName  string
	namingClient naming_client.INamingClient
	serviceDisc  *client.ServiceDiscovery
}

// GetFollowerIDs 游标分页获取指定作者的粉丝用户 ID
func (c *SpringClient) GetFollowerIDs(ctx context.Context, authorID int64, afterID uint64, limit int) (FollowerIDs, error) {
	result, err := c.serviceDisc.CallService(ctx, c.serviceName, "/focus/internal/follower-ids/:user_id", client.RequestOptions{
		Method:     "GET",
		PathParams: map[string]string{"user_id": strconv.FormatInt(authorID, 10)},
		QueryParams: map[string][]string{
			"after_id": {strconv.FormatUint(afterID, 10)},
			"limit":    {strconv.Itoa(limit)},
		},
	})
	if err != nil {
		return FollowerIDs{}, err
	}
	return parseData[FollowerIDs](result)
}

// NewSpringClient 创建 Spring 客户端
func NewSpringClient(
	nc naming_client.INamingClient,
	remoteCallConfig client.RemoteCallConfig,
	logger *utils.ZeroLogger,
	tokenUtil *utils.InternalTokenUtil,
) *SpringClient {
	return &SpringClient{
		serviceName:  constants.SpringServiceName,
		namingClient: nc,
		serviceDisc:  client.NewServiceDiscovery(nc, remoteCallConfig, logger, tokenUtil),
	}
}

// Close 释放客户端持有的远程调用连接
func (c *SpringClient) Close() {
	if c == nil {
		return
	}

	c.serviceDisc.Close()
}

// GetPublishedArticles 分页获取已发布文章列表
func (c *SpringClient) GetPublishedArticles(ctx context.Context, page, size int) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/articles/internal/list", client.RequestOptions{
		Method: "GET",
		QueryParams: map[string][]string{
			"page": {strconv.Itoa(page)},
			"size": {strconv.Itoa(size)},
		},
	})
}

// FetchArticleStats 调用合并统计接口并解析为统计结果，本方法只负责协议与解析，缓存与合并由统计读取器负责
func (c *SpringClient) FetchArticleStats(ctx context.Context, articleIDs, authorIDs []int64) (ArticleStats, error) {
	result, err := c.serviceDisc.CallService(ctx, c.serviceName, "/articles/internal/stats/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": articleIDs, "author_ids": authorIDs},
	})
	if err != nil {
		return ArticleStats{}, err
	}
	return ParseArticleStats(result)
}

// GetArticlesByIDs 批量查询文章
func (c *SpringClient) GetArticlesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/articles/internal/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}

// IsAdminUser 判断指定用户是否为管理员
func (c *SpringClient) IsAdminUser(ctx context.Context, id int64) (bool, error) {
	result, err := c.serviceDisc.CallService(ctx, c.serviceName, "/users/internal/is-admin/:id", client.RequestOptions{
		Method: "GET",
		PathParams: map[string]string{
			"id": strconv.FormatInt(id, 10),
		},
	})
	if err != nil {
		return false, err
	}
	return parseData[bool](result)
}

// GetUsersByIDs 批量查询用户
func (c *SpringClient) GetUsersByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/users/internal/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}

// GetCategoriesByIDs 批量查询分类
func (c *SpringClient) GetCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/category/internal/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}

// GetSubCategoriesByIDs 批量查询子分类
func (c *SpringClient) GetSubCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return c.serviceDisc.CallService(ctx, c.serviceName, "/category/internal/sub/batch", client.RequestOptions{
		Method:   "POST",
		BodyData: map[string]any{"ids": ids},
	})
}
