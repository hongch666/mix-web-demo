package springClient

import (
	"context"

	"app/common/client"
	"app/common/constants"
	"app/common/rpcclient"
	"app/common/utils"
	springarticlepb "app/internal/rpc/spring/articlepb"
	springcategorypb "app/internal/rpc/spring/categorypb"
	springfocuspb "app/internal/rpc/spring/focuspb"
	springuserpb "app/internal/rpc/spring/userpb"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
)

// SpringClient Spring Boot 服务客户端，提供 MySQL 数据查询能力
type SpringClient struct {
	serviceName  string
	namingClient naming_client.INamingClient
	serviceDisc  *client.ServiceDiscovery
	logger       *utils.ZeroLogger
	rpcClient    *rpcclient.Client
}

// NewSpringClient 创建 Spring 客户端
func NewSpringClient(
	nc naming_client.INamingClient,
	remoteCallConfig client.RemoteCallConfig,
	logger *utils.ZeroLogger,
	tokenUtil *utils.InternalTokenUtil,
) *SpringClient {
	var tokenGen rpcclient.TokenGenerator
	if tokenUtil != nil {
		tokenGen = tokenUtil.GenerateInternalToken
	}
	return &SpringClient{
		serviceName:  constants.SpringServiceName,
		namingClient: nc,
		serviceDisc:  client.NewServiceDiscovery(nc, remoteCallConfig, logger, tokenUtil),
		logger:       logger,
		rpcClient: rpcclient.NewClient(rpcclient.Config{
			Timeout:           remoteCallConfig.Timeout,
			HTTPTimeout:       remoteCallConfig.Timeout,
			ServiceName:       constants.InternalTokenServiceName,
			TargetServiceName: constants.SpringServiceName,
			Discovery:         nc,
			Logger:            logger,
			TokenGenerator:    tokenGen,
		}),
	}
}

// Close 释放客户端持有的 HTTP 与 gRPC 远程调用连接
func (c *SpringClient) Close() {
	if c == nil {
		return
	}

	c.serviceDisc.Close()
	if c.rpcClient != nil {
		c.rpcClient.Close()
	}
}

// GetFollowerIDs 游标分页获取指定作者的粉丝用户 ID
func (c *SpringClient) GetFollowerIDs(ctx context.Context, authorID int64, afterID uint64, limit int) (FollowerIDs, error) {
	result, err := rpcclient.CallWithFallback(ctx, c.rpcClient, springfocuspb.FocusInternalService_GetFollowerIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/focus/internal/follower-ids/:user_id",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getFollowerIDsGRPC(callCtx, authorID, afterID, limit)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getFollowerIDsHTTP(callCtx, authorID, afterID, limit)
	})
	if err != nil {
		return FollowerIDs{}, err
	}
	return parseData[FollowerIDs](result)
}

// GetPublishedArticles 分页获取已发布文章列表
func (c *SpringClient) GetPublishedArticles(ctx context.Context, page, size int) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springarticlepb.ArticleInternalService_GetPublishedArticles_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/articles/internal/list",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getPublishedArticlesGRPC(callCtx, page, size)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getPublishedArticlesHTTP(callCtx, page, size)
	})
}

// FetchArticleStats 调用合并统计接口并解析为统计结果，本方法只负责协议与解析，缓存与合并由统计读取器负责
func (c *SpringClient) FetchArticleStats(ctx context.Context, articleIDs, authorIDs []int64) (ArticleStats, error) {
	result, err := rpcclient.CallWithFallback(ctx, c.rpcClient, springarticlepb.ArticleInternalService_GetArticleStatsBatch_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/articles/internal/stats/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getArticleStatsBatchGRPC(callCtx, articleIDs, authorIDs)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getArticleStatsBatchHTTP(callCtx, articleIDs, authorIDs)
	})
	if err != nil {
		return ArticleStats{}, err
	}
	return ParseArticleStats(result)
}

// GetArticlesByIDs 批量查询文章
func (c *SpringClient) GetArticlesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springarticlepb.ArticleInternalService_GetArticlesByIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/articles/internal/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getArticlesByIDsGRPC(callCtx, ids)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getArticlesByIDsHTTP(callCtx, ids)
	})
}

// IsAdminUser 判断指定用户是否为管理员
func (c *SpringClient) IsAdminUser(ctx context.Context, id int64) (bool, error) {
	result, err := rpcclient.CallWithFallback(ctx, c.rpcClient, springuserpb.UserInternalService_IsAdminUser_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/users/internal/is-admin/:id",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.isAdminUserGRPC(callCtx, id)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.isAdminUserHTTP(callCtx, id)
	})
	if err != nil {
		return false, err
	}
	return parseData[bool](result)
}

// GetUsersByIDs 批量查询用户
func (c *SpringClient) GetUsersByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springuserpb.UserInternalService_GetUsersByIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/users/internal/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getUsersByIDsGRPC(callCtx, ids)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getUsersByIDsHTTP(callCtx, ids)
	})
}

// GetCategoriesByIDs 批量查询分类
func (c *SpringClient) GetCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springcategorypb.CategoryInternalService_GetCategoriesByIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/category/internal/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getCategoriesByIDsGRPC(callCtx, ids)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getCategoriesByIDsHTTP(callCtx, ids)
	})
}

// GetSubCategoriesByIDs 批量查询子分类
func (c *SpringClient) GetSubCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springcategorypb.CategoryInternalService_GetSubCategoriesByIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/category/internal/sub/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getSubCategoriesByIDsGRPC(callCtx, ids)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getSubCategoriesByIDsHTTP(callCtx, ids)
	})
}
