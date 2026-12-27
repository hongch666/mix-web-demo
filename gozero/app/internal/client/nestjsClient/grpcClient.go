package nestjsClient

import (
	"context"
	"strconv"
	"time"

	"app/common/client"
	"app/common/constants"
	"app/common/rpcclient"
	"app/internal/rpc/nestjs/logpb"
)

// GRPCConfig NestJS 客户端 gRPC 开关、超时与回退参数
type GRPCConfig struct {
	Enabled        bool
	FallbackHTTP   bool
	Timeout        time.Duration
	AccessLog      bool
	MaxMessageSize int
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
