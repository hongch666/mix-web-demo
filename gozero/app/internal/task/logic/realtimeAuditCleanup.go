package logic

import (
	"context"

	"app/internal/svc"
)

// CleanupExpiredConnections 将超过保留阈值的未断开实时连接标记为 assumed_dead，供定时与手动任务共用
func CleanupExpiredConnections(ctx context.Context, svcCtx *svc.ServiceContext) error {
	if svcCtx == nil || svcCtx.HubContext == nil || svcCtx.RealtimeAudit == nil {
		return nil
	}
	return svcCtx.RealtimeAudit.MarkExpiredConnections(ctx)
}
