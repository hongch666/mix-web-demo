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

// NotificationUnreadCountLogic 获取通知未读数的接口逻辑对象
type NotificationUnreadCountLogic struct {
	ctx    context.Context
	svcCtx *svc.ServiceContext
	*utils.ZeroLogger
}

// 获取通知未读数
func NewNotificationUnreadCountLogic(ctx context.Context, svcCtx *svc.ServiceContext) *NotificationUnreadCountLogic {
	return &NotificationUnreadCountLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

// NotificationUnreadCount 查询当前用户的通知未读数
func (l *NotificationUnreadCountLogic) NotificationUnreadCount(req *types.NotificationUnreadCountReq) (resp *types.NotificationUnreadCountResp, err error) {
	if l.svcCtx.UserNotificationsModel == nil {
		return nil, exceptions.NewInternalServerErrorSame(constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	count, err := l.svcCtx.UserNotificationsModel.UnreadCount(l.ctx, req.UserId)
	if err != nil {
		return nil, exceptions.NewInternalServerError(constants.NOTIFICATION_UNREAD_COUNT_FAILED_ERROR, err.Error())
	}
	return &types.NotificationUnreadCountResp{UnreadCount: count}, nil
}
