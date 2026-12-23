package svc

import (
	"context"
	"testing"

	"app/common/cache"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/client/fastapiClient"
	"app/internal/client/nestjsClient"
	"app/internal/client/springClient"
	"app/internal/config"
	"app/internal/hub"

	goredis "github.com/redis/go-redis/v9"
)

// countingCloser 记录关闭次数的资源释放替身
type countingCloser struct {
	closed *int
}

// Close 累加关闭次数
func (c countingCloser) Close() {
	*c.closed++
}

// closingSpringClient 实现 Spring 客户端契约与资源释放接口
type closingSpringClient struct {
	springClient.Client
}

// Close 满足资源释放接口
func (closingSpringClient) Close() {}

// closingFastapiClient 实现 FastAPI 客户端契约与资源释放接口
type closingFastapiClient struct {
	fastapiClient.Client
}

// Close 满足资源释放接口
func (closingFastapiClient) Close() {}

// closingNestjsClient 实现 NestJS 客户端契约与资源释放接口
type closingNestjsClient struct {
	nestjsClient.Client
}

// Close 满足资源释放接口
func (closingNestjsClient) Close() {}

// nonClosingSpringClient 只实现业务契约，不实现资源释放接口
type nonClosingSpringClient struct {
	springClient.Client
}

// TestNewHubAndLoggerAndMiddlewareContexts 覆盖各分域上下文构造与中间件装配
func TestNewHubAndLoggerAndMiddlewareContexts(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	hubCtx := newHubContext(logger)
	if hubCtx == nil || hubCtx.WSHub == nil || hubCtx.SSEHub == nil {
		t.Fatalf("Hub 上下文构造不完整: %+v", hubCtx)
	}
	loggerCtx := newLoggerContext(logger)
	if loggerCtx == nil || loggerCtx.Logger != logger {
		t.Fatalf("日志上下文构造不正确: %+v", loggerCtx)
	}
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	if err != nil {
		t.Fatalf("创建内部令牌工具失败: %v", err)
	}
	middlewareCtx := newMiddlewareContext(logger, nil, tokenUtil)
	if middlewareCtx == nil || middlewareCtx.UserContextMiddleware == nil || middlewareCtx.AllowSelfMiddleware == nil ||
		middlewareCtx.RecoveryMiddleware == nil || middlewareCtx.InternalServiceMiddleware == nil {
		t.Fatalf("中间件上下文构造不完整: %+v", middlewareCtx)
	}
}

// TestNewClientContextConstructsClientsAndClose 覆盖客户端上下文构造与三个客户端释放分支
func TestNewClientContextConstructsClientsAndClose(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	tokenUtil, err := utils.NewInternalTokenUtil("unit-test-secret-unit-test-secret", 60000)
	if err != nil {
		t.Fatalf("创建内部令牌工具失败: %v", err)
	}
	clientCtx := newClientContext(nil, config.RemoteCallConfig{}, logger, tokenUtil, nil, cache.TTL{})
	if clientCtx == nil || clientCtx.FastapiClient == nil || clientCtx.NestjsClient == nil || clientCtx.SpringClient == nil {
		t.Fatalf("客户端上下文构造不完整: %+v", clientCtx)
	}
	clientCtx.Close()
}

// TestClientContextCloseBranches 覆盖空接收方、可释放与不可释放客户端分支
func TestClientContextCloseBranches(t *testing.T) {
	var nilCtx *ClientContext
	nilCtx.Close()

	closed := 0
	closers := &ClientContext{
		FastapiClient: closingFastapiClient{},
		NestjsClient:  closingNestjsClient{},
		SpringClient:  closingSpringClient{},
	}
	closers.Close()
	closers.Close()

	skipped := &ClientContext{SpringClient: nonClosingSpringClient{}}
	skipped.Close()

	closeIfNeeded(nil)
	closeIfNeeded("not-closer")
	closeIfNeeded(countingCloser{closed: &closed})
	if closed != 1 {
		t.Fatalf("可释放对象应被关闭，实际 %d", closed)
	}
}

// TestLoggerContextCloseBranches 覆盖日志上下文空指针、空日志与正常关闭分支
func TestLoggerContextCloseBranches(t *testing.T) {
	var nilCtx *LoggerContext
	nilCtx.Close()
	(&LoggerContext{}).Close()

	logger, err := utils.NewZeroLogger(t.TempDir())
	if err != nil {
		t.Fatalf("创建日志实例失败: %v", err)
	}
	loggerCtx := newLoggerContext(logger)
	loggerCtx.Close()
	loggerCtx.Close()
}

// TestSetupRealtimeWithAndWithoutRedis 覆盖实时组件装配在总线存在与缺失时的分支
func TestSetupRealtimeWithAndWithoutRedis(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	hubCtx := newHubContext(logger)
	setupRealtime(context.Background(), hubCtx, nil, logger)
	if hubCtx.RealtimeDispatcher == nil || hubCtx.RealtimeBus != nil {
		t.Fatalf("无 Redis 时应只装配分发器: %+v", hubCtx)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	redisClient := goredis.NewClient(&goredis.Options{Addr: "127.0.0.1:1", Protocol: 2})
	t.Cleanup(func() { _ = redisClient.Close() })
	withRedis := newHubContext(logger)
	setupRealtime(ctx, withRedis, redisClient, logger)
	if withRedis.RealtimeBus == nil || withRedis.RealtimeDispatcher == nil {
		t.Fatalf("有 Redis 时应装配消息总线与分发器: %+v", withRedis)
	}
	withRedis.RealtimeBus.Close()
	if hub.NewChatRealtimeDispatcher(withRedis.WSHub, withRedis.SSEHub, logger) == nil {
		t.Fatal("分发器不应为空")
	}
}
