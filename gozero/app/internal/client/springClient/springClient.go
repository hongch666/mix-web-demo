package springClient

import (
	"context"
	"strconv"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/rpcclient"
	"app/common/utils"
	springarticlepb "app/internal/rpc/spring/articlepb"
	springcategorypb "app/internal/rpc/spring/categorypb"
	springfocuspb "app/internal/rpc/spring/focuspb"
	springuserpb "app/internal/rpc/spring/userpb"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"google.golang.org/protobuf/proto"
)

// GRPCConfig Spring 客户端 gRPC 开关、超时与回退参数
type GRPCConfig struct {
	Enabled        bool
	FallbackHTTP   bool
	Timeout        time.Duration
	AccessLog      bool
	MaxMessageSize int
}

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

// ConfigureGRPC 配置 Spring 客户端的 gRPC 优先调用开关与回退参数，未调用时保持纯 HTTP
func (c *SpringClient) ConfigureGRPC(cfg GRPCConfig) {
	if c == nil {
		return
	}
	if c.rpcClient == nil {
		c.rpcClient = rpcclient.NewClient(rpcclient.Config{Discovery: c.namingClient, Logger: c.logger})
	}
	c.rpcClient.Configure(rpcclient.Config{
		Enabled:        cfg.Enabled,
		FallbackHTTP:   cfg.FallbackHTTP,
		Timeout:        cfg.Timeout,
		AccessLog:      cfg.AccessLog,
		MaxMessageSize: cfg.MaxMessageSize,
	})
}

// callSpringGRPC 调用指定 Spring 只读 RPC 并把强类型响应的 data 字段组装为与 HTTP 一致的 client.Result
func (c *SpringClient) callSpringGRPC(ctx context.Context, fullMethod string, req proto.Message, resp proto.Message) (client.Result, error) {
	if c.rpcClient == nil {
		return client.Result{}, rpcclient.ErrGRPCDisabled
	}
	if err := c.rpcClient.CallUnary(ctx, c.serviceName, fullMethod, req, resp, rpcclient.CallOptions{Idempotent: true}); err != nil {
		return client.Result{}, err
	}
	return client.Result{Code: constants.HttpOK, Msg: constants.RESULT_SUCCESS, Data: rpcclient.ProtoToMap(resp)["data"]}, nil
}

// GetFollowerIDs 游标分页获取指定作者的粉丝用户 ID
func (c *SpringClient) GetFollowerIDs(ctx context.Context, authorID int64, afterID uint64, limit int) (FollowerIDs, error) {
	afterIDInt := int64(afterID)
	limitInt := int64(limit)
	result, err := rpcclient.CallWithFallback(ctx, c.rpcClient, springfocuspb.FocusInternalService_GetFollowerIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/focus/internal/follower-ids/:user_id",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.callSpringGRPC(callCtx, springfocuspb.FocusInternalService_GetFollowerIds_FullMethodName, &springfocuspb.GetFollowerIdsRequest{
			UserId:  authorID,
			AfterId: &afterIDInt,
			Limit:   &limitInt,
		}, &springfocuspb.GetFollowerIdsResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/focus/internal/follower-ids/:user_id", client.RequestOptions{
			Method:     "GET",
			PathParams: map[string]string{"user_id": strconv.FormatInt(authorID, 10)},
			QueryParams: map[string][]string{
				"after_id": {strconv.FormatUint(afterID, 10)},
				"limit":    {strconv.Itoa(limit)},
			},
		})
	})
	if err != nil {
		return FollowerIDs{}, err
	}
	return parseData[FollowerIDs](result)
}

// GetPublishedArticles 分页获取已发布文章列表
func (c *SpringClient) GetPublishedArticles(ctx context.Context, page, size int) (client.Result, error) {
	pageInt := int64(page)
	sizeInt := int64(size)
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springarticlepb.ArticleInternalService_GetPublishedArticles_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/articles/internal/list",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.callSpringGRPC(callCtx, springarticlepb.ArticleInternalService_GetPublishedArticles_FullMethodName, &springarticlepb.GetPublishedArticlesRequest{
			Page: &pageInt,
			Size: &sizeInt,
		}, &springarticlepb.GetPublishedArticlesResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/articles/internal/list", client.RequestOptions{
			Method: "GET",
			QueryParams: map[string][]string{
				"page": {strconv.Itoa(page)},
				"size": {strconv.Itoa(size)},
			},
		})
	})
}

