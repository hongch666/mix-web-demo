package notification

import (
	"context"
	"encoding/json"
	"errors"
	"strings"
	"testing"
	"time"

	"app/common/constants"
	commontestkit "app/common/testkit"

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
	err    error
}

func (b *realtimeBusFake) Publish(_ context.Context, payload []byte) error {
	b.events = append(b.events, append([]byte(nil), payload...))
	return b.err
}

// dispatcherFake 记录本机分发收到的实时事件
type dispatcherFake struct {
	events [][]byte
}

// Handle 记录分发载荷
func (d *dispatcherFake) Handle(_ context.Context, payload []byte) {
	d.events = append(d.events, append([]byte(nil), payload...))
}

// notificationSpringScripted 可按场景返回粉丝分页的 Spring 客户端替身
type notificationSpringScripted struct {
	springClient.Client
	calls []uint64
	fn    func(afterID uint64) (springClient.FollowerIDs, error)
}

// GetFollowerIDs 记录游标并返回预置分页结果或错误
func (f *notificationSpringScripted) GetFollowerIDs(_ context.Context, _ int64, afterID uint64, _ int) (springClient.FollowerIDs, error) {
	f.calls = append(f.calls, afterID)
	if f.fn != nil {
		return f.fn(afterID)
	}
	return springClient.FollowerIDs{}, nil
}

// notificationModelScripted 可注入各方法行为与错误的通知模型替身
type notificationModelScripted struct {
	userNotifications.UserNotificationsModel
	createFn       func(rows []*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error)
	unreadCountsFn func(userIDs []int64) (map[int64]int64, error)
	markIDsFn      func(userID int64, ids []uint64) (int64, int64, []uint64, error)
	markThroughFn  func(userID int64, maxSeq *uint64) (int64, int64, uint64, error)
}

// CreateIdempotentBatch 委托预置回调返回新建通知
func (m *notificationModelScripted) CreateIdempotentBatch(_ context.Context, rows []*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error) {
	if m.createFn != nil {
		return m.createFn(rows)
	}
	return rows, nil
}

// UnreadCounts 委托预置回调返回未读映射
func (m *notificationModelScripted) UnreadCounts(_ context.Context, userIDs []int64) (map[int64]int64, error) {
	if m.unreadCountsFn != nil {
		return m.unreadCountsFn(userIDs)
	}
	return map[int64]int64{}, nil
}

// MarkIDsRead 委托预置回调返回指定已读结果
func (m *notificationModelScripted) MarkIDsRead(_ context.Context, userID int64, ids []uint64) (int64, int64, []uint64, error) {
	if m.markIDsFn != nil {
		return m.markIDsFn(userID, ids)
	}
	return 0, 0, nil, nil
}

