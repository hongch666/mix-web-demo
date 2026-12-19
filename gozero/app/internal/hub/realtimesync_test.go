package hub

import (
	"context"
	"testing"
	"time"

	"app/common/constants"
	"app/model/chatMessages"
	"app/model/userNotifications"
)

type syncChatModelFake struct {
	SyncChatModel
	messages []*chatMessages.ChatMessages
}

func (m *syncChatModelFake) GetChatSequence(context.Context, int64) (uint64, error) {
	return 10, nil
}

func (m *syncChatModelFake) GetMessagesAfterSeq(_ context.Context, _ int64, _ uint64, _ int) ([]*chatMessages.ChatMessages, bool, error) {
	return m.messages, true, nil
}

func (m *syncChatModelFake) GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error) {
	return map[int64]int64{5: 2}, nil
}

type syncNotificationModelFake struct {
	SyncNotificationModel
	rows []*userNotifications.UserNotifications
}

func (m *syncNotificationModelFake) GetSequence(context.Context, int64) (uint64, error) {
	return 4, nil
}

func (m *syncNotificationModelFake) GetAfterSequence(_ context.Context, _ int64, _ uint64, _ int) ([]*userNotifications.UserNotifications, bool, error) {
	return m.rows, false, nil
}

func (m *syncNotificationModelFake) UnreadCount(context.Context, int64) (int64, error) {
	return 3, nil
}

func TestSyncBuildsReplayFramesAndRetainsIndependentCursors(t *testing.T) {
	service := NewSyncService(
		&syncChatModelFake{messages: []*chatMessages.ChatMessages{{
			Id: 17, SenderId: 5, ReceiverId: 7, Content: "你好", ReceiverSeq: 8,
			CreatedAt: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
		}}},
		&syncNotificationModelFake{rows: []*userNotifications.UserNotifications{{
			Id: 29, UserId: 7, UserSeq: 3, Type: "article_published",
			Payload:   `{"article_id":11,"author_id":5,"author_name":"作者","title":"新文章","published_at":"2026-12-19T10:00:00"}`,
			CreatedAt: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
		}}},
	)

	result, err := service.Sync(context.Background(), 7, 7, 2, 100)
	if err != nil {
		t.Fatalf("补发失败: %v", err)
	}
	if len(result.WSFrames) != 2 || len(result.SSEFrames) != 2 || !result.HasMore {
		t.Fatalf("补发帧数或分页标记不正确: %+v", result)
	}
	if result.NextChatSeq != 8 || result.NextNotificationSeq != 3 {
		t.Fatalf("两个流的游标应独立推进: chat=%d notice=%d", result.NextChatSeq, result.NextNotificationSeq)
	}
	if !result.WSFrames[0].Replayed || result.SSEFrames[1].Notice.NotificationSeq != 3 || result.SSEFrames[1].Id != "notice:3" {
		t.Fatalf("补发帧缺少游标或补发标记: %+v", result)
	}
}

func TestSyncReplaysChatMessageNotification(t *testing.T) {
	service := NewSyncService(
		&syncChatModelFake{},
		&syncNotificationModelFake{rows: []*userNotifications.UserNotifications{{
			Id: 30, UserId: 7, UserSeq: 5, Type: constants.NotificationChatMessageType,
			Payload:   `{"message_id":47,"sender_id":5,"content":"你好"}`,
			CreatedAt: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
		}}},
	)

	result, err := service.Sync(context.Background(), 7, 0, 4, 100)
	if err != nil {
		t.Fatalf("补发聊天通知失败: %v", err)
	}
	if len(result.SSEFrames) != 1 || result.SSEFrames[0].Type != constants.NotificationChatMessageType ||
		result.SSEFrames[0].Id != "notice:5" || result.SSEFrames[0].Notice == nil ||
		result.SSEFrames[0].Notice.SenderId != 5 || result.SSEFrames[0].Notice.MessageId != 47 ||
		result.SSEFrames[0].Notice.Content != "你好" {
		t.Fatalf("聊天通知补发帧不正确: %+v", result.SSEFrames)
	}
}
