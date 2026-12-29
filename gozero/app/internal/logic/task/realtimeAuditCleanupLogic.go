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

// RealtimeAuditCleanupLogic 处理手动触发连接审计超时清理任务的接口逻辑对象
type RealtimeAuditCleanupLogic struct {
	ctx    context.Context
	svcCtx *svc.ServiceContext
	*utils.ZeroLogger
}

// NewRealtimeAuditCleanupLogic 创建手动触发连接审计超时清理任务逻辑对象
func NewRealtimeAuditCleanupLogic(ctx context.Context, svcCtx *svc.ServiceContext) *RealtimeAuditCleanupLogic {
	return &RealtimeAuditCleanupLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

// cleanupRealtimeAuditFunc 后台清理实现，抽为变量便于单元测试注入替身
var cleanupRealtimeAuditFunc = logic.CleanupExpiredConnections

// runRealtimeAuditCleanupInBackground 通过有界手动任务执行器提交后台清理，满槽或关闭时返回繁忙错误，抽为变量便于测试替换
var runRealtimeAuditCleanupInBackground = func(l *RealtimeAuditCleanupLogic, task func()) error {
	if l.svcCtx == nil || l.svcCtx.RuntimeContext == nil || l.svcCtx.ManualTaskExecutor == nil {
		return fmt.Errorf(constants.TASK_MANUAL_EXECUTOR_BUSY_ERROR, constants.SAFE_GO_REALTIME_AUDIT_CLEANUP)
	}
	return l.svcCtx.ManualTaskExecutor.Submit(constants.SAFE_GO_REALTIME_AUDIT_CLEANUP, task)
}

// RealtimeAuditCleanup 处理手动触发连接审计超时清理任务，捕获请求链路上下文后在有界执行器中异步执行并立即返回
func (l *RealtimeAuditCleanupLogic) RealtimeAuditCleanup(req *types.RealtimeAuditCleanupReq) (resp *types.RealtimeAuditCleanupResp, err error) {
	l.Info(constants.TASK_REALTIME_AUDIT_CLEANUP_STARTED_MESSAGE)

	// 请求 ctx 在 handler 返回后会被取消，启动后台任务前捕获携带链路值的脱离取消上下文
	taskContext := context.Background()
	if l.ctx != nil {
		taskContext = context.WithoutCancel(l.ctx)
	}
	submitErr := runRealtimeAuditCleanupInBackground(l, func() {
		startedAt := time.Now()
		status := constants.RESULT_SUCCESS
		errorMessage := ""
		if cleanupErr := logic.RunWithTaskLock(taskContext, l.svcCtx, constants.LOCK_TASK_REALTIME_AUDIT_CLEANUP,
			constants.LOCK_TASK_REALTIME_AUDIT_CLEANUP_EXPIRE, logic.ManualTaskLockWaitTimeout, func(execCtx context.Context) error {
				return cleanupRealtimeAuditFunc(execCtx, l.svcCtx)
			}); cleanupErr != nil {
			status = constants.RESULT_FAILURE
			errorMessage = cleanupErr.Error()
			l.Error(fmt.Sprintf(constants.REALTIME_AUDIT_CLEANUP_FAIL, cleanupErr))
		} else {
			l.Info(constants.TASK_REALTIME_AUDIT_CLEANUP_COMPLETED_MESSAGE)
		}
		finishedAt := time.Now()
		taskRecord := mq.TaskRunRecordMessage{
			Service:      constants.InternalTokenServiceName,
			TaskName:     constants.TASK_REALTIME_AUDIT_CLEANUP_NAME,
			TriggerType:  constants.TASK_TRIGGER_MANUAL,
			Status:       status,
			StartedAt:    startedAt.UTC().Format(time.RFC3339Nano),
			FinishedAt:   finishedAt.UTC().Format(time.RFC3339Nano),
			DurationMs:   finishedAt.Sub(startedAt).Milliseconds(),
			ErrorMessage: errorMessage,
			Detail: map[string]any{
				"staleAfterMinutes": int(constants.RealtimeAuditStaleAfter / time.Minute),
			},
		}
		if l.svcCtx != nil && l.svcCtx.InfrastructureContext != nil && l.svcCtx.RabbitMQPublisher != nil {
			if publishErr := publishTaskRunRecordFunc(l.svcCtx.RabbitMQPublisher, taskRecord); publishErr != nil {
				l.Error(fmt.Sprintf(constants.TASK_RUN_RECORD_PUBLISH_FAILED, publishErr))
			}
		}
	})
	if submitErr != nil {
		l.Error(fmt.Sprintf(constants.REALTIME_AUDIT_CLEANUP_FAIL, submitErr))
		return nil, exceptions.NewBusinessErrorSame(constants.HttpTooManyRequests, submitErr.Error())
	}

	return &types.RealtimeAuditCleanupResp{}, nil
}