// MarkReadThrough 委托预置回调返回边界已读结果
func (m *notificationModelScripted) MarkReadThrough(_ context.Context, userID int64, maxSeq *uint64) (int64, int64, uint64, error) {
	if m.markThroughFn != nil {
		return m.markThroughFn(userID, maxSeq)
	}
	return 0, 0, 0, nil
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

// outboxBody 构造指定事件类型的 outbox 消息体
func outboxBody(t *testing.T, eventID, eventType string, payload any) []byte {
	t.Helper()
	var raw json.RawMessage
	switch value := payload.(type) {
	case nil:
		raw = json.RawMessage("null")
	case json.RawMessage:
		raw = value
	default:
		encoded, err := json.Marshal(value)
		if err != nil {
			t.Fatalf("序列化事件载荷失败: %v", err)
		}
		raw = encoded
	}
	body, err := json.Marshal(OutboxEvent{EventID: eventID, EventType: eventType, Payload: raw})
	if err != nil {
		t.Fatalf("序列化 outbox 事件失败: %v", err)
	}
	return body
}

// TestNotificationServiceLoggerVariadic 覆盖日志参数可选传入分支
func TestNotificationServiceLoggerVariadic(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	if service := NewNotificationService(nil, nil, nil, nil, logger); service.logger != logger {
		t.Fatal("传入日志实例时应保存")
	}
	if service := NewNotificationService(nil, nil, nil, nil); service.logger != nil {
		t.Fatal("未传入日志实例时应保持为空")
	}
}

// TestProcessOutboxEventValidationBranches 覆盖信封非法、文章发布事件非法与互动事件校验分支
func TestProcessOutboxEventValidationBranches(t *testing.T) {
	service := NewNotificationService(nil, nil, nil, nil)

	invalidBodies := [][]byte{
		[]byte("not-json"),
		outboxBody(t, "", constants.NotificationArticlePublishedType, ArticlePublishedEvent{ArticleID: 1, AuthorID: 2}),
		outboxBody(t, strings.Repeat("a", 65), constants.NotificationArticlePublishedType, ArticlePublishedEvent{ArticleID: 1, AuthorID: 2}),
		[]byte(`{"eventId":"evt-1","eventType":"article_published","payload":"not-json"}`),
		outboxBody(t, "evt-1", constants.NotificationArticlePublishedType, ArticlePublishedEvent{ArticleID: 0, AuthorID: 2}),
		outboxBody(t, "evt-1", constants.NotificationArticlePublishedType, ArticlePublishedEvent{ArticleID: 1, AuthorID: 0}),
		outboxBody(t, "evt-1", "unknown_type", map[string]any{}),
		[]byte(`{"eventId":"evt-1","eventType":"user_followed","payload":"not-json"}`),
	}
	for _, body := range invalidBodies {
		permanent, err := service.ProcessOutboxEvent(context.Background(), body)
		if !permanent || err == nil {
			t.Fatalf("非法事件应返回永久错误: %s", string(body))
		}
	}

	validTime := "2026-12-21T10:00:00"
	invalidInteractions := []InteractionEvent{
		{SenderID: 0, ReceiverID: 8, OccurredAt: validTime, RelationID: 1},
		{SenderID: 7, ReceiverID: 0, OccurredAt: validTime, RelationID: 1},
		{SenderID: 7, ReceiverID: 8, OccurredAt: "bad-time", RelationID: 1},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, RelationID: 0},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, ArticleID: 1, CommentID: 0, Title: "t", Content: "c"},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, ArticleID: 1, CommentID: 2, Title: "", Content: "c"},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, ArticleID: 1, CommentID: 2, Title: "t", Content: ""},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, ArticleID: 1, CommentID: 2, Title: "t", Content: strings.Repeat("评", 201)},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, ArticleID: 0, RelationID: 1, Title: "t"},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, ArticleID: 1, RelationID: 0, Title: "t"},
		{SenderID: 7, ReceiverID: 8, OccurredAt: validTime, ArticleID: 1, RelationID: 1, Title: ""},
	}
	for index, event := range invalidInteractions {
		eventType := constants.NotificationArticleLikedType
		if index == 3 {
			eventType = constants.NotificationUserFollowedType
		}
		if index >= 4 && index <= 7 {
			eventType = constants.NotificationArticleCommentedType
		}
		permanent, err := service.ProcessOutboxEvent(context.Background(), outboxBody(t, "evt-1", eventType, event))
		if !permanent || err == nil {
			t.Fatalf("非法互动事件 %d 应返回永久错误: permanent=%v err=%v", index, permanent, err)
		}
	}

	selfEvent := InteractionEvent{SenderID: 7, ReceiverID: 7, OccurredAt: validTime, RelationID: 1}
	if permanent, err := service.ProcessOutboxEvent(context.Background(), outboxBody(t, "evt-1", constants.NotificationUserFollowedType, selfEvent)); permanent || err != nil {
		t.Fatalf("自己对自己的互动应忽略: permanent=%v err=%v", permanent, err)
	}

	validEvent := InteractionEvent{
		SenderID: 7, SenderName: "操作者", ReceiverID: 8, OccurredAt: validTime,
		ArticleID: 10, RelationID: 9, Title: "文章", CommentID: 11, Content: "评论",
	}
	permanent, err := service.ProcessOutboxEvent(context.Background(), outboxBody(t, "evt-1", constants.NotificationArticleCommentedType, validEvent))
	if permanent || err == nil {
		t.Fatalf("缺少通知模型应返回可重试错误: permanent=%v err=%v", permanent, err)
	}
}

