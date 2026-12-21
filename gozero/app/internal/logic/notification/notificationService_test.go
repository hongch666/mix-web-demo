package notification

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"app/common/constants"

	"app/internal/client/springClient"
	"app/internal/hub"
	"app/model/userNotifications"
)

func TestProcessInteractionEvents(t *testing.T) {
	for _, eventType := range []string{
		constants.NotificationUserFollowedType, constants.NotificationUserUnfollowedType,
		constants.NotificationArticleLikedType, constants.NotificationArticleUnlikedType,
		constants.NotificationArticleCollectedType, constants.NotificationArticleUncollectedType,
		constants.NotificationArticleCommentedType,
	} {
		t.Run(eventType, func(t *testing.T) {
			model := &notificationModelFake{nextSeq: make(map[int64]uint64), Unread: map[int64]int64{8: 1}}
			bus := &realtimeBusFake{}
			service := NewNotificationService(model, nil, bus, nil)
			payload, err := json.Marshal(InteractionEvent{SenderID: 7, SenderName: "操作者", ReceiverID: 8,
				RelationID: 9, ArticleID: 10, Title: "文章", CommentID: 11, Content: "评论",
				OccurredAt: "2026-12-21T10:00:00.123456"})
			if err != nil {
				t.Fatal(err)
			}
			body, err := json.Marshal(OutboxEvent{EventID: eventType + ":9", EventType: eventType, Payload: payload})
			if err != nil {
				t.Fatal(err)
			}
			permanent, err := service.ProcessOutboxEvent(context.Background(), body)
			if err != nil || permanent || len(model.created) != 1 || len(bus.events) != 1 {
				t.Fatalf("互动事件处理失败: permanent=%v err=%v", permanent, err)
			}
			var frame hub.ChatRealtimeEvent
			if err := json.Unmarshal(bus.events[0], &frame); err != nil {
				t.Fatal(err)
			}
			if frame.Type != eventType || frame.SSENotification.Type != eventType || frame.ReceiverID != 8 || frame.SSENotification.Notice.SenderId != 7 {
				t.Fatalf("通知类型或接收者错误: %+v", frame)
			}
		})
	}
}

func TestProcessOutboxRejectsMalformedAndUnknownEvents(t *testing.T) {
	service := NewNotificationService(nil, nil, nil, nil)
	for _, body := range []string{`{`, `{}`, `{"eventId":"1","eventType":"unknown","payload":{}}`,
		`{"eventId":"1","eventType":"user_followed","payload":"{}"}`} {
		permanent, err := service.ProcessOutboxEvent(context.Background(), []byte(body))
		if !permanent || err == nil {
			t.Fatalf("无效事件应标记为直接丢弃: %s", body)
		}
	}
}

type followerClientFake struct {
	springClient.Client
	calls []uint64
}

func (c *followerClientFake) GetFollowerIDs(_ context.Context, _ int64, afterID uint64, _ int) (springClient.FollowerIDs, error) {
	c.calls = append(c.calls, afterID)
	if afterID == 0 {
		return springClient.FollowerIDs{IDs: []int64{7, 8}, NextCursor: 20, HasMore: true}, nil
	}
	return springClient.FollowerIDs{IDs: []int64{9}, NextCursor: 21}, nil
}

type notificationModelFake struct {
	userNotifications.UserNotificationsModel
	nextID  uint64
	nextSeq map[int64]uint64
	created []*userNotifications.UserNotifications
	Unread  map[int64]int64
}

func (m *notificationModelFake) CreateIdempotentBatch(_ context.Context, rows []*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error) {
	created := make([]*userNotifications.UserNotifications, 0, len(rows))
	for _, row := range rows {
		m.nextID++
		m.nextSeq[row.UserId]++
		row.Id = m.nextID
		row.UserSeq = m.nextSeq[row.UserId]
		row.CreatedAt = time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
		m.created = append(m.created, row)
		created = append(created, row)
	}
	return created, nil
}

func (m *notificationModelFake) UnreadCounts(_ context.Context, userIDs []int64) (map[int64]int64, error) {
	counts := make(map[int64]int64, len(userIDs))
	for _, userID := range userIDs {
		counts[userID] = m.Unread[userID]
	}
	return counts, nil
}

type realtimeBusFake struct {
	events [][]byte
}

func (b *realtimeBusFake) Publish(_ context.Context, payload []byte) error {
	b.events = append(b.events, append([]byte(nil), payload...))
	return nil
}

func TestProcessArticlePublishedPagesFollowersAndPersistsBeforeBroadcast(t *testing.T) {
	model := &notificationModelFake{nextSeq: make(map[int64]uint64), Unread: map[int64]int64{7: 2, 8: 1, 9: 4}}
	spring := &followerClientFake{}
	bus := &realtimeBusFake{}
	service := NewNotificationService(model, spring, bus, nil)

	err := service.ProcessArticlePublished(context.Background(), ArticlePublishedEvent{
		EventID: "article-published:11:event-1", ArticleID: 11, AuthorID: 5,
		AuthorName: "作者", Title: "新文章", PublishedAt: "2026-12-19T10:00:00",
	})
	if err != nil {
		t.Fatalf("处理文章发布事件失败: %v", err)
	}
	if len(spring.calls) != 2 || spring.calls[0] != 0 || spring.calls[1] != 20 {
		t.Fatalf("粉丝分页游标不正确: %v", spring.calls)
	}
	if len(model.created) != 3 || len(bus.events) != 3 {
		t.Fatalf("通知落库和广播条数不正确: stored=%d published=%d", len(model.created), len(bus.events))
	}
	var event hub.ChatRealtimeEvent
	if err := json.Unmarshal(bus.events[0], &event); err != nil {
		t.Fatal(err)
	}
	if event.Type != "article_published" || event.ReceiverID != 7 || event.WebSocketMessage.Notice.NotificationSeq != 1 || event.SSENotification.Notice.UnreadCount != 2 {
		t.Fatalf("通知实时事件不正确: %+v", event)
	}
}
