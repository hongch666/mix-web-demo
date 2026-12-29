package svc

import (
	"context"
	"time"

	"app/common/auth"
	"app/common/cache"
	"app/common/client"
	"app/common/constants"
	"app/common/redis"
	"app/common/utils"
	"app/internal/client/fastapiClient"
	"app/internal/client/nestjsClient"
	"app/internal/client/springClient"
	"app/internal/config"
	"app/internal/hub"
	"app/internal/middleware"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	goredis "github.com/redis/go-redis/v9"
	"github.com/zeromicro/go-zero/core/logx"
)

// 创建 HubContext 实例，初始化各业务 Hub 依赖
func newHubContext(zLogger *utils.ZeroLogger) *HubContext {
	sseHub := hub.NewSSEHub(zLogger)

	return &HubContext{
		WSHub:  hub.NewWSHub(zLogger),
		SSEHub: sseHub,
	}
}

// 创建 ClientContext 实例，初始化各业务客户端依赖，redisClient 供客户端侧多级缓存使用
func newClientContext(
	namingClient naming_client.INamingClient,
	remoteCallConfig config.RemoteCallConfig,
	zLogger *utils.ZeroLogger,
	tokenUtil *utils.InternalTokenUtil,
	redisClient *goredis.Client,
	searchConfigCacheTTL cache.TTL,
	grpcConfigs ...config.GrpcClientConfig,
) *ClientContext {
	remoteCallCfg := client.RemoteCallConfig{
		Timeout:        time.Duration(remoteCallConfig.Timeout) * time.Millisecond,
		MaxRetries:     remoteCallConfig.MaxRetries,
		InitialBackoff: time.Duration(remoteCallConfig.InitialBackoff) * time.Millisecond,
		MaxBackoff:     time.Duration(remoteCallConfig.MaxBackoff) * time.Millisecond,
	}
	fc := fastapiClient.NewFastapiClient(namingClient, remoteCallCfg, zLogger, tokenUtil, redisClient, searchConfigCacheTTL)
	nc := nestjsClient.NewNestjsClient(namingClient, remoteCallCfg, zLogger, tokenUtil)
	sc := springClient.NewSpringClient(namingClient, remoteCallCfg, zLogger, tokenUtil)
	if len(grpcConfigs) > 0 {
		gc := grpcConfigs[0]
		timeout := time.Duration(gc.Timeout) * time.Millisecond
		fc.ConfigureGRPC(fastapiClient.GRPCConfig{
			Enabled:        gc.Enabled,
			FallbackHTTP:   gc.FallbackHTTP,
			Timeout:        timeout,
			AccessLog:      gc.AccessLog,
			MaxMessageSize: gc.MaxMessageSize,
		})
		nc.ConfigureGRPC(nestjsClient.GRPCConfig{
			Enabled:        gc.Enabled,
			FallbackHTTP:   gc.FallbackHTTP,
			Timeout:        timeout,
			AccessLog:      gc.AccessLog,
			MaxMessageSize: gc.MaxMessageSize,
		})
		sc.ConfigureGRPC(springClient.GRPCConfig{
			Enabled:        gc.Enabled,
			FallbackHTTP:   gc.FallbackHTTP,
			Timeout:        timeout,
			AccessLog:      gc.AccessLog,
			MaxMessageSize: gc.MaxMessageSize,
		})
	}
	return &ClientContext{
		FastapiClient: fc,
		NestjsClient:  nc,
		SpringClient:  sc,
	}
}

// newRuntimeContext 创建运行时上下文并装配有界并发的手动任务执行器
func newRuntimeContext(ctx context.Context, cancel context.CancelFunc, cfg config.Config, logger *utils.ZeroLogger) *RuntimeContext {
	return &RuntimeContext{
		Context:            ctx,
		Cancel:             cancel,
		Config:             cfg,
		ManualTaskExecutor: utils.NewManualTaskExecutor(logger, constants.MANUAL_TASK_MAX_CONCURRENT),
	}
}

// 创建 MiddlewareContext 实例，初始化服务级中间件依赖
func newMiddlewareContext(
	zLogger *utils.ZeroLogger,
	adminChecker auth.AdminChecker,
	tokenUtil *utils.InternalTokenUtil,
) *MiddlewareContext {
	return &MiddlewareContext{
		UserContextMiddleware:     middleware.NewUserContextMiddleware().Handle,
		AllowSelfMiddleware:       middleware.NewAllowSelfMiddleware(adminChecker, zLogger).Handle,
		RequireAdminMiddleware:    middleware.NewRequireAdminMiddleware(adminChecker, zLogger).Handle,
		RecoveryMiddleware:        middleware.NewRecoveryMiddleware(zLogger).Handle,
		InternalServiceMiddleware: middleware.NewInternalServiceMiddleware(zLogger, tokenUtil).Handle,
	}
}

// 创建 LoggerContext 实例，初始化服务级日志依赖
func newLoggerContext(zLogger *utils.ZeroLogger) *LoggerContext {
	return &LoggerContext{Logger: zLogger}
}

// resourceCloser 持有连接资源、需要随服务生命周期释放的客户端
type resourceCloser interface {
	Close()
}

// closeIfNeeded 对实现了 resourceCloser 的契约接口执行释放，mock 未实现时跳过
func closeIfNeeded(c any) {
	if closer, ok := c.(resourceCloser); ok {
		closer.Close()
	}
}

// Close 释放三个远程客户端持有的连接池，三个字段均为业务契约接口（测试用 mock 实现），生命周期方法不并入接口，故统一按需断言
func (cc *ClientContext) Close() {
	if cc == nil {
		return
	}

	closeIfNeeded(cc.FastapiClient)
	closeIfNeeded(cc.NestjsClient)
	closeIfNeeded(cc.SpringClient)
}

// Close 关闭日志文件句柄
func (lc *LoggerContext) Close() {
	if lc == nil || lc.Logger == nil {
		return
	}
	if err := lc.Logger.Close(); err != nil {
		logx.Errorf(constants.LOGGER_CLOSE_FILE_ERROR, err)
	}
}

// 组装实时通信组件并挂载到 HubContext 分域（RealtimeBus/RealtimeDispatcher 属实时通信域）
func setupRealtime(
	serviceCtx context.Context,
	hubCtx *HubContext,
	redisClient *goredis.Client,
	zLogger *utils.ZeroLogger,
) {
	hubCtx.RealtimeDispatcher = hub.NewChatRealtimeDispatcher(
		hubCtx.WSHub,
		hubCtx.SSEHub,
		zLogger,
	)

	if redisClient != nil {
		hubCtx.RealtimeBus = redis.NewPubSub(redisClient, zLogger, constants.REALTIME_CHAT_CHANNEL)
		// 订阅回调只接收消息体，这里补上服务上下文，让分发日志带上链路
		hubCtx.RealtimeBus.Start(serviceCtx, func(payload []byte) {
			hubCtx.RealtimeDispatcher.Handle(serviceCtx, payload)
		})
	}
}
