package task

import (
	"context"
	"errors"
	"strings"
	"testing"
	"time"

	"app/common/constants"
	"app/common/exceptions"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/svc"
	"app/internal/types"
)

// cleanupRealtimeAuditFuncFake 后台清理函数替身，记录上下文、参数并返回预置错误
type cleanupRealtimeAuditFuncFake struct {
	capturedContext context.Context
	capturedSvcCtx  *svc.ServiceContext
	ctxErrAtCall    error
	called          chan struct{}
	returnErr       error
}

func (f *cleanupRealtimeAuditFuncFake) cleanup(ctx context.Context, svcCtx *svc.ServiceContext) error {
	f.capturedContext = ctx
	f.capturedSvcCtx = svcCtx
	f.ctxErrAtCall = ctx.Err()
	f.called <- struct{}{}
	return f.returnErr
}

// stubCleanupRealtimeAuditFunc 替换后台清理实现并在测试结束后恢复
func stubCleanupRealtimeAuditFunc(t *testing.T, fake *cleanupRealtimeAuditFuncFake) {
	t.Helper()
	original := cleanupRealtimeAuditFunc
	cleanupRealtimeAuditFunc = fake.cleanup
	t.Cleanup(func() { cleanupRealtimeAuditFunc = original })
}

// stubCleanupRealtimeAuditDispatchInline 将后台执行替换为同步执行以保证测试确定性
func stubCleanupRealtimeAuditDispatchInline(t *testing.T) {
	t.Helper()
	original := runRealtimeAuditCleanupInBackground
	runRealtimeAuditCleanupInBackground = func(_ *RealtimeAuditCleanupLogic, task func()) error {
		task()
		return nil
	}
	t.Cleanup(func() { runRealtimeAuditCleanupInBackground = original })
}

// TestRealtimeAuditCleanupRunsBackgroundTaskWithServiceContext 校验手动触发使用服务上下文后台执行并立即返回成功
func TestRealtimeAuditCleanupRunsBackgroundTaskWithServiceContext(t *testing.T) {
	fake := &cleanupRealtimeAuditFuncFake{called: make(chan struct{}, 1)}
	stubCleanupRealtimeAuditFunc(t, fake)
	stubCleanupRealtimeAuditDispatchInline(t)
	client, _ := newManualTaskRedisClient(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	svcCtx := newSyncESTestContext(t)
	svcCtx.InfrastructureContext = &svc.InfrastructureContext{RedisClient: client}
	logic := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{})
	if err != nil || resp == nil {
		t.Fatalf("手动触发清理应立即返回成功: %+v, %v", resp, err)
	}

	<-fake.called
	if _, hasDeadline := fake.capturedContext.Deadline(); !hasDeadline || fake.ctxErrAtCall != nil ||
		fake.capturedSvcCtx != svcCtx {
		t.Fatalf("后台清理上下文不正确: ctx=%v svc=%v", fake.capturedContext, fake.capturedSvcCtx)
	}
}

// TestRealtimeAuditCleanupToleratesBackgroundFailure 校验后台清理失败不影响触发接口返回
func TestRealtimeAuditCleanupToleratesBackgroundFailure(t *testing.T) {
	fake := &cleanupRealtimeAuditFuncFake{called: make(chan struct{}, 1), returnErr: errors.New("cleanup failed")}
	stubCleanupRealtimeAuditFunc(t, fake)
	stubCleanupRealtimeAuditDispatchInline(t)
	client, _ := newManualTaskRedisClient(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	svcCtx := newSyncESTestContext(t)
	svcCtx.InfrastructureContext = &svc.InfrastructureContext{RedisClient: client}
	logic := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{})
	if err != nil || resp == nil {
		t.Fatalf("后台清理失败不应影响触发返回: %+v, %v", resp, err)
	}
	<-fake.called
}