// FetchArticleStats 调用合并统计接口并解析为统计结果，本方法只负责协议与解析，缓存与合并由统计读取器负责
func (c *SpringClient) FetchArticleStats(ctx context.Context, articleIDs, authorIDs []int64) (ArticleStats, error) {
	result, err := rpcclient.CallWithFallback(ctx, c.rpcClient, springarticlepb.ArticleInternalService_GetArticleStatsBatch_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/articles/internal/stats/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.callSpringGRPC(callCtx, springarticlepb.ArticleInternalService_GetArticleStatsBatch_FullMethodName, &springarticlepb.GetArticleStatsBatchRequest{
			Body: &springarticlepb.ArticleStatsBatchDTO{Ids: articleIDs, AuthorIds: authorIDs},
		}, &springarticlepb.GetArticleStatsBatchResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/articles/internal/stats/batch", client.RequestOptions{
			Method:   "POST",
			BodyData: map[string]any{"ids": articleIDs, "author_ids": authorIDs},
		})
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
		return c.callSpringGRPC(callCtx, springarticlepb.ArticleInternalService_GetArticlesByIds_FullMethodName, &springarticlepb.GetArticlesByIdsRequest{
			Body: &springarticlepb.BatchIdsDTO{Ids: ids},
		}, &springarticlepb.GetArticlesByIdsResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/articles/internal/batch", client.RequestOptions{
			Method:   "POST",
			BodyData: map[string]any{"ids": ids},
		})
	})
}

// IsAdminUser 判断指定用户是否为管理员
func (c *SpringClient) IsAdminUser(ctx context.Context, id int64) (bool, error) {
	result, err := rpcclient.CallWithFallback(ctx, c.rpcClient, springuserpb.UserInternalService_IsAdminUser_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/users/internal/is-admin/:id",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.callSpringGRPC(callCtx, springuserpb.UserInternalService_IsAdminUser_FullMethodName, &springuserpb.IsAdminUserRequest{
			Id: id,
		}, &springuserpb.IsAdminUserResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/users/internal/is-admin/:id", client.RequestOptions{
			Method: "GET",
			PathParams: map[string]string{
				"id": strconv.FormatInt(id, 10),
			},
		})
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
		return c.callSpringGRPC(callCtx, springuserpb.UserInternalService_GetUsersByIds_FullMethodName, &springuserpb.GetUsersByIdsRequest{
			Body: &springuserpb.BatchIdsDTO{Ids: ids},
		}, &springuserpb.GetUsersByIdsResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/users/internal/batch", client.RequestOptions{
			Method:   "POST",
			BodyData: map[string]any{"ids": ids},
		})
	})
}

// GetCategoriesByIDs 批量查询分类
func (c *SpringClient) GetCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springcategorypb.CategoryInternalService_GetCategoriesByIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/category/internal/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.callSpringGRPC(callCtx, springcategorypb.CategoryInternalService_GetCategoriesByIds_FullMethodName, &springcategorypb.GetCategoriesByIdsRequest{
			Body: &springcategorypb.BatchIdsDTO{Ids: ids},
		}, &springcategorypb.GetCategoriesByIdsResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/category/internal/batch", client.RequestOptions{
			Method:   "POST",
			BodyData: map[string]any{"ids": ids},
		})
	})
}

// GetSubCategoriesByIDs 批量查询子分类
func (c *SpringClient) GetSubCategoriesByIDs(ctx context.Context, ids []int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, springcategorypb.CategoryInternalService_GetSubCategoriesByIds_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "POST",
		HTTPPath:   "/category/internal/sub/batch",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.callSpringGRPC(callCtx, springcategorypb.CategoryInternalService_GetSubCategoriesByIds_FullMethodName, &springcategorypb.GetSubCategoriesByIdsRequest{
			Body: &springcategorypb.BatchIdsDTO{Ids: ids},
		}, &springcategorypb.GetSubCategoriesByIdsResponse{})
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/category/internal/sub/batch", client.RequestOptions{
			Method:   "POST",
			BodyData: map[string]any{"ids": ids},
		})
	})
}
