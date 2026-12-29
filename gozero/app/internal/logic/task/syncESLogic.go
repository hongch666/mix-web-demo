// Code scaffolded by goctl. Safe to edit.

package task

import (
	"context"
	"fmt"
	"time"

	"app/common/constants"
	"app/common/exceptions"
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

// runSyncInBackground 通过有界手动任务执行器提交后台任务，满槽或关闭时返回繁忙错误，抽为变量便于测试替换执行方式
var runSyncInBackground = func(l *SyncESLogic, task func()) error {
	if l.svcCtx == nil || l.svcCtx.RuntimeContext == nil || l.svcCtx.ManualTaskExecutor == nil {
		return fmt.Errorf(constants.TASK_MANUAL_EXECUTOR_BUSY_ERROR, constants.SAFE_GO_SYNC_ES_DATA)
	}
	return l.svcCtx.ManualTaskExecutor.Submit(constants.SAFE_GO_SYNC_ES_DATA, task)
}

// publishTaskRunRecordFunc 任务执行记录投递函数，抽为变量便于单元测试捕获任务记录
var publishTaskRunRecordFunc = mq.PublishTaskRunRecord

// SyncES 处理手动触发同步 ES 任务接口请求，忽略请求体并在有界后台执行器中执行对账兜底同步后立即返回成功
func (l *SyncESLogic) SyncES(_ *types.SyncESReq) (resp *types.SyncESResp, err error) {
	l.Info(constants.TASK_SYNC_ES_STARTED_MESSAGE)

	// 请求 ctx 在 handler 返回后会被取消，启动后台任务前捕获携带链路值的脱离取消上下文
	taskCtx := context.Background()
	if l.ctx != nil {
		taskCtx = context.WithoutCancel(l.ctx)
	}
	submitErr := runSyncInBackground(l, func() {
		startedAt := time.Now()
		status := constants.RESULT_SUCCESS
		errorMessage := ""
		if syncErr := logic.RunWithTaskLock(taskCtx, l.svcCtx, constants.LOCK_TASK_ES_SYNC,
			constants.LOCK_TASK_ES_SYNC_EXPIRE, logic.ManualTaskLockWaitTimeout, func(execCtx context.Context) error {
				return syncArticlesToESFunc(execCtx, l.svcCtx)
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
	if submitErr != nil {
		l.Error(fmt.Sprintf("%s: %v", constants.TASK_SYNC_ES_FAILED_MESSAGE, submitErr))
		return nil, exceptions.NewBusinessErrorSame(constants.HttpTooManyRequests, submitErr.Error())
	}

	return &types.SyncESResp{}, nil
}
