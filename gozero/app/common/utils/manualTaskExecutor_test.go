package utils

import (
	"sync/atomic"
	"testing"
	"time"
)

// TestManualTaskExecutorBoundsConcurrencyAndDrain 校验槽位上限拒绝、Drain 有界等待在途任务与关闭后拒绝新任务
func TestManualTaskExecutorBoundsConcurrencyAndDrain(t *testing.T) {
	executor := NewManualTaskExecutor(nil, 0)
	if executor == nil {
		t.Fatal("默认上限构造失败")
	}
	var nilExec *ManualTaskExecutor
	if err := nilExec.Submit("nil", func() {}); err == nil {
		t.Fatal("nil 执行器提交应返回错误")
	}
	if err := executor.Submit("nil-task", nil); err == nil {
		t.Fatal("空任务提交应返回错误")
	}

	limited := NewManualTaskExecutor(nil, 2)
	started := make(chan struct{}, 4)
	release := make(chan struct{})
	var finished atomic.Int32
	for i := 0; i < 2; i++ {
		if err := limited.Submit("slot-holder", func() {
			started <- struct{}{}
			<-release
			finished.Add(1)
		}); err != nil {
			t.Fatalf("占满槽位前应提交成功: %v", err)
		}
	}
	for i := 0; i < 2; i++ {
		select {
		case <-started:
		case <-time.After(time.Second):
			t.Fatal("后台任务未启动")
		}
	}
	if err := limited.Submit("overflow", func() { t.Error("超额任务不应执行") }); err == nil {
		t.Fatal("槽位已满时应立即拒绝新任务")
	}

	close(release)
	if !limited.Drain(time.Second) {
		t.Fatal("在途任务已完成，Drain 应返回 true")
	}
	if finished.Load() != 2 {
		t.Fatalf("已完成任务计数不符: %d", finished.Load())
	}
	if err := limited.Submit("after-close", func() {}); err == nil {
		t.Fatal("Drain 后不应再接收新任务")
	}
	if !limited.Drain(10 * time.Millisecond) {
		t.Fatal("空在途任务重复 Drain 应立即成功")
	}
}

// TestManualTaskExecutorReleasesSlotOnPanicAndDrainTimeout 校验任务 panic 释放槽位以及 Drain 超时返回 false
func TestManualTaskExecutorReleasesSlotOnPanicAndDrainTimeout(t *testing.T) {
	executor := NewManualTaskExecutor(nil, 1)
	panicked := make(chan struct{})
	if err := executor.Submit("panic-task", func() {
		defer close(panicked)
		panic("task boom")
	}); err != nil {
		t.Fatalf("提交 panic 任务失败: %v", err)
	}
	<-panicked
	if !executor.Drain(time.Second) {
		t.Fatal("panic 后任务计数应归零")
	}

	release := make(chan struct{})
	released := make(chan struct{})
	executor2 := NewManualTaskExecutor(nil, 1)
	running := make(chan struct{})
	if err := executor2.Submit("blocking", func() {
		close(running)
		<-release
		close(released)
	}); err != nil {
		t.Fatalf("提交阻塞任务失败: %v", err)
	}
	<-running
	if executor2.Drain(30 * time.Millisecond) {
		close(release)
		<-released
		t.Fatal("在途任务未结束且超时，Drain 应返回 false")
	}
	close(release)
	<-released
	if !executor2.Drain(time.Second) {
		t.Fatal("阻塞任务释放后 Drain 应成功")
	}
	if !(*ManualTaskExecutor)(nil).Drain(time.Millisecond) {
		t.Fatal("nil 执行器 Drain 应安全返回 true")
	}
}