// TestProcessOutboxEventArticlePublishedBranch 覆盖文章发布事件的分发与错误传递
func TestProcessOutboxEventArticlePublishedBranch(t *testing.T) {
	service := NewNotificationService(nil, nil, nil, nil)
	body := outboxBody(t, "evt-article", constants.NotificationArticlePublishedType, ArticlePublishedEvent{
		ArticleID: 11, AuthorID: 5, Title: "新文章", PublishedAt: "2026-12-19T10:00:00",
	})
	permanent, err := service.ProcessOutboxEvent(context.Background(), body)
	if permanent || err == nil || !strings.Contains(err.Error(), constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR) {
		t.Fatalf("缺少依赖时应返回可重试错误: permanent=%v err=%v", permanent, err)
	}
}

// TestProcessInteractionModelAndPublishBranches 覆盖互动事件落库失败与发布降级分支
func TestProcessInteractionModelAndPublishBranches(t *testing.T) {
	validEvent := InteractionEvent{
		SenderID: 7, SenderName: "操作者", ReceiverID: 8, OccurredAt: "2026-12-21T10:00:00",
		RelationID: 9, ArticleID: 10, Title: "文章", CommentID: 11, Content: "评论",
	}
	body := outboxBody(t, "evt-1", constants.NotificationArticleCommentedType, validEvent)

	t.Run("落库失败返回错误", func(t *testing.T) {
		model := &notificationModelScripted{createFn: func([]*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error) {
			return nil, errors.New("create failed")
		}}
		service := NewNotificationService(model, nil, nil, nil)
		if permanent, err := service.ProcessOutboxEvent(context.Background(), body); permanent || err == nil {
			t.Fatalf("落库失败应返回可重试错误: permanent=%v err=%v", permanent, err)
		}
	})

	t.Run("总线失败回退本机分发", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		model := &notificationModelScripted{
			unreadCountsFn: func([]int64) (map[int64]int64, error) { return map[int64]int64{8: 1}, nil },
		}
		bus := &realtimeBusFake{err: errors.New("publish failed")}
		dispatcher := &dispatcherFake{}
		service := NewNotificationService(model, nil, bus, dispatcher, logger)
		if permanent, err := service.ProcessOutboxEvent(context.Background(), body); permanent || err != nil {
			t.Fatalf("总线失败应回退本地分发: permanent=%v err=%v", permanent, err)
		}
		if len(dispatcher.events) != 1 {
			t.Fatalf("本机分发应收到事件，实际 %d", len(dispatcher.events))
		}
	})

	t.Run("通知未读统计失败时记录日志", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		model := &notificationModelScripted{
			unreadCountsFn: func([]int64) (map[int64]int64, error) { return nil, errors.New("unread failed") },
		}
		service := NewNotificationService(model, nil, nil, nil, logger)
		if permanent, err := service.ProcessOutboxEvent(context.Background(), body); permanent || err != nil {
			t.Fatalf("实时统计失败不应影响落库: permanent=%v err=%v", permanent, err)
		}
	})
}

