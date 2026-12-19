package notification

import (
	"context"
	"errors"
	"testing"

	"app/internal/testkit"
	"app/internal/types"
)

// TestNotificationReadAllMarksThroughBoundary 校验全部已读边界透传与响应结果
func TestNotificationReadAllMarksThroughBoundary(t *testing.T) {
	maxSeq := uint64(12)
	model := &testkit.NotificationModelFake{
		MarkThroughUpdated:  5,
		MarkThroughUnread:   0,
		MarkThroughBoundary: 12,
	}
	svcCtx := testkit.NewNotificationTestContext(t, model)
	logic := NewNotificationReadAllLogic(context.Background(), svcCtx)

	response, err := logic.NotificationReadAll(&types.NotificationReadAllReq{UserId: 7, MaxSeq: &maxSeq})
	if err != nil {
		t.Fatalf("标记全部通知已读失败: %v", err)
	}
	if response == nil || response.Updated != 5 || response.UnreadCount != 0 {
		t.Fatalf("全部已读响应不正确: %+v", response)
	}
	if model.MarkThroughUserID != 7 || model.MarkThroughMaxSeq == nil || *model.MarkThroughMaxSeq != 12 {
		t.Fatalf("全部已读参数不正确: user=%d maxSeq=%v", model.MarkThroughUserID, model.MarkThroughMaxSeq)
	}
}

// TestNotificationReadAllReportsFailure 校验全部已读失败或模型缺失时返回错误
func TestNotificationReadAllReportsFailure(t *testing.T) {
	t.Run("更新失败", func(t *testing.T) {
		model := &testkit.NotificationModelFake{MarkThroughErr: errors.New("update failed")}
		svcCtx := testkit.NewNotificationTestContext(t, model)
		logic := NewNotificationReadAllLogic(context.Background(), svcCtx)

		response, err := logic.NotificationReadAll(&types.NotificationReadAllReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("更新失败应返回错误: %+v, %v", response, err)
		}
	})

	t.Run("模型未初始化", func(t *testing.T) {
		svcCtx := testkit.NewNotificationTestContext(t, nil)
		logic := NewNotificationReadAllLogic(context.Background(), svcCtx)

		response, err := logic.NotificationReadAll(&types.NotificationReadAllReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("模型缺失应返回错误: %+v, %v", response, err)
		}
	})
}
