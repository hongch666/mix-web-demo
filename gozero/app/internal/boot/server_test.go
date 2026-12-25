package boot

import (
	"context"
	"net"
	"testing"

	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"

	"app/internal/config"
	"app/internal/svc"
)

// 定时任务开关关闭时不注册本地调度器，也不触碰任何基础设施
func TestRegisterTaskSchedulerSkipsWhenDisabled(t *testing.T) {
	ctx := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{},
		LoggerContext:  &svc.LoggerContext{},
	}

	registerTaskScheduler(config.Config{Task: config.TaskConfig{Enabled: false}}, ctx)

	if ctx.TaskScheduler != nil {
		t.Fatal("定时任务开关关闭时不应注册调度器")
	}
}

// 定时任务开关开启时注册调度器，由调用方在测试结束时停止
func TestRegisterTaskSchedulerRegistersWhenEnabled(t *testing.T) {
	ctx := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background()},
		LoggerContext:  &svc.LoggerContext{},
	}

	registerTaskScheduler(config.Config{Task: config.TaskConfig{Enabled: true}}, ctx)

	if ctx.TaskScheduler == nil {
		t.Fatal("定时任务开关开启时应注册调度器")
	}
	// cron 的 Stop 返回等待用的上下文，这里无需等待运行中的任务
	t.Cleanup(func() {
		ctx.TaskScheduler.Stop()
	})
}

type fakeBootNamingClient struct {
	naming_client.INamingClient
}

func TestStartGRPCServerDisabledAndDegradeOnBindFailure(t *testing.T) {
	logger, err := utils.NewZeroLogger(t.TempDir(), true)
	if err != nil {
		t.Fatalf("创建测试日志器失败: %v", err)
	}
	defer logger.Close()

	// 开关关闭时不创建 gRPC server
	ctxOff := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background(), Config: config.Config{}},
		LoggerContext:  &svc.LoggerContext{Logger: logger},
	}
	startGRPCServer(config.Config{Grpc: config.GrpcConfig{Server: config.GrpcServerConfig{Enabled: false, Port: 18082}}}, ctxOff)
	if ctxOff.GRPCServer != nil {
		t.Fatal("gRPC 服务端开关关闭时不应挂载实例")
	}

	// 预先占用端口模拟 bind 冲突，验证不阻断主流程且不写 grpc_port
	occupied, err := net.Listen("tcp", "0.0.0.0:0")
	if err != nil {
		t.Fatalf("预占端口失败: %v", err)
	}
	defer occupied.Close()
	busyPort := occupied.Addr().(*net.TCPAddr).Port

	ctxDegrade := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background(), Config: config.Config{}},
		LoggerContext:  &svc.LoggerContext{Logger: logger},
		InfrastructureContext: &svc.InfrastructureContext{
			NamingClient: &fakeBootNamingClient{},
		},
	}
	startGRPCServer(config.Config{
		Grpc:  config.GrpcConfig{Server: config.GrpcServerConfig{Enabled: true, Port: busyPort, AccessLog: true}},
		Nacos: config.NacosConfig{ServiceName: "gozero"},
		InternalToken: config.InternalTokenConfig{
			Secret: "unit-test-secret-unit-test-secret", Expiration: 60000,
		},
	}, ctxDegrade)
	if ctxDegrade.GRPCServer != nil {
		t.Fatal("gRPC 端口绑定失败不应挂载已启动服务端")
	}
}

func TestStartGRPCServerStartsAndClosesWithContext(t *testing.T) {
	probe, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatalf("探测空闲端口失败: %v", err)
	}
	freePort := probe.Addr().(*net.TCPAddr).Port
	_ = probe.Close()

	logger, err := utils.NewZeroLogger(t.TempDir(), true)
	if err != nil {
		t.Fatalf("创建测试日志器失败: %v", err)
	}
	defer logger.Close()

	ctx := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background(), Config: config.Config{}},
		LoggerContext:  &svc.LoggerContext{Logger: logger},
	}
	cfg := config.Config{
		Grpc:  config.GrpcConfig{Server: config.GrpcServerConfig{Enabled: true, Port: freePort, AccessLog: true}},
		Nacos: config.NacosConfig{ServiceName: "gozero"},
		InternalToken: config.InternalTokenConfig{
			Secret: "unit-test-secret-unit-test-secret", Expiration: 60000,
		},
	}
	startGRPCServer(cfg, ctx)
	if ctx.GRPCServer == nil {
		t.Fatal("gRPC 启动成功后应挂载到 RuntimeContext")
	}
	ctx.Close()
	if ctx.GRPCServer != nil {
		t.Fatal("ServiceContext.Close 应清空 gRPC 服务端引用")
	}
}
