package logic

import (
	"context"
	"strings"
	"sync"
	"sync/atomic"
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
	}, constants.LOCK_TASK_ES_SYNC, constants.LOCK_TASK_ES_SYNC_EXPIRE, time.Second, func(context.Context) error {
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
		constants.LOCK_TASK_ES_SYNC_EXPIRE, 250*time.Millisecond, func(context.Context) error {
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
		constants.LOCK_TASK_ES_SYNC_EXPIRE, time.Second, func(execCtx context.Context) error {
			if _, hasDeadline := execCtx.Deadline(); !hasDeadline {
				t.Fatal("任务执行上下文必须带执行超时 deadline")
			}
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
				constants.LOCK_TASK_ES_SYNC_EXPIRE, 150*time.Millisecond, func(context.Context) error {
					called = true
					return nil
				})
			if (err != nil) != c.wantErr || called != c.wantRun {
				t.Fatalf("结果不符: called=%v err=%v", called, err)
			}
		})
	}
}

// TestRunWithTaskLockHeartbeatAndSafeUnlock 校验持锁期间执行续期、续期异常不中断任务且解锁严格排在最后一次续期之后
func TestRunWithTaskLockHeartbeatAndSafeUnlock(t *testing.T) {
	originalInterval := taskLockHeartbeatInterval
	taskLockHeartbeatInterval = 20 * time.Millisecond
	t.Cleanup(func() { taskLockHeartbeatInterval = originalInterval })

	var renewCount atomic.Int32
	renewed := make(chan struct{}, 16)
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			if strings.Contains(args[1], "expire") {
				switch renewCount.Add(1) {
				case 1:
					renewed <- struct{}{}
					return commontestkit.RESPError("ERR transient renew failure")
				case 2:
					renewed <- struct{}{}
					return commontestkit.RESPInt(0)
				default:
					renewed <- struct{}{}
					return commontestkit.RESPInt(1)
				}
			}
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	client := commontestkit.NewRESPClient(t, server.Addr)
	svcCtx := newTaskLockTestContext(t, client)

	releaseTask := make(chan struct{})
	done := make(chan error, 1)
	go func() {
		done <- RunWithTaskLock(context.Background(), svcCtx, constants.LOCK_TASK_ES_SYNC,
			constants.LOCK_TASK_ES_SYNC_EXPIRE, time.Second, func(context.Context) error {
				<-releaseTask
				return nil
			})
	}()

	for i := 0; i < 3; i++ {
		select {
		case <-renewed:
		case <-time.After(2 * time.Second):
			t.Fatal("未在等待时间内触发多次心跳续期")
		}
	}
	close(releaseTask)
	if err := <-done; err != nil {
		t.Fatalf("续期异常不应导致任务失败: %v", err)
	}
	if renewCount.Load() < 3 {
		t.Fatalf("预期至少 3 次续期，实际 %d", renewCount.Load())
	}

	commands := server.Commands()
	lastRenewIdx, unlockIdx := -1, -1
	for i, cmd := range commands {
		if !strings.EqualFold(cmd[0], "eval") {
			continue
		}
		if strings.Contains(cmd[1], "expire") {
			lastRenewIdx = i
		} else {
			unlockIdx = i
		}
	}
	if lastRenewIdx < 0 || unlockIdx < lastRenewIdx {
		t.Fatalf("解锁必须发生在全部心跳续期停止之后: lastRenew=%d unlock=%d total=%d", lastRenewIdx, unlockIdx, len(commands))
	}
}

// TestRunWithTaskLockRecoversPanicAndUnlocks 校验任务 panic 转换为错误并正常释放锁
func TestRunWithTaskLockRecoversPanicAndUnlocks(t *testing.T) {
	var evalCalls atomic.Int32
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			evalCalls.Add(1)
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	svcCtx := newTaskLockTestContext(t, commontestkit.NewRESPClient(t, server.Addr))
	err := RunWithTaskLock(context.Background(), svcCtx, constants.LOCK_TASK_ES_SYNC,
		constants.LOCK_TASK_ES_SYNC_EXPIRE, time.Second, func(context.Context) error {
			panic("boom")
		})
	if err == nil || !strings.Contains(err.Error(), "执行 panic") {
		t.Fatalf("panic 应转换为明确错误: %v", err)
	}
	if evalCalls.Load() != 1 {
		t.Fatalf("panic 后应执行一次解锁脚本，实际 eval 次数 %d", evalCalls.Load())
	}
}

// TestRunWithTaskLockLocalSerializationAndBoundedLocalWait 校验同进程相同 lockKey 串行执行且本地锁等待超时有上限
func TestRunWithTaskLockLocalSerializationAndBoundedLocalWait(t *testing.T) {
	var mu sync.Mutex
	locked := false
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			mu.Lock()
			defer mu.Unlock()
			if locked {
				return commontestkit.RESPInt(0)
			}
			locked = true
			return commontestkit.RESPOK()
		case "eval":
			mu.Lock()
			defer mu.Unlock()
			locked = false
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	svcCtx := newTaskLockTestContext(t, commontestkit.NewRESPClient(t, server.Addr))
	lockKey := constants.LOCK_TASK_REALTIME_AUDIT_CLEANUP

	releaseFirst := make(chan struct{})
	firstEntered := make(chan struct{})
	firstDone := make(chan error, 1)
	go func() {
		firstDone <- RunWithTaskLock(context.Background(), svcCtx, lockKey, 120, time.Second, func(context.Context) error {
			close(firstEntered)
			<-releaseFirst
			return nil
		})
	}()
	<-firstEntered

	secondEntered := make(chan struct{})
	secondDone := make(chan error, 1)
	go func() {
		secondDone <- RunWithTaskLock(context.Background(), svcCtx, lockKey, 120, 2*time.Second, func(context.Context) error {
			close(secondEntered)
			return nil
		})
	}()

	select {
	case <-secondEntered:
		t.Fatal("进程内同 key 锁未互斥，第二个任务提前进入")
	case <-time.After(60 * time.Millisecond):
	}

	errLocalTimeout := RunWithTaskLock(context.Background(), svcCtx, lockKey, 120, 60*time.Millisecond, func(context.Context) error {
		t.Fatal("本地锁超时分支不应执行任务")
		return nil
	})
	if errLocalTimeout == nil {
		t.Fatal("本地锁等待超时应返回错误")
	}

	close(releaseFirst)
	if err := <-firstDone; err != nil {
		t.Fatalf("首个任务执行失败: %v", err)
	}
	select {
	case <-secondEntered:
	case <-time.After(2 * time.Second):
		t.Fatal("首个任务释放后第二个任务未进入")
	}
	if err := <-secondDone; err != nil {
		t.Fatalf("第二个任务执行失败: %v", err)
	}
}
