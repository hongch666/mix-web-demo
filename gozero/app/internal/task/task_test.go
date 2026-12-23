package task

import (
	"context"
	"errors"
	"net"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"app/common/constants"
	"app/common/mq"
	commonredis "app/common/redis"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/hub"
	"app/internal/svc"

	goredis "github.com/redis/go-redis/v9"
	"github.com/robfig/cron/v3"
)

// TestNewTaskSchedulerRegistersTasks 覆盖调度器注册两个任务并在日志缺失时安全启动
func TestNewTaskSchedulerRegistersTasks(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	svcCtx := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background()},
		LoggerContext:  &svc.LoggerContext{Logger: logger},
	}
	scheduler := NewTaskScheduler(svcCtx, nil)
	if len(scheduler.Entries()) != 2 {
		t.Fatalf("应注册 2 个定时任务，实际 %d", len(scheduler.Entries()))
	}
	scheduler.Stop()

	noLogger := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background()},
		LoggerContext:  &svc.LoggerContext{},
	}
	second := NewTaskScheduler(noLogger, nil)
	if len(second.Entries()) != 2 {
		t.Fatalf("无日志时也应注册 2 个定时任务，实际 %d", len(second.Entries()))
	}
	second.Stop()
}

// TestAddTaskLogsInvalidSchedule 覆盖非法 cron 表达式记录错误与日志缺失分支
func TestAddTaskLogsInvalidSchedule(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	svcCtx := &svc.ServiceContext{LoggerContext: &svc.LoggerContext{Logger: logger}}
	scheduler := cron.New()
	addTask(scheduler, svcCtx, nil, TaskConfig{Name: "bad", Schedule: "invalid"})
	if len(scheduler.Entries()) != 0 {
		t.Fatal("非法表达式不应注册成功")
	}

	noLogger := &svc.ServiceContext{LoggerContext: &svc.LoggerContext{}}
	addTask(scheduler, noLogger, nil, TaskConfig{Name: "bad", Schedule: "invalid"})
	if len(scheduler.Entries()) != 0 {
		t.Fatal("非法表达式在无日志时也不应注册成功")
	}
}

// TestRunWithLockSkipsWithoutRedis 覆盖 Redis 客户端缺失时跳过任务分支
func TestRunWithLockSkipsWithoutRedis(t *testing.T) {
	svcCtx := &svc.ServiceContext{
		RuntimeContext:        &svc.RuntimeContext{Context: context.Background()},
		InfrastructureContext: &svc.InfrastructureContext{},
		LoggerContext:         &svc.LoggerContext{Logger: commontestkit.NewTestLogger(t)},
	}
	called := false
	runWithLock(svcCtx, nil, TaskConfig{
		Name: "skip", LockKey: "lock:skip", Timeout: time.Second,
		Run: func(context.Context, *utils.ZeroLogger, *svc.ServiceContext) error {
			called = true
			return nil
		},
	})
	if called {
		t.Fatal("缺少 Redis 时不应执行任务")
	}
}

// TestRunWithLockLockAcquireError 覆盖加锁拨号失败时记录错误并退出分支
func TestRunWithLockLockAcquireError(t *testing.T) {
	client := goredis.NewClient(&goredis.Options{
		Addr: "fake:6379", Protocol: 2, MaxRetries: -1,
		Dialer: func(context.Context, string, string) (net.Conn, error) {
			return nil, errors.New("dial failed")
		},
	})
	t.Cleanup(func() { _ = client.Close() })
	svcCtx := &svc.ServiceContext{
		RuntimeContext:        &svc.RuntimeContext{Context: context.Background()},
		InfrastructureContext: &svc.InfrastructureContext{RedisClient: client},
		LoggerContext:         &svc.LoggerContext{Logger: commontestkit.NewTestLogger(t)},
	}
	runWithLock(svcCtx, func(c *goredis.Client) *commonredis.DistributedLock {
		return commonredis.NewDistributedLock(c)
	}, TaskConfig{
		Name: "lock-error", LockKey: "lock:error", LockExpire: 10, Timeout: time.Second,
		Run: func(context.Context, *utils.ZeroLogger, *svc.ServiceContext) error {
			t.Fatal("加锁失败不应执行任务")
			return nil
		},
	})
}

