package notification

import (
	"context"
	"errors"
	"testing"
	"time"

	"app/common/constants"
	"app/internal/testkit"
	"app/internal/types"
	"app/model/userNotifications"
)

// TestNotificationListReturnsItemsAndUnreadCount 校验通知列表字段映射、分页游标、默认条数与未读数
func TestNotificationListReturnsItemsAndUnreadCount(t *testing.T) {
	createdAt := time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
	beforeSeq := uint64(20)
	model := &testkit.NotificationModelFake{
		Rows: []*userNotifications.UserNotifications{
			{
				Id: 2, UserId: 7, UserSeq: 12, Type: constants.NotificationArticlePublishedType,
				Payload:   `{"article_id":11,"author_id":5,"author_name":"作者","title":"新文章","published_at":"2026-12-19T10:00:00"}`,
				IsRead:    0,
				CreatedAt: createdAt,
			},
			{
				Id: 1, UserId: 7, UserSeq: 11, Type: constants.NotificationArticlePublishedType,
				Payload:   `{"article_id":10,"author_id":5,"author_name":"作者","title":"旧文章","published_at":"2026-12-18T10:00:00"}`,
				IsRead:    1,
				CreatedAt: createdAt.Add(-time.Hour),
			},
		},
		HasMore: true,
		Unread:  3,
	}
	svcCtx := testkit.NewNotificationTestContext(t, model)
	logic := NewNotificationListLogic(context.Background(), svcCtx)

	response, err := logic.NotificationList(&types.NotificationListReq{
		UserId: 7, BeforeSeq: &beforeSeq, Limit: 0,
	})
	if err != nil {
		t.Fatalf("查询通知列表失败: %v", err)
	}
	if response == nil || len(response.Items) != 2 || !response.HasMore || response.NextCursor != 11 || response.UnreadCount != 3 {
		t.Fatalf("通知列表响应不正确: %+v", response)
	}
	if model.ListUserID != 7 || model.ListLimit != constants.NOTIFICATION_DEFAULT_PAGE_SIZE || model.ListBeforeSeq == nil || *model.ListBeforeSeq != 20 {
		t.Fatalf("列表查询参数不正确: user=%d limit=%d before=%v", model.ListUserID, model.ListLimit, model.ListBeforeSeq)
	}
	if model.UnreadUserID != 7 {
		t.Fatalf("未读数查询用户不正确: %d", model.UnreadUserID)
	}
	first := response.Items[0]
	if first.Id != 2 || first.Seq != 12 || first.ArticleId != 11 || first.AuthorId != 5 || first.AuthorName != "作者" || first.Title != "新文章" ||
		first.IsRead || first.CreatedAt != createdAt.Format(constants.DateTimeFormat) {
		t.Fatalf("通知列表项映射不正确: %+v", first)
	}
	if !response.Items[1].IsRead {
		t.Fatalf("已读通知标记不正确: %+v", response.Items[1])
	}
}

// TestNotificationListMapsChatMessageFields 校验聊天消息通知载荷映射到发送者、消息 ID 与内容字段
func TestNotificationListMapsChatMessageFields(t *testing.T) {
	createdAt := time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
	model := &testkit.NotificationModelFake{
		Rows: []*userNotifications.UserNotifications{{
			Id: 3, UserId: 7, UserSeq: 13, Type: constants.NotificationChatMessageType,
			Payload: `{"message_id":47,"sender_id":5,"content":"你好"}`,
			IsRead:  0, CreatedAt: createdAt,
		}},
		Unread: 1,
	}
	svcCtx := testkit.NewNotificationTestContext(t, model)
	logic := NewNotificationListLogic(context.Background(), svcCtx)

	response, err := logic.NotificationList(&types.NotificationListReq{UserId: 7})
	if err != nil {
		t.Fatalf("查询聊天通知列表失败: %v", err)
	}
	if len(response.Items) != 1 {
		t.Fatalf("聊天通知列表条数不正确: %+v", response.Items)
	}
	item := response.Items[0]
	if item.Type != constants.NotificationChatMessageType || item.SenderId != 5 ||
		item.MessageId != 47 || item.Content != "你好" || item.Seq != 13 {
		t.Fatalf("聊天通知字段映射不正确: %+v", item)
	}
}

// TestNotificationListReportsQueryFailure 校验列表或未读数查询失败时返回错误
func TestNotificationListReportsQueryFailure(t *testing.T) {
	t.Run("列表查询失败", func(t *testing.T) {
		model := &testkit.NotificationModelFake{ListErr: errors.New("list failed")}
		svcCtx := testkit.NewNotificationTestContext(t, model)
		logic := NewNotificationListLogic(context.Background(), svcCtx)

		response, err := logic.NotificationList(&types.NotificationListReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("列表查询失败应返回错误: %+v, %v", response, err)
		}
	})

	t.Run("未读数查询失败", func(t *testing.T) {
		model := &testkit.NotificationModelFake{UnreadCountError: errors.New("unread failed")}
		svcCtx := testkit.NewNotificationTestContext(t, model)
		logic := NewNotificationListLogic(context.Background(), svcCtx)

		response, err := logic.NotificationList(&types.NotificationListReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("未读数查询失败应返回错误: %+v, %v", response, err)
		}
	})
}

// TestNotificationListRejectsNilModelAndInvalidPayload 校验模型缺失与通知载荷损坏均返回错误
func TestNotificationListRejectsNilModelAndInvalidPayload(t *testing.T) {
	t.Run("模型未初始化", func(t *testing.T) {
		svcCtx := testkit.NewNotificationTestContext(t, nil)
		logic := NewNotificationListLogic(context.Background(), svcCtx)

		response, err := logic.NotificationList(&types.NotificationListReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("模型缺失应返回错误: %+v, %v", response, err)
		}
	})

	t.Run("通知载荷损坏", func(t *testing.T) {
		model := &testkit.NotificationModelFake{
			Rows: []*userNotifications.UserNotifications{{Id: 1, UserId: 7, UserSeq: 1, Payload: "{invalid"}},
		}
		svcCtx := testkit.NewNotificationTestContext(t, model)
		logic := NewNotificationListLogic(context.Background(), svcCtx)

		response, err := logic.NotificationList(&types.NotificationListReq{UserId: 7})
		if err == nil || response != nil {
			t.Fatalf("无效载荷应返回错误: %+v, %v", response, err)
		}
	})
}
