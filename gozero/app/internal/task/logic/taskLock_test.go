package logic

import (
	"context"
	"strings"
	"testing"
	"time"

	"app/common/constants"
	commontestkit "app/common/testkit"
	"app/internal/svc"

	goredis "github.com/redis/go-redis/v9"
)

// newTaskLockTestContext 组装仅含 Redis 与日志的最小服务上下文
func newTaskLockTestContext(t *testing.T, client *goredis.Client) *svc.ServiceContext {
	t.Helper()
	return &svc.ServiceContext{
		RuntimeContext:        &svc.RuntimeContext{Context: context.Background()},
		InfrastructureContext: &svc.InfrastructureContext{RedisClient: client},
		LoggerContext:         &svc.LoggerContext{Logger: commontestkit.NewTestLogger(t)},
	}
}

// TestRunWithTaskLockRejectsMissingRedis 校验 Redis 未配置时拒绝执行并给出锁 key 错误
func TestRunWithTaskLockRejectsMissingRedis(t *testing.T) {
	called := false
	err := RunWithTaskLock(context.Background(), &svc.ServiceContext{
		RuntimeContext:        &svc.RuntimeContext{Context: context.Background()},
		InfrastructureContext: &svc.InfrastructureContext{},
	}, constants.LOCK_TASK_ES_SYNC, constants.LOCK_TASK_ES_SYNC_EXPIRE, time.Second, func() error {
		called = true
		return nil
	})
	if err == nil || !strings.Contains(err.Error(), constants.LOCK_TASK_ES_SYNC) {
		t.Fatalf("Redis 缺失应返回含锁 key 的错误: %v", err)
	}
	if called {
		t.Fatal("Redis 缺失时不应执行任务")
	}
}

// TestRunWithTaskLockBoundsWaitWhenLockHeld 校验锁被占用时重试等待有上限且超时不执行任务
func TestRunWithTaskLockBoundsWaitWhenLockHeld(t *testing.T) {
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		if strings.EqualFold(args[0], "set") {
			return commontestkit.RESPInt(0)
		}
		return commontestkit.RESPError("ERR unknown command")
	})
	client := commontestkit.NewRESPClient(t, server.Addr)
	svcCtx := newTaskLockTestContext(t, client)

	called := false
	started := time.Now()
	err := RunWithTaskLock(context.Background(), svcCtx, constants.LOCK_TASK_ES_SYNC,
		constants.LOCK_TASK_ES_SYNC_EXPIRE, 250*time.Millisecond, func() error {
			called = true
			return nil
		})
	elapsed := time.Since(started)
	if err == nil || !strings.Contains(err.Error(), constants.LOCK_TASK_ES_SYNC) {
		t.Fatalf("锁等待超时应返回含锁 key 的错误: %v", err)
	}
	if elapsed > 2*time.Second {
		t.Fatalf("锁等待未受上限约束: elapsed=%v", elapsed)
	}
	if called {
		t.Fatal("锁被占用时不应执行任务")
	}
	if len(server.Commands()) < 2 {
		t.Fatalf("锁等待期间应按间隔重试: commands=%d", len(server.Commands()))
	}
}

// TestRunWithTaskLockAcquiresAndReleases 校验获取锁成功后执行任务并原子释放锁
func TestRunWithTaskLockAcquiresAndReleases(t *testing.T) {
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	client := commontestkit.NewRESPClient(t, server.Addr)
	svcCtx := newTaskLockTestContext(t, client)

	called := 0
	err := RunWithTaskLock(context.Background(), svcCtx, constants.LOCK_TASK_ES_SYNC,
		constants.LOCK_TASK_ES_SYNC_EXPIRE, time.Second, func() error {
			called++
			return nil
		})
	if err != nil || called != 1 {
		t.Fatalf("持锁执行失败: called=%d err=%v", called, err)
	}
	var setArgs, evalArgs []string
	for _, cmd := range server.Commands() {
		switch strings.ToLower(cmd[0]) {
		case "set":
			setArgs = cmd
		case "eval":
			evalArgs = cmd
		}
	}
	if len(setArgs) < 5 || setArgs[1] != constants.LOCK_TASK_ES_SYNC || setArgs[3] != "ex" || setArgs[4] != "3600" {
		t.Fatalf("加锁命令参数不正确: %v", setArgs)
	}
	if len(evalArgs) < 5 || evalArgs[3] != constants.LOCK_TASK_ES_SYNC {
		t.Fatalf("解锁命令参数不正确: %v", evalArgs)
	}
}

// TestRunWithTaskLockHandlesRedisErrors 校验加锁报错不执行任务，释放锁报错不影响任务结果
func TestRunWithTaskLockHandlesRedisErrors(t *testing.T) {
	cases := []struct {
		name      string
		setReply  []byte
		evalReply []byte
		wantRun   bool
		wantErr   bool
	}{
		{name: "加锁命令报错", setReply: commontestkit.RESPError("ERR setnx failed"), evalReply: commontestkit.RESPInt(1), wantErr: true},
		{name: "释放锁报错不影响任务", setReply: commontestkit.RESPOK(), evalReply: commontestkit.RESPError("ERR unlock failed"), wantRun: true},
		{name: "释放锁返回未持有", setReply: commontestkit.RESPOK(), evalReply: commontestkit.RESPInt(0), wantRun: true},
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
			svcCtx := newTaskLockTestContext(t, client)
			called := false
			err := RunWithTaskLock(context.Background(), svcCtx, constants.LOCK_TASK_ES_SYNC,
				constants.LOCK_TASK_ES_SYNC_EXPIRE, 150*time.Millisecond, func() error {
					called = true
					return nil
				})
			if (err != nil) != c.wantErr || called != c.wantRun {
				t.Fatalf("结果不符: called=%v err=%v", called, err)
			}
		})
	}
}