// TestRunWithLockScenarios 覆盖锁被占用、任务成功失败、释放锁结果与任务记录投递分支
func TestRunWithLockScenarios(t *testing.T) {
	cases := []struct {
		name      string
		setReply  []byte
		evalReply []byte
		runErr    error
		publisher *mq.Publisher
		wantRun   bool
	}{
		{
			name:      "锁被占用时跳过任务",
			setReply:  commontestkit.RESPInt(0),
			evalReply: commontestkit.RESPInt(0),
		},
		{
			name:      "任务成功且释放锁成功并投递任务记录失败告警",
			setReply:  commontestkit.RESPOK(),
			evalReply: commontestkit.RESPInt(1),
			publisher: &mq.Publisher{},
			wantRun:   true,
		},
		{
			name:      "任务失败且释放锁返回未持有",
			setReply:  commontestkit.RESPOK(),
			evalReply: commontestkit.RESPInt(0),
			runErr:    errors.New("task failed"),
			wantRun:   true,
		},
		{
			name:      "释放锁报错",
			setReply:  commontestkit.RESPOK(),
			evalReply: commontestkit.RESPError("ERR unlock failed"),
			wantRun:   true,
		},
		{
			name:      "加锁命令报错",
			setReply:  commontestkit.RESPError("ERR setnx failed"),
			evalReply: commontestkit.RESPInt(1),
		},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			server := commontestkit.NewRESPServer(t, func(args []string) []byte {
				switch strings.ToLower(args[0]) {
				case "set":
					return c.setReply
				case "eval":
					return c.evalReply
				default:
					return commontestkit.RESPError("ERR unknown command")
				}
			})
			client := commontestkit.NewRESPClient(t, server.Addr)
			var runs atomic.Int32
			svcCtx := &svc.ServiceContext{
				RuntimeContext: &svc.RuntimeContext{Context: context.Background()},
				InfrastructureContext: &svc.InfrastructureContext{
					RedisClient:       client,
					RabbitMQPublisher: c.publisher,
				},
				LoggerContext: &svc.LoggerContext{Logger: commontestkit.NewTestLogger(t)},
			}
			cfg := TaskConfig{
				Name: c.name, LockKey: "lock:test", LockExpire: 10, Timeout: time.Second,
				Run: func(context.Context, *utils.ZeroLogger, *svc.ServiceContext) error {
					runs.Add(1)
					return c.runErr
				},
			}
			runWithLock(svcCtx, func(client *goredis.Client) *commonredis.DistributedLock {
				return commonredis.NewDistributedLock(client)
			}, cfg)
			if c.wantRun && runs.Load() != 1 {
				t.Fatalf("任务应执行一次，实际 %d", runs.Load())
			}
			if !c.wantRun && runs.Load() != 0 {
				t.Fatalf("任务不应执行，实际 %d", runs.Load())
			}
		})
	}
}

// TestExecuteTasksBranches 覆盖 ES 同步与审计清理任务的执行体和失败处理分支
func TestExecuteTasksBranches(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	svcCtx := &svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		HubContext:            &svc.HubContext{},
		LoggerContext:         &svc.LoggerContext{Logger: logger},
	}

	if err := executeESSync(context.Background(), logger, svcCtx); err == nil {
		t.Fatal("缺少 ES 客户端时同步任务应返回错误")
	}
	if err := executeRealtimeAuditCleanup(context.Background(), logger, &svc.ServiceContext{HubContext: &svc.HubContext{}}); err != nil {
		t.Fatalf("缺少审计写入器时清理任务不应报错: %v", err)
	}
	failing := &svc.ServiceContext{HubContext: &svc.HubContext{RealtimeAudit: &hub.AuditWriter{}}}
	if err := executeRealtimeAuditCleanup(context.Background(), logger, failing); err == nil {
		t.Fatal("审计写入器未初始化时清理任务应返回错误")
	}
	if constants.TASK_ES_SYNC_NAME == "" {
		t.Fatal("任务名常量不应为空")
	}
}
