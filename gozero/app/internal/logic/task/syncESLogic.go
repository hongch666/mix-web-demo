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

// 手动触发同步ES任务
func NewSyncESLogic(ctx context.Context, svcCtx *svc.ServiceContext) *SyncESLogic {
	return &SyncESLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

// syncArticleESChangesFunc 后台同步实现，抽为变量便于单元测试注入替身
var syncArticleESChangesFunc = logic.SyncArticleESChanges

// runSyncInBackground 后台执行方式，抽为变量便于单元测试控制执行时机与同步等待
var runSyncInBackground = func(l *SyncESLogic, task func()) {
	utils.SafeGo(l.ZeroLogger, constants.SAFE_GO_SYNC_ES_DATA, task)
}

// SyncES 处理手动触发同步 ES 任务接口请求，拷贝请求字段后在后台异步执行并立即返回成功
func (l *SyncESLogic) SyncES(req *types.SyncESReq) (resp *types.SyncESResp, err error) {
	l.Info(constants.TASK_SYNC_ES_STARTED_MESSAGE)

	// 拷贝请求字段，避免后台 goroutine 引用请求对象
	changeType := req.ChangeType
	ids := append([]int64(nil), req.Ids...)

	// 在后台 goroutine 中异步执行 ES 同步，立刻返回成功，携带主键时按主键精确同步，主键为空时退化为全量同步
	runSyncInBackground(l, func() {
		startedAt := time.Now()
		status := constants.RESULT_SUCCESS
		errorMessage := ""
		if syncErr := syncArticleESChangesFunc(l.svcCtx.Context, l.svcCtx, changeType, ids); syncErr != nil {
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
			Detail: map[string]any{
				"changeType": changeType,
				"idCount":    len(ids),
			},
		}
		if l.svcCtx != nil && l.svcCtx.InfrastructureContext != nil && l.svcCtx.RabbitMQPublisher != nil {
			if publishErr := mq.PublishTaskRunRecord(l.svcCtx.RabbitMQPublisher, taskRecord); publishErr != nil {
				l.Error(fmt.Sprintf(constants.TASK_RUN_RECORD_PUBLISH_FAILED, publishErr))
			}
		}
	})

	return &types.SyncESResp{}, nil
}
