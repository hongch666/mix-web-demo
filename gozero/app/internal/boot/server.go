package boot

import (
	"context"
	"fmt"
	"net"
	"strconv"

	"app/common/constants"
	"app/common/metrics"
	"app/common/redis"
	"app/common/validation"
	"app/internal/config"
	"app/internal/handler"
	"app/internal/rpc"
	"app/internal/svc"
	"app/internal/task"

	"github.com/zeromicro/go-zero/core/logx"
	"github.com/zeromicro/go-zero/rest"
)

// CreateServer 创建并初始化 REST 服务器
func CreateServer(c config.Config, ctx *svc.ServiceContext) *rest.Server {
	// 初始化日志配置
	if err := logx.SetUp(logx.LogConf{Mode: "console"}); err != nil {
		logx.Errorf(constants.GOZERO_LOG_SETUP_FAIL, err)
	}

	// 注册请求参数校验器，缺失会让 httpx.Parse 静默跳过全部校验
	if err := validation.InitValidator(); err != nil {
		panic(fmt.Sprintf(constants.VALIDATOR_INIT_FAIL, err))
	}

	// 创建 REST 服务器实例
	server := rest.MustNewServer(c.RestConf)

	// 初始化 Prometheus 监控指标
	metrics.Init()

	// 优先注册 Swagger 路由（在业务处理器之前）
	registerSwaggerRoute(server)

	// 注册所有业务处理器
	handler.RegisterHandlers(server, ctx)
	if c.Graphql.Enabled {
		registerGraphqlRoute(server, c, ctx)
	}

	// 按开关注册定时任务调度器，生命周期随 ServiceContext 管理
	registerTaskScheduler(c, ctx)

	// 输出启动信息（复用 ServiceContext 的日志实例，避免额外创建独立日志文件句柄）
	PrintStartupInfo(c, ctx.Logger)

	return server
}

// registerTaskScheduler 按开关注册本地定时任务调度器，开关关闭时不注册本地任务，改由外部调度器（DolphinScheduler）触发 /task/* 接口
func registerTaskScheduler(c config.Config, ctx *svc.ServiceContext) {
	if !c.Task.Enabled {
		if ctx.Logger != nil {
			ctx.Logger.Info(constants.TASK_SCHEDULER_DISABLED_MESSAGE)
		}
		return
	}
	ctx.RegisterTaskScheduler(task.NewTaskScheduler(ctx, redis.NewDistributedLock))
}

// startGRPCServer 启动 gRPC 服务端并在端口绑定成功后向 Nacos 补写 grpc_port 元数据，失败降级为纯 HTTP
func startGRPCServer(c config.Config, ctx *svc.ServiceContext) {
	if ctx == nil || ctx.RuntimeContext == nil {
		return
	}
	baseCtx := ctx.Context
	if baseCtx == nil {
		baseCtx = context.Background()
	}
	logger := ctx.Logger

	port := c.Grpc.Server.Port
	if port <= 0 {
		port = constants.GRPCDefaultServerPort
	}
	serviceName := c.Nacos.ServiceName
	if serviceName == "" {
		serviceName = constants.InternalTokenServiceName
	}

	if !c.Grpc.Server.Enabled {
		if logger != nil {
			logger.WithContext(baseCtx).Infof(constants.GRPCServerDisabledLog, serviceName)
		}
		return
	}

	srv := rpc.NewServer(ctx, c, logger)
	if err := srv.Start(); err != nil {
		if logger != nil {
			logger.WithContext(baseCtx).Errorf(constants.GRPCServerStartFailLog, serviceName, net.JoinHostPort("0.0.0.0", strconv.Itoa(port)), err, err)
		}
		srv.Close()
		return
	}

	ctx.RuntimeContext.GRPCServer = srv
	if ctx.InfrastructureContext != nil {
		ctx.InfrastructureContext.MergeNacosGRPCMetadata(srv.Port(), logger)
	}
}