// TestProcessArticlePublishedBranches 覆盖参数校验、分页游标、去重与模型错误分支
func TestProcessArticlePublishedBranches(t *testing.T) {
	var nilService *NotificationService
	if err := nilService.ProcessArticlePublished(context.Background(), ArticlePublishedEvent{}); err == nil {
		t.Fatal("nil 服务应返回错误")
	}
	emptyService := NewNotificationService(nil, nil, nil, nil)
	if err := emptyService.ProcessArticlePublished(context.Background(), ArticlePublishedEvent{}); err == nil {
		t.Fatal("缺少依赖应返回错误")
	}

	model := &notificationModelScripted{}
	spring := &notificationSpringScripted{}
	service := NewNotificationService(model, spring, nil, nil)
	invalidEvents := []ArticlePublishedEvent{
		{EventID: "", ArticleID: 1, AuthorID: 2},
		{EventID: "evt", ArticleID: 0, AuthorID: 2},
		{EventID: "evt", ArticleID: 1, AuthorID: 0},
	}
	for _, event := range invalidEvents {
		if err := service.ProcessArticlePublished(context.Background(), event); err == nil {
			t.Fatalf("非法文章发布事件应报错: %+v", event)
		}
	}

	validEvent := ArticlePublishedEvent{EventID: "evt", ArticleID: 11, AuthorID: 5, Title: "t", PublishedAt: "2026-12-19T10:00:00"}

	t.Run("粉丝查询失败", func(t *testing.T) {
		svc := NewNotificationService(model, &notificationSpringScripted{fn: func(uint64) (springClient.FollowerIDs, error) {
			return springClient.FollowerIDs{}, errors.New("follower failed")
		}}, nil, nil)
		if err := svc.ProcessArticlePublished(context.Background(), validEvent); err == nil {
			t.Fatal("粉丝查询失败应返回错误")
		}
	})

	t.Run("空结果但仍有更多数据", func(t *testing.T) {
		svc := NewNotificationService(model, &notificationSpringScripted{fn: func(uint64) (springClient.FollowerIDs, error) {
			return springClient.FollowerIDs{HasMore: true}, nil
		}}, nil, nil)
		if err := svc.ProcessArticlePublished(context.Background(), validEvent); err == nil {
			t.Fatal("游标异常应返回错误")
		}
	})

	t.Run("空粉丝列表直接结束", func(t *testing.T) {
		svc := NewNotificationService(model, &notificationSpringScripted{fn: func(uint64) (springClient.FollowerIDs, error) {
			return springClient.FollowerIDs{}, nil
		}}, nil, nil)
		if err := svc.ProcessArticlePublished(context.Background(), validEvent); err != nil {
			t.Fatalf("空粉丝列表不应报错: %v", err)
		}
	})

	t.Run("落库失败", func(t *testing.T) {
		svc := NewNotificationService(&notificationModelScripted{createFn: func([]*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error) {
			return nil, errors.New("create failed")
		}}, &notificationSpringScripted{fn: func(uint64) (springClient.FollowerIDs, error) {
			return springClient.FollowerIDs{IDs: []int64{7}}, nil
		}}, nil, nil)
		if err := svc.ProcessArticlePublished(context.Background(), validEvent); err == nil {
			t.Fatal("通知落库失败应返回错误")
		}
	})

	t.Run("游标不前进", func(t *testing.T) {
		svc := NewNotificationService(model, &notificationSpringScripted{fn: func(uint64) (springClient.FollowerIDs, error) {
			return springClient.FollowerIDs{IDs: []int64{7}, NextCursor: 0, HasMore: true}, nil
		}}, nil, nil)
		if err := svc.ProcessArticlePublished(context.Background(), validEvent); err == nil {
			t.Fatal("游标不前进应返回错误")
		}
	})

	t.Run("过滤非法粉丝并去重后多页拉取", func(t *testing.T) {
		var created int
		model := &notificationModelScripted{
			createFn: func(rows []*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error) {
				created += len(rows)
				return rows, nil
			},
			unreadCountsFn: func([]int64) (map[int64]int64, error) { return map[int64]int64{7: 1, 8: 2}, nil },
		}
		spring := &notificationSpringScripted{fn: func(afterID uint64) (springClient.FollowerIDs, error) {
			if afterID == 0 {
				return springClient.FollowerIDs{IDs: []int64{0, -1, 7, 7, 8}, NextCursor: 20, HasMore: true}, nil
			}
			return springClient.FollowerIDs{}, nil
		}}
		svc := NewNotificationService(model, spring, nil, nil)
		if err := svc.ProcessArticlePublished(context.Background(), validEvent); err != nil {
			t.Fatalf("多页处理失败: %v", err)
		}
		if created != 2 || len(spring.calls) != 2 || spring.calls[0] != 0 || spring.calls[1] != 20 {
			t.Fatalf("粉丝过滤或分页不正确: created=%d calls=%v", created, spring.calls)
		}
	})
}

