package notification

import (
	"context"
	"errors"
	"testing"

	"app/internal/testkit"
	"app/internal/types"
)

// TestNotificationReadMarksIDsAndReturnsUnread 校验指定通知已读参数透传与响应结果
func TestNotificationReadMarksIDsAndReturnsUnread(t *testing.T) {
	model := &testkit.NotificationModelFake{
		MarkIDsUpdated: 2,
		MarkIDsUnread:  3,
		MarkIDsResult:  []uint64{11, 12},
	}
	svcCtx := testkit.NewNotificationTestContext(t, model)
	logic := NewNotificationReadLogic(context.Background(), svcCtx)

	response, err := logic.NotificationRead(&types.NotificationReadReq{
		UserId: 7, NotificationIds: []uint64{11, 12},
	})
	if err != nil {
		t.Fatalf("标记通知已读失败: %v", err)
	}
	if response == nil || response.Updated != 2 || response.UnreadCount != 3 {
		t.Fatalf("已读响应不正确: %+v", response)
	}
	if model.MarkIDsUserID != 7 || len(model.MarkIDsIDs) != 2 || model.MarkIDsIDs[0] != 11 || model.MarkIDsIDs[1] != 12 {
		t.Fatalf("已读参数不正确: user=%d ids=%v", model.MarkIDsUserID, model.MarkIDsIDs)
	}
}

// TestNotificationReadReportsFailure 校验已读更新失败或模型缺失时返回错误
func TestNotificationReadReportsFailure(t *testing.T) {
	t.Run("更新失败", func(t *testing.T) {
		model := &testkit.NotificationModelFake{MarkIDsErr: errors.New("update failed")}
		svcCtx := testkit.NewNotificationTestContext(t, model)
		logic := NewNotificationReadLogic(context.Background(), svcCtx)

		response, err := logic.NotificationRead(&types.NotificationReadReq{UserId: 7, NotificationIds: []uint64{11}})
		if err == nil || response != nil {
			t.Fatalf("更新失败应返回错误: %+v, %v", response, err)
		}
	})

	t.Run("模型未初始化", func(t *testing.T) {
		svcCtx := testkit.NewNotificationTestContext(t, nil)
		logic := NewNotificationReadLogic(context.Background(), svcCtx)

		response, err := logic.NotificationRead(&types.NotificationReadReq{UserId: 7, NotificationIds: []uint64{11}})
		if err == nil || response != nil {
			t.Fatalf("模型缺失应返回错误: %+v, %v", response, err)
		}
	})
}
