// Code scaffolded by goctl. Safe to edit.

package svc

import (
	"context"

	"app/common/cache"
	"app/common/constants"
	"app/common/utils"
	"app/internal/config"
	"app/internal/hub"

	"github.com/robfig/cron/v3"
	"github.com/zeromicro/go-zero/core/logx"
)

// ServiceContext 聚合各业务边界的服务依赖，通过匿名嵌入保持原有字段访问方式不变
type ServiceContext struct {
	*RuntimeContext
	*InfrastructureContext
	*ModelContext
	*HubContext
	*ClientContext
	*LoggerContext
	*MiddlewareContext
}

// NewServiceContext 初始化日志与内部令牌工具，装配基础设施、模型、Hub 等各分域依赖并构造服务上下文
func NewServiceContext(c config.Config) *ServiceContext {
	serviceContext, cancel := context.WithCancel(context.Background())

	// 初始化日志
	zLogger, err := utils.NewZeroLogger(c.Logs.Path, c.Logs.TimestampEnabled())
	if err != nil {
		logx.Errorf(constants.ZERO_LOGGER_INIT_FAIL, err)
		panic(err)
	}

	tokenUtil, err := utils.NewInternalTokenUtil(c.InternalToken.Secret, c.InternalToken.Expiration)
	if err != nil {
		logx.Errorf(constants.INTERNAL_TOKEN_INIT_FAIL, err)
		panic(err)
	}

	searchConfigCacheTTL := cache.TTL{
		Local: constants.SEARCH_CONFIG_CACHE_LOCAL_TTL,
		Redis: constants.SEARCH_CONFIG_CACHE_REDIS_TTL,
	}
	searchResultCacheTTL := cache.TTL{
		Local: constants.SEARCH_RESULT_CACHE_LOCAL_TTL,
		Redis: constants.SEARCH_RESULT_CACHE_REDIS_TTL,
	}

	infrastructure := newInfrastructureContext(c, zLogger)
	// 装配后立即校验依赖清单：必需依赖缺失直接 panic，避免带病启动
	validateDependencies(infrastructure)
	clientCtx := newClientContext(infrastructure.NamingClient, c.RemoteCall, zLogger, tokenUtil, infrastructure.RedisClient, searchConfigCacheTTL, c.Grpc.Client)
	models := newModelContext(c, infrastructure, clientCtx, zLogger, searchResultCacheTTL)

	serviceCtx := &ServiceContext{
		RuntimeContext:        newRuntimeContext(serviceContext, cancel, c, zLogger),
		InfrastructureContext: infrastructure,
		ModelContext:          models,
		HubContext:            newHubContext(zLogger),
		ClientContext:         clientCtx,
		LoggerContext:         newLoggerContext(zLogger),
		MiddlewareContext:     newMiddlewareContext(zLogger, clientCtx.SpringClient, tokenUtil),
	}
	if infrastructure.MySQLConn != nil {
		audit := hub.NewAuditWriter(infrastructure.MySQLConn, zLogger, c.Port, c.Realtime.InstanceID)
		serviceCtx.HubContext.RealtimeAudit = audit
		serviceCtx.WSHub.ConfigureAudit(audit)
		serviceCtx.SSEHub.ConfigureAudit(audit)
	}
	// 实时通信组件先于业务回调装配，确保发送服务使用同一条跨实例消息总线
	// 聊天业务回调由启动层调用 logic/chat.ConfigureRealtime 装配，避免 svc 反向依赖 logic 包
	setupRealtime(serviceContext, serviceCtx.HubContext, infrastructure.RedisClient, zLogger)

	return serviceCtx
}

// RegisterTaskScheduler 注册定时任务调度器，装配在启动层完成，生命周期统一由 Close 释放
// task 包依赖 svc，不能由 svc 反向 import，因此创建仍在 boot 层，但不再从包外直接写字段
func (sc *ServiceContext) RegisterTaskScheduler(scheduler *cron.Cron) {
	if sc == nil || sc.RuntimeContext == nil {
		return
	}
	sc.RuntimeContext.TaskScheduler = scheduler
}

// Close 释放 ServiceContext 持有的所有资源
func (sc *ServiceContext) Close() {
	if sc == nil {
		return
	}
	if sc.RuntimeContext != nil && sc.RuntimeContext.TaskScheduler != nil {
		sc.RuntimeContext.TaskScheduler.Stop()
	}
	if sc.RuntimeContext != nil && sc.RuntimeContext.GRPCServer != nil {
		sc.RuntimeContext.GRPCServer.Close()
		sc.RuntimeContext.GRPCServer = nil
	}
	if sc.HubContext != nil {
		if sc.WSHub != nil {
			sc.WSHub.CloseAll(constants.CloseReasonServerShutdown)
		}
		if sc.SSEHub != nil {
			sc.SSEHub.CloseAll()
		}
	}
	if sc.RuntimeContext != nil && sc.Cancel != nil {
		sc.Cancel()
	}
	// 先等待手动后台任务 drain 完成再释放 DB、Redis、MQ 等基础设施连接，避免在途任务写入已关闭连接
	if sc.RuntimeContext != nil && sc.RuntimeContext.ManualTaskExecutor != nil {
		sc.RuntimeContext.ManualTaskExecutor.Drain(constants.MANUAL_TASK_DRAIN_TIMEOUT)
	}
	if sc.HubContext != nil && sc.HubContext.RealtimeBus != nil {
		sc.HubContext.RealtimeBus.Close()
	}
	if sc.ClientContext != nil {
		sc.ClientContext.Close()
	}
	if sc.HubContext != nil && sc.RealtimeAudit != nil {
		sc.RealtimeAudit.Close()
	}
	if sc.InfrastructureContext != nil {
		sc.InfrastructureContext.Close()
	}
	if sc.LoggerContext != nil {
		sc.LoggerContext.Close()
	}
}