// TestNotificationServiceMarkReadBranches 覆盖标记已读与边界已读的错误、空结果与发布分支
func TestNotificationServiceMarkReadBranches(t *testing.T) {
	var nilService *NotificationService
	if _, _, _, err := nilService.MarkIDsRead(context.Background(), 7, []uint64{1}); err == nil {
		t.Fatal("nil 服务标记已读应报错")
	}
	if _, _, _, err := nilService.MarkReadThrough(context.Background(), 7, nil); err == nil {
		t.Fatal("nil 服务标记边界已读应报错")
	}

	missing := NewNotificationService(nil, nil, nil, nil)
	if _, _, _, err := missing.MarkIDsRead(context.Background(), 7, []uint64{1}); err == nil {
		t.Fatal("缺少模型标记已读应报错")
	}
	if _, _, _, err := missing.MarkReadThrough(context.Background(), 7, nil); err == nil {
		t.Fatal("缺少模型标记边界已读应报错")
	}

	t.Run("模型错误直接返回", func(t *testing.T) {
		model := &notificationModelScripted{
			markIDsFn: func(int64, []uint64) (int64, int64, []uint64, error) {
				return 0, 0, nil, errors.New("mark failed")
			},
			markThroughFn: func(int64, *uint64) (int64, int64, uint64, error) {
				return 0, 0, 0, errors.New("through failed")
			},
		}
		bus := &realtimeBusFake{}
		svc := NewNotificationService(model, nil, bus, nil)
		if _, _, _, err := svc.MarkIDsRead(context.Background(), 7, []uint64{1}); err == nil || len(bus.events) != 0 {
			t.Fatal("模型失败不应发布事件")
		}
		if _, _, _, err := svc.MarkReadThrough(context.Background(), 7, nil); err == nil || len(bus.events) != 0 {
			t.Fatal("边界已读失败不应发布事件")
		}
	})

	t.Run("没有更新记录不发布", func(t *testing.T) {
		model := &notificationModelScripted{
			markIDsFn: func(int64, []uint64) (int64, int64, []uint64, error) { return 0, 3, nil, nil },
			markThroughFn: func(int64, *uint64) (int64, int64, uint64, error) {
				return 0, 3, 5, nil
			},
		}
		bus := &realtimeBusFake{}
		svc := NewNotificationService(model, nil, bus, nil)
		if updated, unread, ids, err := svc.MarkIDsRead(context.Background(), 7, []uint64{1}); err != nil || updated != 0 || unread != 3 || len(ids) != 0 {
			t.Fatalf("无更新结果不正确: %d %d %v %v", updated, unread, ids, err)
		}
		if updated, unread, boundary, err := svc.MarkReadThrough(context.Background(), 7, nil); err != nil || updated != 0 || unread != 3 || boundary != 5 {
			t.Fatalf("无更新边界结果不正确: %d %d %d %v", updated, unread, boundary, err)
		}
		if len(bus.events) != 0 {
			t.Fatal("无更新时不应发布事件")
		}
	})

	t.Run("标记成功后发布事件", func(t *testing.T) {
		model := &notificationModelScripted{
			markIDsFn: func(int64, []uint64) (int64, int64, []uint64, error) {
				return 2, 4, []uint64{5, 6}, nil
			},
			markThroughFn: func(int64, *uint64) (int64, int64, uint64, error) {
				return 2, 1, 9, nil
			},
		}
		bus := &realtimeBusFake{}
		svc := NewNotificationService(model, nil, bus, nil)
		if _, _, _, err := svc.MarkIDsRead(context.Background(), 7, []uint64{5, 6}); err != nil {
			t.Fatalf("标记已读失败: %v", err)
		}
		if _, _, _, err := svc.MarkReadThrough(context.Background(), 7, nil); err != nil {
			t.Fatalf("边界已读失败: %v", err)
		}
		if len(bus.events) != 2 {
			t.Fatalf("应发布两条已读事件，实际 %d", len(bus.events))
		}
		var frame hub.ChatRealtimeEvent
		if err := json.Unmarshal(bus.events[0], &frame); err != nil {
			t.Fatal(err)
		}
		if frame.Type != constants.RealtimeNotificationReadEvent || frame.ReceiverID != 7 ||
			len(frame.WebSocketMessage.NotificationIds) != 2 || frame.WebSocketMessage.UnreadCount != 4 ||
			frame.SSENotification.UserId != 7 || frame.SSENotification.UnreadCount != 4 {
			t.Fatalf("指定已读事件帧不正确: %+v", frame)
		}
		if err := json.Unmarshal(bus.events[1], &frame); err != nil {
			t.Fatal(err)
		}
		if frame.WebSocketMessage.MaxNotificationSeq != 9 || frame.SSENotification.MaxNotificationSeq != 9 {
			t.Fatalf("边界已读事件帧不正确: %+v", frame)
		}
	})

	t.Run("总线失败回退本机分发", func(t *testing.T) {
		model := &notificationModelScripted{
			markIDsFn: func(int64, []uint64) (int64, int64, []uint64, error) {
				return 1, 0, []uint64{5}, nil
			},
			markThroughFn: func(int64, *uint64) (int64, int64, uint64, error) {
				return 1, 0, 9, nil
			},
		}
		bus := &realtimeBusFake{err: errors.New("publish failed")}
		dispatcher := &dispatcherFake{}
		svc := NewNotificationService(model, nil, bus, dispatcher, commontestkit.NewTestLogger(t))
		if _, _, _, err := svc.MarkIDsRead(context.Background(), 7, []uint64{5}); err != nil {
			t.Fatalf("回退分发不应报错: %v", err)
		}
		if _, _, _, err := svc.MarkReadThrough(context.Background(), 7, nil); err != nil {
			t.Fatalf("回退分发不应报错: %v", err)
		}
		if len(dispatcher.events) != 2 {
			t.Fatalf("本机分发应收到两条事件，实际 %d", len(dispatcher.events))
		}
	})
}

