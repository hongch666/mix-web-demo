package logic

import (
	"context"
	"fmt"
	"time"

	"app/common/constants"
	commonredis "app/common/redis"
	"app/common/utils"
	"app/internal/svc"
)

// ManualTaskLockWaitTimeout 手动任务等待分布式锁的上限，单元测试可按需缩短等待时间
var ManualTaskLockWaitTimeout = constants.LOCK_TASK_MANUAL_WAIT_TIMEOUT

// RunWithTaskLock 在 Redis 分布式锁保护下执行手动触发任务，锁等待有上限，锁不可用或获取失败时返回明确错误
func RunWithTaskLock(ctx context.Context, svcCtx *svc.ServiceContext, lockKey string, lockExpire int64, waitTimeout time.Duration, task func() error) error {
	if svcCtx == nil || svcCtx.InfrastructureContext == nil || svcCtx.RedisClient == nil {
		return fmt.Errorf(constants.TASK_MANUAL_LOCK_UNAVAILABLE_ERROR, lockKey)
	}
	var logger *utils.ZeroLogger
	if svcCtx.Logger != nil {
		logger = svcCtx.Logger.WithContext(ctx)
	}
	lock := commonredis.NewDistributedLock(svcCtx.RedisClient)
	lockCtx, cancel := context.WithTimeout(ctx, waitTimeout)
	defer cancel()
	lockValue, err := lock.Lock(lockCtx, lockKey, lockExpire)
	if err != nil {
		return fmt.Errorf(constants.TASK_MANUAL_LOCK_ACQUIRE_FAILED, lockKey, err)
	}
	defer func() {
		released, unlockErr := lock.Unlock(context.WithoutCancel(ctx), lockKey, lockValue)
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
	return task()
}
