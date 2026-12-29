package utils

import (
	"fmt"
	"sync"
	"time"

	"app/common/constants"
)

// ManualTaskExecutor 手动任务后台执行器，限制最大并发槽位并跟踪在途任务以支持停机有界等待
type ManualTaskExecutor struct {
	logger *ZeroLogger
	slots  chan struct{}
	mu     sync.Mutex
	wg     sync.WaitGroup
	closed bool
}

// NewManualTaskExecutor 创建手动任务执行器，maxConcurrent 非正数时使用默认并发上限
func NewManualTaskExecutor(logger *ZeroLogger, maxConcurrent int) *ManualTaskExecutor {
	if maxConcurrent <= 0 {
		maxConcurrent = constants.MANUAL_TASK_MAX_CONCURRENT
	}
	return &ManualTaskExecutor{
		logger: logger,
		slots:  make(chan struct{}, maxConcurrent),
	}
}

// Submit 非阻塞提交后台任务，槽位已满或已关闭时立即返回错误；任务通过 SafeGo 执行并保证释放槽位与在途计数
func (e *ManualTaskExecutor) Submit(name string, task func()) error {
	if e == nil || task == nil {
		return fmt.Errorf(constants.TASK_MANUAL_EXECUTOR_BUSY_ERROR, name)
	}
	e.mu.Lock()
	if e.closed {
		e.mu.Unlock()
		return fmt.Errorf(constants.TASK_MANUAL_EXECUTOR_BUSY_ERROR, name)
	}
	select {
	case e.slots <- struct{}{}:
	default:
		e.mu.Unlock()
		return fmt.Errorf(constants.TASK_MANUAL_EXECUTOR_BUSY_ERROR, name)
	}
	e.wg.Add(1)
	e.mu.Unlock()

	SafeGo(e.logger, name, func() {
		defer e.wg.Done()
		defer func() { <-e.slots }()
		task()
	})
	return nil
}

// Drain 标记执行器关闭拒绝新任务，并在 timeout 内等待在途任务完成，超时记录告警并返回 false
func (e *ManualTaskExecutor) Drain(timeout time.Duration) bool {
	if e == nil {
		return true
	}
	e.mu.Lock()
	e.closed = true
	e.mu.Unlock()

	done := make(chan struct{})
	SafeGo(e.logger, "manual-task-drain-wait", func() {
		e.wg.Wait()
		close(done)
	})

	timer := time.NewTimer(timeout)
	defer timer.Stop()
	select {
	case <-done:
		return true
	case <-timer.C:
		if e.logger != nil {
			e.logger.Warning(fmt.Sprintf(constants.TASK_MANUAL_DRAIN_TIMEOUT_WARNING, timeout))
		}
		return false
	}
}
