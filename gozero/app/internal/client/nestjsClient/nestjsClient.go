package nestjsClient

import (
	"context"

	"app/common/client"
	"app/common/constants"
	"app/common/rpcclient"
	"app/common/utils"
	"app/internal/rpc/nestjs/logpb"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
)

// NestjsClient NestJS 服务客户端，提供搜索历史等内部数据查询能力
type NestjsClient struct {
	serviceName  string
	namingClient naming_client.INamingClient
	serviceDisc  *client.ServiceDiscovery
	logger       *utils.ZeroLogger
	rpcClient    *rpcclient.Client
}

// NewNestjsClient 创建 NestJS 客户端
func NewNestjsClient(
	nc naming_client.INamingClient,
	remoteCallConfig client.RemoteCallConfig,
	logger *utils.ZeroLogger,
	tokenUtil *utils.InternalTokenUtil,
) *NestjsClient {
	var tokenGen rpcclient.TokenGenerator
	if tokenUtil != nil {
		tokenGen = tokenUtil.GenerateInternalToken
	}
	return &NestjsClient{
		serviceName:  constants.NestjsServiceName,
		namingClient: nc,
		serviceDisc:  client.NewServiceDiscovery(nc, remoteCallConfig, logger, tokenUtil),
		logger:       logger,
		rpcClient: rpcclient.NewClient(rpcclient.Config{
			Timeout:           remoteCallConfig.Timeout,
			HTTPTimeout:       remoteCallConfig.Timeout,
			ServiceName:       constants.InternalTokenServiceName,
			TargetServiceName: constants.NestjsServiceName,
			Discovery:         nc,
			Logger:            logger,
			TokenGenerator:    tokenGen,
		}),
	}
}

// Close 释放客户端持有的 HTTP 与 gRPC 远程调用连接
func (c *NestjsClient) Close() {
	if c == nil {
		return
	}

	c.serviceDisc.Close()
	if c.rpcClient != nil {
		c.rpcClient.Close()
	}
}

// GetSearchHistory 调用 NestJS 内部接口获取用户搜索历史，返回完整响应结果
func (c *NestjsClient) GetSearchHistory(ctx context.Context, userID int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, logpb.LogInternalService_GetSearchHistory_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/article-logs/internal/search-history/:user_id",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getSearchHistoryGRPC(callCtx, userID)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getSearchHistoryHTTP(callCtx, userID)
	})
}
