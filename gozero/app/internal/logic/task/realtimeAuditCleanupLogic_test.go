package task

import (
	"context"
	"errors"
	"testing"

	"app/internal/svc"
	"app/internal/types"
)

// cleanupRealtimeAuditFuncFake 后台清理函数替身，记录上下文、参数并返回预置错误
type cleanupRealtimeAuditFuncFake struct {
	capturedContext context.Context
	capturedSvcCtx  *svc.ServiceContext
	called          chan struct{}
	returnErr       error
}

func (f *cleanupRealtimeAuditFuncFake) cleanup(ctx context.Context, svcCtx *svc.ServiceContext) error {
	f.capturedContext = ctx
	f.capturedSvcCtx = svcCtx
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
	runRealtimeAuditCleanupInBackground = func(_ *RealtimeAuditCleanupLogic, task func()) { task() }
	t.Cleanup(func() { runRealtimeAuditCleanupInBackground = original })
}

// TestRealtimeAuditCleanupRunsBackgroundTaskWithServiceContext 校验手动触发使用服务上下文后台执行并立即返回成功
func TestRealtimeAuditCleanupRunsBackgroundTaskWithServiceContext(t *testing.T) {
	fake := &cleanupRealtimeAuditFuncFake{called: make(chan struct{}, 1)}
	stubCleanupRealtimeAuditFunc(t, fake)
	stubCleanupRealtimeAuditDispatchInline(t)
	svcCtx := newSyncESTestContext(t)
	logic := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{})
	if err != nil || resp == nil {
		t.Fatalf("手动触发清理应立即返回成功: %+v, %v", resp, err)
	}

	<-fake.called
	if fake.capturedContext != svcCtx.Context || fake.capturedSvcCtx != svcCtx {
		t.Fatalf("后台清理上下文不正确: ctx=%v svc=%v", fake.capturedContext, fake.capturedSvcCtx)
	}
}

// TestRealtimeAuditCleanupToleratesBackgroundFailure 校验后台清理失败不影响触发接口返回
func TestRealtimeAuditCleanupToleratesBackgroundFailure(t *testing.T) {
	fake := &cleanupRealtimeAuditFuncFake{called: make(chan struct{}, 1), returnErr: errors.New("cleanup failed")}
	stubCleanupRealtimeAuditFunc(t, fake)
	stubCleanupRealtimeAuditDispatchInline(t)
	svcCtx := newSyncESTestContext(t)
	logic := NewRealtimeAuditCleanupLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.RealtimeAuditCleanup(&types.RealtimeAuditCleanupReq{})
	if err != nil || resp == nil {
		t.Fatalf("后台清理失败不应影响触发返回: %+v, %v", resp, err)
	}
	<-fake.called
}