// TestNotificationServicePublishCreatedBranches 覆盖空批次、未读统计失败与非法载荷分支
func TestNotificationServicePublishCreatedBranches(t *testing.T) {
	svc := NewNotificationService(&notificationModelScripted{}, nil, nil, nil)
	if err := svc.publishCreated(context.Background(), nil); err != nil {
		t.Fatalf("空批次不应报错: %v", err)
	}

	unreadFail := NewNotificationService(&notificationModelScripted{
		unreadCountsFn: func([]int64) (map[int64]int64, error) { return nil, errors.New("unread failed") },
	}, nil, nil, nil)
	rows := []*userNotifications.UserNotifications{{Id: 1, UserId: 7, UserSeq: 1, Type: constants.NotificationArticlePublishedType, Payload: "{}"}}
	if err := unreadFail.publishCreated(context.Background(), rows); err == nil {
		t.Fatal("未读统计失败应返回错误")
	}

	invalidPayload := NewNotificationService(&notificationModelScripted{
		unreadCountsFn: func([]int64) (map[int64]int64, error) { return map[int64]int64{7: 1}, nil },
	}, nil, nil, nil)
	rows[0].Payload = "not-json"
	if err := invalidPayload.publishCreated(context.Background(), rows); err == nil || !strings.Contains(err.Error(), "通知") {
		t.Fatalf("非法通知载荷应返回错误: %v", err)
	}
}
