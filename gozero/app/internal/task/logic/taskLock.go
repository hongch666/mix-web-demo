package logic

import (
	"context"
	"fmt"
	"sync"
	"time"

	"app/common/constants"
	commonredis "app/common/redis"
	"app/common/utils"
	"app/internal/svc"
)

// ManualTaskLockWaitTimeout 手动任务等待本地与分布式锁的总上限，单元测试可按需缩短等待时间
var ManualTaskLockWaitTimeout = constants.LOCK_TASK_MANUAL_WAIT_TIMEOUT

// 心跳续期默认间隔上限，测试可缩短以快速触发续期校验
var taskLockHeartbeatInterval = constants.LOCK_TASK_HEARTBEAT_INTERVAL

// 进程内按 lockKey 维护容量为 1 的信号量，保证同进程内相同任务先串行再竞争 Redis 锁
var localTaskLocks sync.Map

// localTaskLockSemaphore 返回指定 lockKey 对应的进程内互斥信号量
func localTaskLockSemaphore(lockKey string) chan struct{} {
	actual, _ := localTaskLocks.LoadOrStore(lockKey, make(chan struct{}, 1))
	return actual.(chan struct{})
}

// RunWithTaskLock 在进程内互斥与 Redis 分布式锁保护下执行手动任务，等待总时长有上限，持锁期间心跳续期并安全释放锁
func RunWithTaskLock(ctx context.Context, svcCtx *svc.ServiceContext, lockKey string, lockExpire int64, waitTimeout time.Duration, task func(context.Context) error) error {
	if svcCtx == nil || svcCtx.InfrastructureContext == nil || svcCtx.RedisClient == nil {
		return fmt.Errorf(constants.TASK_MANUAL_LOCK_UNAVAILABLE_ERROR, lockKey)
	}
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}

	acquireCtx, cancelAcquire := context.WithTimeout(ctx, waitTimeout)
	defer cancelAcquire()
	localSem := localTaskLockSemaphore(lockKey)
	select {
	case localSem <- struct{}{}:
		defer func() { <-localSem }()
	case <-acquireCtx.Done():
		return fmt.Errorf(constants.TASK_MANUAL_LOCK_ACQUIRE_FAILED, lockKey, acquireCtx.Err())
	}

	lock := commonredis.NewDistributedLock(svcCtx.RedisClient)
	lockValue, err := lock.Lock(acquireCtx, lockKey, lockExpire)
	if err != nil {
		return fmt.Errorf(constants.TASK_MANUAL_LOCK_ACQUIRE_FAILED, lockKey, err)
	}

	execCtx, cancelExec := context.WithTimeout(ctx, constants.LOCK_TASK_MANUAL_EXEC_TIMEOUT)
	defer cancelExec()
	return WithTaskLockHeartbeat(execCtx, lock, lockKey, lockValue, lockExpire, logger, task)
}

// WithTaskLockHeartbeat 在已持有的分布式锁上运行心跳续期执行任务，返回、异常或 panic 时均先停止续期再用独立上下文释放锁
func WithTaskLockHeartbeat(ctx context.Context, lock *commonredis.DistributedLock, lockKey, lockValue string, lockExpire int64, logger *utils.ZeroLogger, task func(context.Context) error) (err error) {
	heartbeatCtx, stopHeartbeat := context.WithCancel(ctx)
	heartbeatDone := make(chan struct{})
	utils.SafeGo(logger, constants.SAFE_GO_TASK_LOCK_RENEW, func() {
		defer close(heartbeatDone)
		runTaskLockHeartbeat(heartbeatCtx, lock, lockKey, lockValue, lockExpire, logger)
	})

	defer func() {
		if recovered := recover(); recovered != nil {
			err = fmt.Errorf(constants.TASK_LOCK_EXEC_PANIC_ERROR, lockKey, recovered)
			if logger != nil {
				logger.Error(err.Error())
			}
		}
		stopHeartbeat()
		<-heartbeatDone
		unlockCtx, cancelUnlock := context.WithTimeout(context.WithoutCancel(ctx), constants.LOCK_TASK_UNLOCK_TIMEOUT)
		defer cancelUnlock()
		released, unlockErr := lock.Unlock(unlockCtx, lockKey, lockValue)
		if logger == nil {
			return
		}
		if unlockErr != nil {
			logger.Error(fmt.Sprintf(constants.REDIS_LOCK_RELEASE_ERROR, unlockErr))
			return
		}
		if released {
			logger.Info(fmt.Sprintf(constants.REDIS_LOCK_RELEASE_SUCCESS, lockKey))
		} else {
			logger.Info(fmt.Sprintf(constants.REDIS_LOCK_RELEASE_FAIL, lockKey))
		}
	}()

	return task(ctx)
}

// runTaskLockHeartbeat 按固定间隔执行 Lua 持有者校验续期直到上下文取消
func runTaskLockHeartbeat(ctx context.Context, lock *commonredis.DistributedLock, lockKey, lockValue string, lockExpire int64, logger *utils.ZeroLogger) {
	maxInterval := taskLockHeartbeatInterval
	if maxInterval <= 0 {
		maxInterval = constants.LOCK_TASK_HEARTBEAT_INTERVAL
	}
	interval := time.Duration(lockExpire) * time.Second / 3
	if interval <= 0 || interval > maxInterval {
		interval = maxInterval
	}
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			renewCtx, cancelRenew := context.WithTimeout(ctx, constants.LOCK_TASK_UNLOCK_TIMEOUT)
			ok, err := lock.RenewLock(renewCtx, lockKey, lockValue, lockExpire)
			cancelRenew()
			if logger == nil {
				continue
			}
			if err != nil {
				logger.Error(err.Error())
			} else if !ok {
				logger.Warning(fmt.Sprintf(constants.REDIS_LOCK_RENEW_LOST_WARNING, lockKey))
			}
		}
	}
}
