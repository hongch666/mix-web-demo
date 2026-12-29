package svc

import (
	"context"
	"runtime"
	"testing"
	"time"

	"app/internal/config"

	"github.com/robfig/cron/v3"
)

// RegisterTaskScheduler 应在 RuntimeContext 存在时写入调度器，由 Close 统一停止
func TestRegisterTaskSchedulerStoresScheduler(t *testing.T) {
	scheduler := cron.New()
	ctx := &ServiceContext{RuntimeContext: &RuntimeContext{}}

	ctx.RegisterTaskScheduler(scheduler)

	if ctx.RuntimeContext.TaskScheduler != scheduler {
		t.Fatal("调度器未注册到 RuntimeContext")
	}
	ctx.Close()
}

// 空上下文注册调度器必须静默忽略，避免半填充的测试上下文 panic
func TestRegisterTaskSchedulerIgnoresNilRuntimeContext(t *testing.T) {
	ctx := &ServiceContext{}
	ctx.RegisterTaskScheduler(cron.New())

	var nilCtx *ServiceContext
	nilCtx.RegisterTaskScheduler(cron.New())

	if ctx.RuntimeContext != nil && ctx.RuntimeContext.TaskScheduler != nil {
		t.Fatal("缺少 RuntimeContext 时不应注册调度器")
	}
}

type fakeGRPCServerCloser struct {
	calls int
}

func (f *fakeGRPCServerCloser) Close() {
	f.calls++
}

// ServiceContext.Close 应停止挂载在 RuntimeContext 上的 gRPC 服务端并置空字段，重复 Close 不重复停止
func TestServiceContextCloseStopsGRPCServerOnce(t *testing.T) {
	closer := &fakeGRPCServerCloser{}
	ctx := &ServiceContext{RuntimeContext: &RuntimeContext{GRPCServer: closer}}
	ctx.Close()
	ctx.Close()
	if closer.calls != 1 {
		t.Fatalf("gRPC 服务端应只被关闭一次，实际 %d 次", closer.calls)
	}
}

// TestServiceContextCloseDrainsManualTasksBeforeInfraClose 校验 Close 在释放基础设施前等待在途手动任务结束
func TestServiceContextCloseDrainsManualTasksBeforeInfraClose(t *testing.T) {
	cancelCalled := make(chan struct{})
	runtimeCtx := newRuntimeContext(context.Background(), func() { close(cancelCalled) }, config.Config{}, nil)
	if runtimeCtx.ManualTaskExecutor == nil {
		t.Fatal("newRuntimeContext 应装配手动任务执行器")
	}
	sc := &ServiceContext{RuntimeContext: runtimeCtx, InfrastructureContext: &InfrastructureContext{}}

	started := make(chan struct{})
	release := make(chan struct{})
	finished := make(chan struct{})
	if err := runtimeCtx.ManualTaskExecutor.Submit("inflight", func() {
		close(started)
		<-release
		close(finished)
	}); err != nil {
		t.Fatalf("提交在途任务失败: %v", err)
	}
	<-started

	closed := make(chan struct{})
	go func() {
		sc.Close()
		close(closed)
	}()

	<-cancelCalled
	deadline := time.Now().Add(2 * time.Second)
	for {
		if err := runtimeCtx.ManualTaskExecutor.Submit("probe-close-state", func() {}); err != nil {
			break
		}
		if time.Now().After(deadline) {
			close(release)
			t.Fatal("Drain 未及时进入关闭状态")
		}
		runtime.Gosched()
	}
	select {
	case <-closed:
		close(release)
		t.Fatal("在途任务未完成前 Close 不应结束")
	default:
	}
	close(release)
	<-finished
	select {
	case <-closed:
	case <-time.After(2 * time.Second):
		t.Fatal("任务完成后 Close 未正常返回")
	}
}
