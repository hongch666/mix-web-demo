// Code scaffolded by goctl. Safe to edit.

package notification

import (
	"context"
	"encoding/json"
	"sync"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"

	"app/internal/svc"
	"app/internal/types"
	"app/model/userNotifications"
)

type NotificationListLogic struct {
	ctx    context.Context
	svcCtx *svc.ServiceContext
	*utils.ZeroLogger
}

// 获取通知列表
func NewNotificationListLogic(ctx context.Context, svcCtx *svc.ServiceContext) *NotificationListLogic {
	return &NotificationListLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

func (l *NotificationListLogic) NotificationList(req *types.NotificationListReq) (resp *types.NotificationListResp, err error) {
	if l.svcCtx.UserNotificationsModel == nil {
		return nil, exceptions.NewInternalServerErrorSame(constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	limit := req.Limit
	if limit == 0 {
		limit = constants.NOTIFICATION_DEFAULT_PAGE_SIZE
	}
	var rows []*userNotifications.UserNotifications
	var hasMore bool
	var unreadCount int64
	var listErr, unreadErr error
	var wait sync.WaitGroup
	wait.Add(2)
	go func() {
		defer wait.Done()
		rows, hasMore, listErr = l.svcCtx.UserNotificationsModel.List(l.ctx, req.UserId, req.BeforeSeq, limit)
	}()
	go func() {
		defer wait.Done()
		unreadCount, unreadErr = l.svcCtx.UserNotificationsModel.UnreadCount(l.ctx, req.UserId)
	}()
	wait.Wait()
	if listErr != nil {
		return nil, exceptions.NewInternalServerError(constants.NOTIFICATION_LIST_FAILED_ERROR, listErr.Error())
	}
	if unreadErr != nil {
		return nil, exceptions.NewInternalServerError(constants.NOTIFICATION_UNREAD_COUNT_FAILED_ERROR, unreadErr.Error())
	}
	items := make([]types.NotificationListItem, 0, len(rows))
	for _, row := range rows {
		var payload notificationPayload
		if err := json.Unmarshal([]byte(row.Payload), &payload); err != nil {
			return nil, exceptions.NewInternalServerError(constants.NOTIFICATION_PAYLOAD_INVALID_ERROR, err.Error())
		}
		items = append(items, types.NotificationListItem{
			Id: row.Id, Seq: row.UserSeq, Type: row.Type,
			ArticleId: payload.ArticleID, Title: payload.Title,
			AuthorId: payload.AuthorID, AuthorName: payload.AuthorName,
			PublishedAt: payload.PublishedAt, IsRead: row.IsRead != 0,
			CreatedAt: row.CreatedAt.Format(constants.DateTimeFormat),
		})
	}
	var nextCursor uint64
	if len(rows) > 0 {
		nextCursor = rows[len(rows)-1].UserSeq
	}
	return &types.NotificationListResp{Items: items, HasMore: hasMore, NextCursor: nextCursor, UnreadCount: unreadCount}, nil
}

type notificationPayload struct {
	ArticleID   int64  `json:"article_id"`
	AuthorID    int64  `json:"author_id"`
	AuthorName  string `json:"author_name"`
	Title       string `json:"title"`
	PublishedAt string `json:"published_at"`
}