// TestRealtimeAuditCleanupAcquiresLockBeforeRun 校验手动清理获取清理锁成功后执行并记录成功
func TestRealtimeAuditCleanupAcquiresLockBeforeRun(t *testing.T) {
	fake := &cleanupRealtimeAuditFuncFake{called: make(chan struct{}, 1)}
	stubCleanupRealtimeAuditFunc(t, fake)
	stubCleanupRealtimeAuditDispatchInline(t)
	records := stubTaskRunRecordCapture(t)

	client, server := newManualTaskRedisClient(t, func(args []string) []byte {
		switch strings.ToLower(args[0]) {
		case "set":
			return commontestkit.RESPOK()
		case "eval":
			return commontestkit.RESPInt(1)
		default:
			return commontestkit.RESPError("ERR unknown command")
		}
	})
	svcCtx := newSyncESTestContext(t)
	svcCtx.InfrastructureContext = &svc.InfrastructureContext{RedisClient: client}
	attachTaskRunRecordPublisher(svcCtx)
	logicUnderTest := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logicUnderTest.ZeroLogger.Close() })

	if _, err := logicUnderTest.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{}); err != nil {
		t.Fatalf("触发手动清理失败: %v", err)
	}
	if len(fake.called) != 1 {
		t.Fatalf("持锁成功时应执行一次清理: calls=%d", len(fake.called))
	}
	var setArgs []string
	for _, cmd := range server.Commands() {
		if strings.EqualFold(cmd[0], "set") {
			setArgs = cmd
		}
	}
	if len(setArgs) < 5 || setArgs[1] != constants.LOCK_TASK_REALTIME_AUDIT_CLEANUP || setArgs[4] != "120" {
		t.Fatalf("手动清理未使用审计清理锁与过期时间: %v", setArgs)
	}
	if len(*records) != 1 || (*records)[0].Status != constants.RESULT_SUCCESS ||
		(*records)[0].TaskName != constants.TASK_REALTIME_AUDIT_CLEANUP_NAME {
		t.Fatalf("成功任务记录不正确: %+v", *records)
	}
}

// TestRealtimeAuditCleanupSkipsOnLockConflict 校验清理锁被占用时跳过并记录失败原因
func TestRealtimeAuditCleanupSkipsOnLockConflict(t *testing.T) {
	fake := &cleanupRealtimeAuditFuncFake{called: make(chan struct{}, 1)}
	stubCleanupRealtimeAuditFunc(t, fake)
	stubCleanupRealtimeAuditDispatchInline(t)
	stubManualTaskLockWait(t, 150*time.Millisecond)
	records := stubTaskRunRecordCapture(t)

	client, _ := newManualTaskRedisClient(t, func(args []string) []byte {
		if strings.EqualFold(args[0], "set") {
			return commontestkit.RESPInt(0)
		}
		return commontestkit.RESPError("ERR unknown command")
	})
	svcCtx := newSyncESTestContext(t)
	svcCtx.InfrastructureContext = &svc.InfrastructureContext{RedisClient: client}
	attachTaskRunRecordPublisher(svcCtx)
	logicUnderTest := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logicUnderTest.ZeroLogger.Close() })

	if _, err := logicUnderTest.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{}); err != nil {
		t.Fatalf("锁冲突不应影响触发接口返回: %v", err)
	}
	if len(fake.called) != 0 {
		t.Fatal("锁被占用时不应执行清理")
	}
	if len(*records) != 1 || (*records)[0].Status != constants.RESULT_FAILURE ||
		!strings.Contains((*records)[0].ErrorMessage, constants.LOCK_TASK_REALTIME_AUDIT_CLEANUP) {
		t.Fatalf("锁冲突应记录失败原因: %+v", *records)
	}
}

// TestRealtimeAuditCleanupRejectsWhenExecutorFull 校验清理执行器槽位占满时返回 429 业务错误
func TestRealtimeAuditCleanupRejectsWhenExecutorFull(t *testing.T) {
	svcCtx := newSyncESTestContext(t)
	executor := utils.NewManualTaskExecutor(svcCtx.Logger, 1)
	svcCtx.ManualTaskExecutor = executor

	started := make(chan struct{})
	release := make(chan struct{})
	if err := executor.Submit("occupy", func() {
		close(started)
		<-release
	}); err != nil {
		t.Fatalf("占用执行器槽位失败: %v", err)
	}
	<-started

	l := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	resp, err := l.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{})
	close(release)
	executor.Drain(time.Second)
	if resp != nil || err == nil {
		t.Fatalf("槽位占满时应返回空响应与繁忙错误: resp=%v err=%v", resp, err)
	}
	if be, ok := exceptions.IsBusinessError(err); !ok || be.BusinessCode() != constants.HttpTooManyRequests {
		t.Fatalf("繁忙错误应映射为 429 业务异常: %v", err)
	}

	svcCtx.ManualTaskExecutor = nil
	l2 := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	if _, err := l2.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{}); err == nil {
		t.Fatal("执行器未装配时应返回错误")
	}
}
