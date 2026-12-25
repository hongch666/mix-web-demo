package nestjsClient

import (
	"context"
	"strconv"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/rpcclient"
	"app/common/utils"
	"app/internal/rpc/nestjs/logpb"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
)

// GRPCConfig NestJS 客户端 gRPC 开关、超时与回退参数
type GRPCConfig struct {
	Enabled        bool
	FallbackHTTP   bool
	Timeout        time.Duration
	AccessLog      bool
	MaxMessageSize int
}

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

// ConfigureGRPC 配置 NestJS 客户端的 gRPC 优先调用开关与回退参数，未调用时保持纯 HTTP
func (c *NestjsClient) ConfigureGRPC(cfg GRPCConfig) {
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

// GetSearchHistory 调用 NestJS 内部接口获取用户搜索历史，返回完整响应结果
func (c *NestjsClient) GetSearchHistory(ctx context.Context, userID int64) (client.Result, error) {
	return rpcclient.CallWithFallback(ctx, c.rpcClient, logpb.LogInternalService_GetSearchHistory_FullMethodName, rpcclient.CallOptions{
		Idempotent: true,
		HTTPMethod: "GET",
		HTTPPath:   "/article-logs/internal/search-history/:user_id",
	}, func(callCtx context.Context) (client.Result, error) {
		return c.getSearchHistoryGRPC(callCtx, userID)
	}, func(callCtx context.Context) (client.Result, error) {
		return c.serviceDisc.CallService(callCtx, c.serviceName, "/article-logs/internal/search-history/:user_id", client.RequestOptions{
			Method: "GET",
			PathParams: map[string]string{
				"user_id": strconv.FormatInt(userID, 10),
			},
		})
	})
}

// getSearchHistoryGRPC 通过强类型 gRPC 请求拉取搜索历史并组装为与 HTTP 一致的 client.Result
func (c *NestjsClient) getSearchHistoryGRPC(ctx context.Context, userID int64) (client.Result, error) {
	var resp logpb.GetSearchHistoryResponse
	err := c.rpcClient.CallUnary(ctx, c.serviceName, logpb.LogInternalService_GetSearchHistory_FullMethodName, &logpb.GetSearchHistoryRequest{
		UserId: strconv.FormatInt(userID, 10),
	}, &resp, rpcclient.CallOptions{Idempotent: true})
	if err != nil {
		return client.Result{}, err
	}
	return client.Result{Code: constants.HttpOK, Msg: constants.RESULT_SUCCESS, Data: rpcclient.ProtoToMap(&resp)["data"]}, nil
}
