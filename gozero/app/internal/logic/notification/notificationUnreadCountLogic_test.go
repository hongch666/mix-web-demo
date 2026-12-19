package notification

import (
	"context"
	"errors"
	"testing"

	"app/internal/testkit"
	"app/internal/types"
)

// TestNotificationUnreadCountReturnsCount 校验通知未读数透传用户参数与模型查询结果
func TestNotificationUnreadCountReturnsCount(t *testing.T) {
	model := &testkit.NotificationModelFake{Unread: 6}
	svcCtx := testkit.NewNotificationTestContext(t, model)
	logic := NewNotificationUnreadCountLogic(context.Background(), svcCtx)

	response, err := logic.NotificationUnreadCount(&types.NotificationUnreadCountReq{UserId: 7})
	if err != nil || response == nil || response.UnreadCount != 6 {
		t.Fatalf("通知未读数结果不正确: %+v, %v", response, err)
	}
	if model.UnreadUserID != 7 {
		t.Fatalf("未读数查询用户不正确: %d", model.UnreadUserID)
	}
}

// TestNotificationUnreadCountReportsFailure 校验未读数查询失败或模型缺失时返回错误
func TestNotificationUnreadCountReportsFailure(t *testing.T) {
	t.Run("查询失败", func(t *testing.T) {
		model := &testkit.NotificationModelFake{UnreadCountError: errors.New("read failed")}
		svcCtx := testkit.NewNotificationTestContext(t, model)
		logic := NewNotificationUnreadCountLogic(context.Background(), svcCtx)

		response, err := logic.NotificationUnreadCount(&types.NotificationUnreadCountReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("查询失败应返回错误: %+v, %v", response, err)
		}
	})

	t.Run("模型未初始化", func(t *testing.T) {
		svcCtx := testkit.NewNotificationTestContext(t, nil)
		logic := NewNotificationUnreadCountLogic(context.Background(), svcCtx)

		response, err := logic.NotificationUnreadCount(&types.NotificationUnreadCountReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("模型缺失应返回错误: %+v, %v", response, err)
		}
	})
}
