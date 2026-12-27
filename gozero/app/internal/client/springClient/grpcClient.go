package springClient

import (
	"context"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/rpcclient"
	springarticlepb "app/internal/rpc/spring/articlepb"
	springcategorypb "app/internal/rpc/spring/categorypb"
	springfocuspb "app/internal/rpc/spring/focuspb"
	springuserpb "app/internal/rpc/spring/userpb"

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

// getFollowerIDsGRPC 通过 gRPC 游标分页获取作者粉丝用户 ID
func (c *SpringClient) getFollowerIDsGRPC(ctx context.Context, authorID int64, afterID uint64, limit int) (client.Result, error) {
	afterIDInt := int64(afterID)
	limitInt := int64(limit)
	return c.callSpringGRPC(ctx, springfocuspb.FocusInternalService_GetFollowerIds_FullMethodName, &springfocuspb.GetFollowerIdsRequest{
		UserId:  authorID,
		AfterId: &afterIDInt,
		Limit:   &limitInt,
	}, &springfocuspb.GetFollowerIdsResponse{})
}

// getPublishedArticlesGRPC 通过 gRPC 分页获取已发布文章列表
func (c *SpringClient) getPublishedArticlesGRPC(ctx context.Context, page, size int) (client.Result, error) {
	pageInt := int64(page)
	sizeInt := int64(size)
	return c.callSpringGRPC(ctx, springarticlepb.ArticleInternalService_GetPublishedArticles_FullMethodName, &springarticlepb.GetPublishedArticlesRequest{
		Page: &pageInt,
		Size: &sizeInt,
	}, &springarticlepb.GetPublishedArticlesResponse{})
}

// getArticleStatsBatchGRPC 通过 gRPC 批量获取文章统计数据
func (c *SpringClient) getArticleStatsBatchGRPC(ctx context.Context, articleIDs, authorIDs []int64) (client.Result, error) {
	return c.callSpringGRPC(ctx, springarticlepb.ArticleInternalService_GetArticleStatsBatch_FullMethodName, &springarticlepb.GetArticleStatsBatchRequest{
		Body: &springarticlepb.ArticleStatsBatchDTO{Ids: articleIDs, AuthorIds: authorIDs},
	}, &springarticlepb.GetArticleStatsBatchResponse{})
}

// getArticlesByIDsGRPC 通过 gRPC 批量查询文章
func (c *SpringClient) getArticlesByIDsGRPC(ctx context.Context, ids []int64) (client.Result, error) {
	return c.callSpringGRPC(ctx, springarticlepb.ArticleInternalService_GetArticlesByIds_FullMethodName, &springarticlepb.GetArticlesByIdsRequest{
		Body: &springarticlepb.BatchIdsDTO{Ids: ids},
	}, &springarticlepb.GetArticlesByIdsResponse{})
}

// isAdminUserGRPC 通过 gRPC 判断指定用户是否为管理员
func (c *SpringClient) isAdminUserGRPC(ctx context.Context, id int64) (client.Result, error) {
	return c.callSpringGRPC(ctx, springuserpb.UserInternalService_IsAdminUser_FullMethodName, &springuserpb.IsAdminUserRequest{
		Id: id,
	}, &springuserpb.IsAdminUserResponse{})
}

// getUsersByIDsGRPC 通过 gRPC 批量查询用户
func (c *SpringClient) getUsersByIDsGRPC(ctx context.Context, ids []int64) (client.Result, error) {
	return c.callSpringGRPC(ctx, springuserpb.UserInternalService_GetUsersByIds_FullMethodName, &springuserpb.GetUsersByIdsRequest{
		Body: &springuserpb.BatchIdsDTO{Ids: ids},
	}, &springuserpb.GetUsersByIdsResponse{})
}

// getCategoriesByIDsGRPC 通过 gRPC 批量查询分类
func (c *SpringClient) getCategoriesByIDsGRPC(ctx context.Context, ids []int64) (client.Result, error) {
	return c.callSpringGRPC(ctx, springcategorypb.CategoryInternalService_GetCategoriesByIds_FullMethodName, &springcategorypb.GetCategoriesByIdsRequest{
		Body: &springcategorypb.BatchIdsDTO{Ids: ids},
	}, &springcategorypb.GetCategoriesByIdsResponse{})
}

// getSubCategoriesByIDsGRPC 通过 gRPC 批量查询子分类
func (c *SpringClient) getSubCategoriesByIDsGRPC(ctx context.Context, ids []int64) (client.Result, error) {
	return c.callSpringGRPC(ctx, springcategorypb.CategoryInternalService_GetSubCategoriesByIds_FullMethodName, &springcategorypb.GetSubCategoriesByIdsRequest{
		Body: &springcategorypb.BatchIdsDTO{Ids: ids},
	}, &springcategorypb.GetSubCategoriesByIdsResponse{})
}
