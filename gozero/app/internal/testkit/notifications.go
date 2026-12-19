package testkit

import (
	"context"
	"testing"

	commontestkit "app/common/testkit"
	"app/internal/svc"
	"app/model/userNotifications"
)

// NotificationModelFake 用户通知模型的内存替身，记录列表/未读/已读查询参数并返回预置结果
type NotificationModelFake struct {
	userNotifications.UserNotificationsModel
	Rows    []*userNotifications.UserNotifications
	HasMore bool

	ListUserID    int64
	ListBeforeSeq *uint64
	ListLimit     int
	ListErr       error

	Unread           int64
	UnreadUserID     int64
	UnreadCountError error

	MarkIDsUpdated int64
	MarkIDsUnread  int64
	MarkIDsResult  []uint64
	MarkIDsErr     error
	MarkIDsUserID  int64
	MarkIDsIDs     []uint64

	MarkThroughUpdated  int64
	MarkThroughUnread   int64
	MarkThroughBoundary uint64
	MarkThroughErr      error
	MarkThroughUserID   int64
	MarkThroughMaxSeq   *uint64
}

// List 记录列表查询条件并返回预置的通知列表、是否还有更多与错误
func (m *NotificationModelFake) List(
	_ context.Context,
	userID int64,
	beforeSeq *uint64,
	limit int,
) ([]*userNotifications.UserNotifications, bool, error) {
	m.ListUserID = userID
	m.ListBeforeSeq = beforeSeq
	m.ListLimit = limit
	return m.Rows, m.HasMore, m.ListErr
}

// UnreadCount 记录未读数查询用户并返回预置未读数或错误
func (m *NotificationModelFake) UnreadCount(_ context.Context, userID int64) (int64, error) {
	m.UnreadUserID = userID
	return m.Unread, m.UnreadCountError
}

// MarkIDsRead 记录单条已读参数并返回预置更新数量、未读数与更新 ID
func (m *NotificationModelFake) MarkIDsRead(
	_ context.Context,
	userID int64,
	ids []uint64,
) (int64, int64, []uint64, error) {
	m.MarkIDsUserID = userID
	m.MarkIDsIDs = append([]uint64(nil), ids...)
	return m.MarkIDsUpdated, m.MarkIDsUnread, m.MarkIDsResult, m.MarkIDsErr
}

// MarkReadThrough 记录全部已读边界并返回预置更新数量、未读数与边界
func (m *NotificationModelFake) MarkReadThrough(
	_ context.Context,
	userID int64,
	maxSeq *uint64,
) (int64, int64, uint64, error) {
	m.MarkThroughUserID = userID
	m.MarkThroughMaxSeq = maxSeq
	return m.MarkThroughUpdated, m.MarkThroughUnread, m.MarkThroughBoundary, m.MarkThroughErr
}

// NewNotificationTestContext 组装带通知模型替身与空实时 Hub 的最小 ServiceContext
func NewNotificationTestContext(
	t *testing.T,
	model userNotifications.UserNotificationsModel,
) *svc.ServiceContext {
	t.Helper()
	logger := commontestkit.NewTestLogger(t)
	return &svc.ServiceContext{
		ModelContext:  &svc.ModelContext{UserNotificationsModel: model},
		HubContext:    &svc.HubContext{},
		ClientContext: &svc.ClientContext{},
		LoggerContext: &svc.LoggerContext{Logger: logger},
	}
}
