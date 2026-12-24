package boot

import (
	"flag"

	"app/common/constants"
	"app/internal/logic/chat"
	internalmq "app/internal/mq"
	"app/internal/svc"

	"github.com/zeromicro/go-zero/core/trace"
)

const (
	// 默认配置文件路径
	DefaultConfigFile = "etc/application.yaml"
)

// GetConfigFilePath 获取配置文件路径（支持通过 -f 参数指定）
func GetConfigFilePath() string {
	var configFile string
	flag.StringVar(&configFile, "f", DefaultConfigFile, constants.CONFIG_DESCRIPTION)
	flag.Parse()

	if configFile == "" {
		configFile = DefaultConfigFile
	}
	return configFile
}

// Run 启动应用服务，这是应用程序的主启动函数，可从 main 函数中调用
func Run(configFile string) error {
	// 加载配置
	cfg := LoadConfig(configFile)

	// 在 ServiceContext 与 gRPC 组件创建前幂等初始化 OTel 全局 TracerProvider 与 exporter
	trace.StartAgent(cfg.Telemetry)

	// 创建服务上下文
	ctx := svc.NewServiceContext(cfg)
	startGRPCServer(cfg, ctx)
	chat.ConfigureRealtime(ctx)
	internalmq.StartNotificationConsumer(ctx)
	internalmq.StartESSyncConsumer(ctx)

	// 创建并初始化服务器
	server := CreateServer(cfg, ctx)
	defer func() {
		// 先停止接收新请求，再释放请求处理期间依赖的基础设施
		server.Stop()
		ctx.Close()
	}()

	// 启动服务器
	server.Start()

	return nil
}
