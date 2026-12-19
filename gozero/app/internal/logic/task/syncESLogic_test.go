package task

import (
	"context"
	"errors"
	"testing"

	"app/common/constants"
	"app/common/utils"
	"app/internal/svc"
	"app/internal/types"
)

// syncESFuncFake 后台 ES 对账同步函数的替身，记录调用并通知测试完成
type syncESFuncFake struct {
	capturedContext context.Context
	capturedSvcCtx  *svc.ServiceContext
	returnErr       error
	called          chan struct{}
}

func newSyncESFuncFake(returnErr error) *syncESFuncFake {
	return &syncESFuncFake{returnErr: returnErr, called: make(chan struct{}, 1)}
}

func (f *syncESFuncFake) sync(ctx context.Context, ctxSvc *svc.ServiceContext) error {
	f.capturedContext = ctx
	f.capturedSvcCtx = ctxSvc
	f.called <- struct{}{}
	return f.returnErr
}

// newSyncESTestContext 构造仅包含同步任务所需依赖的服务上下文
func newSyncESTestContext(t *testing.T) *svc.ServiceContext {
	t.Helper()
	logger, err := utils.NewZeroLogger(t.TempDir())
	if err != nil {
		t.Fatalf("创建测试日志器失败: %v", err)
	}
	t.Cleanup(func() { _ = logger.Close() })
	return &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background()},
		LoggerContext:  &svc.LoggerContext{Logger: logger},
	}
}

// stubSyncFunc 用替身替换后台对账同步函数并在测试结束后还原
func stubSyncFunc(t *testing.T, fake *syncESFuncFake) {
	t.Helper()
	original := syncArticlesToESFunc
	syncArticlesToESFunc = fake.sync
	t.Cleanup(func() { syncArticlesToESFunc = original })
}

// stubSyncDispatchInline 将后台执行替换为同步执行，保证测试确定性
func stubSyncDispatchInline(t *testing.T) {
	t.Helper()
	original := runSyncInBackground
	runSyncInBackground = func(_ *SyncESLogic, task func()) { task() }
	t.Cleanup(func() { runSyncInBackground = original })
}

// TestSyncESRunsBackgroundReconcile 校验无增量参数的触发请求在后台执行 ES 对账并立即返回成功
func TestSyncESRunsBackgroundReconcile(t *testing.T) {
	fake := newSyncESFuncFake(nil)
	stubSyncFunc(t, fake)
	stubSyncDispatchInline(t)
	svcCtx := newSyncESTestContext(t)
	logic := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.SyncES(&types.SyncESReq{})
	if err != nil || resp == nil {
		t.Fatalf("触发同步应立即返回成功: %+v, %v", resp, err)
	}

	<-fake.called
	if fake.capturedContext != svcCtx.Context {
		t.Fatalf("后台同步应使用服务上下文的 Context: %v", fake.capturedContext)
	}
	if fake.capturedSvcCtx != svcCtx {
		t.Fatalf("后台同步应使用当前服务上下文")
	}
}

// TestSyncESToleratesBackgroundSyncFailure 校验后台对账同步失败不影响触发接口成功返回
func TestSyncESToleratesBackgroundSyncFailure(t *testing.T) {
	fake := newSyncESFuncFake(errors.New("sync failed"))
	stubSyncFunc(t, fake)
	stubSyncDispatchInline(t)
	svcCtx := newSyncESTestContext(t)
	logic := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	resp, err := logic.SyncES(&types.SyncESReq{})
	if err != nil || resp == nil {
		t.Fatalf("后台失败不应影响触发返回: %+v, %v", resp, err)
	}
	<-fake.called
}

// TestSyncESReturnsBeforeBackgroundSyncCompletes 校验触发接口在后台同步完成前就已返回
func TestSyncESReturnsBeforeBackgroundSyncCompletes(t *testing.T) {
	fake := newSyncESFuncFake(nil)
	stubSyncFunc(t, fake)
	svcCtx := newSyncESTestContext(t)
	logic := NewSyncESLogic(context.Background(), svcCtx)
	t.Cleanup(func() { _ = logic.ZeroLogger.Close() })

	release := make(chan struct{})
	backgroundDone := make(chan struct{})
	originalDispatch := runSyncInBackground
	gatedSync := syncArticlesToESFunc
	syncArticlesToESFunc = func(ctx context.Context, ctxSvc *svc.ServiceContext) error {
		<-release
		return gatedSync(ctx, ctxSvc)
	}
	runSyncInBackground = func(l *SyncESLogic, task func()) {
		utils.SafeGo(l.ZeroLogger, constants.SAFE_GO_SYNC_ES_DATA, func() {
			task()
			close(backgroundDone)
		})
	}
	t.Cleanup(func() {
		syncArticlesToESFunc = fake.sync
		runSyncInBackground = originalDispatch
	})

	resp, err := logic.SyncES(&types.SyncESReq{})
	if err != nil || resp == nil {
		t.Fatalf("触发同步应立即返回: %+v, %v", resp, err)
	}

	close(release)
	<-backgroundDone
}
