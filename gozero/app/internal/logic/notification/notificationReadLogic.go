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

// NotificationReadLogic 标记指定通知已读的接口逻辑对象
type NotificationReadLogic struct {
	ctx    context.Context
	svcCtx *svc.ServiceContext
	*utils.ZeroLogger
}

// 标记通知已读
func NewNotificationReadLogic(ctx context.Context, svcCtx *svc.ServiceContext) *NotificationReadLogic {
	return &NotificationReadLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

// NotificationRead 标记指定通知已读，并通过实时广播同步用户全部在线连接
func (l *NotificationReadLogic) NotificationRead(req *types.NotificationReadReq) (resp *types.NotificationReadResp, err error) {
	if l.svcCtx.UserNotificationsModel == nil {
		return nil, exceptions.NewInternalServerErrorSame(constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	service := NewNotificationService(
		l.svcCtx.UserNotificationsModel, l.svcCtx.SpringClient, l.svcCtx.RealtimeBus, l.svcCtx.RealtimeDispatcher, l.ZeroLogger,
	)
	updated, unreadCount, _, err := service.MarkIDsRead(l.ctx, req.UserId, req.NotificationIds)
	if err != nil {
		return nil, exceptions.NewInternalServerError(constants.NOTIFICATION_READ_FAILED_ERROR, err.Error())
	}
	return &types.NotificationReadResp{Updated: updated, UnreadCount: unreadCount}, nil
}
