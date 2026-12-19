// Code scaffolded by goctl. Safe to edit.

package notification

import (
	"context"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"
	"app/internal/svc"
	"app/internal/types"
)

// NotificationReadAllLogic 标记通知序号边界内全部已读的接口逻辑对象
type NotificationReadAllLogic struct {
	ctx    context.Context
	svcCtx *svc.ServiceContext
	*utils.ZeroLogger
}

// 标记全部通知已读
func NewNotificationReadAllLogic(ctx context.Context, svcCtx *svc.ServiceContext) *NotificationReadAllLogic {
	return &NotificationReadAllLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

// NotificationReadAll 标记通知序号边界内通知已读，并广播同步用户全部在线连接
func (l *NotificationReadAllLogic) NotificationReadAll(req *types.NotificationReadAllReq) (resp *types.NotificationReadResp, err error) {
	if l.svcCtx.UserNotificationsModel == nil {
		return nil, exceptions.NewInternalServerErrorSame(constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	service := NewNotificationService(
		l.svcCtx.UserNotificationsModel, l.svcCtx.SpringClient, l.svcCtx.RealtimeBus, l.svcCtx.RealtimeDispatcher, l.ZeroLogger,
	)
	updated, unreadCount, _, err := service.MarkReadThrough(l.ctx, req.UserId, req.MaxSeq)
	if err != nil {
		return nil, exceptions.NewInternalServerError(constants.NOTIFICATION_READ_FAILED_ERROR, err.Error())
	}
	return &types.NotificationReadResp{Updated: updated, UnreadCount: unreadCount}, nil
}
