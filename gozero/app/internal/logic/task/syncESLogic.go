// Code scaffolded by goctl. Safe to edit.

package task

import (
	"context"
	"fmt"
	"time"

	"app/common/constants"
	"app/common/mq"
	"app/common/utils"
	"app/internal/svc"
	"app/internal/task/logic"
	"app/internal/types"
)

// SyncESLogic 处理手动触发同步 ES 任务接口请求的逻辑对象
type SyncESLogic struct {
	ctx    context.Context
	svcCtx *svc.ServiceContext
	*utils.ZeroLogger
}

// NewSyncESLogic 创建手动触发 ES 同步任务逻辑对象
func NewSyncESLogic(ctx context.Context, svcCtx *svc.ServiceContext) *SyncESLogic {
	return &SyncESLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

// syncArticlesToESFunc 后台 ES 对账同步实现，抽为变量便于单元测试注入替身
var syncArticlesToESFunc = logic.SyncArticlesToES

// runSyncInBackground 后台执行方式，抽为变量便于单元测试控制执行时机与同步等待
var runSyncInBackground = func(l *SyncESLogic, task func()) {
	utils.SafeGo(l.ZeroLogger, constants.SAFE_GO_SYNC_ES_DATA, task)
}

// publishTaskRunRecordFunc 任务执行记录投递函数，抽为变量便于单元测试捕获任务记录
var publishTaskRunRecordFunc = mq.PublishTaskRunRecord

// SyncES 处理手动触发同步 ES 任务接口请求，忽略请求体并在后台执行对账兜底同步后立即返回成功
func (l *SyncESLogic) SyncES(_ *types.SyncESReq) (resp *types.SyncESResp, err error) {
	l.Info(constants.TASK_SYNC_ES_STARTED_MESSAGE)

	runSyncInBackground(l, func() {
		startedAt := time.Now()
		status := constants.RESULT_SUCCESS
		errorMessage := ""
		taskCtx := l.svcCtx.Context
		if taskCtx == nil {
			taskCtx = context.Background()
		}
		if syncErr := logic.RunWithTaskLock(taskCtx, l.svcCtx, constants.LOCK_TASK_ES_SYNC,
			constants.LOCK_TASK_ES_SYNC_EXPIRE, logic.ManualTaskLockWaitTimeout, func() error {
				return syncArticlesToESFunc(taskCtx, l.svcCtx)
			}); syncErr != nil {
			status = constants.RESULT_FAILURE
			errorMessage = syncErr.Error()
			l.Error(fmt.Sprintf("%s: %v", constants.TASK_SYNC_ES_FAILED_MESSAGE, syncErr))
		} else {
			l.Info(constants.TASK_SYNC_ES_COMPLETED_MESSAGE)
		}
		finishedAt := time.Now()
		taskRecord := mq.TaskRunRecordMessage{
			Service:      constants.InternalTokenServiceName,
			TaskName:     constants.TASK_ES_SYNC_NAME,
			TriggerType:  constants.TASK_TRIGGER_MANUAL,
			Status:       status,
			StartedAt:    startedAt.UTC().Format(time.RFC3339Nano),
			FinishedAt:   finishedAt.UTC().Format(time.RFC3339Nano),
			DurationMs:   finishedAt.Sub(startedAt).Milliseconds(),
			ErrorMessage: errorMessage,
		}
		if l.svcCtx != nil && l.svcCtx.InfrastructureContext != nil && l.svcCtx.RabbitMQPublisher != nil {
			if publishErr := publishTaskRunRecordFunc(l.svcCtx.RabbitMQPublisher, taskRecord); publishErr != nil {
				l.Error(fmt.Sprintf(constants.TASK_RUN_RECORD_PUBLISH_FAILED, publishErr))
			}
		}
	})

	return &types.SyncESResp{}, nil
}
