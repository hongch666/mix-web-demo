package chat

import (
	"context"
	"encoding/json"
	"errors"
	"testing"
	"time"

	"app/common/constants"
	"app/internal/hub"
	"app/model/chatMessages"
	"app/model/userNotifications"
)

type messageModelFake struct {
	message        chatMessages.ChatMessages
	createErr      error
	unread         map[int64]int64
	unreadErr      error
	markReadErr    error
	markReadCalled bool
	markReadUserID int64
	markReadSender int64
	markReadID     uint64
}

func (m *messageModelFake) CreateChatMessageIdempotent(_ context.Context, message *chatMessages.ChatMessages, clientMsgID string) (bool, error) {
	if m.createErr != nil {
		return false, m.createErr
	}
	created := m.message.Id == 0
	if created {
		m.message = *message
		m.message.Id = 47
		m.message.ReceiverSeq = 9
		m.message.CreatedAt = time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
	}
	*message = m.message
	return created, nil
}

func (m *messageModelFake) GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error) {
	return m.unread, m.unreadErr
}

func (m *messageModelFake) MarkChatHistoryAsReadThrough(_ context.Context, userID, otherID int64, messageID uint64) error {
	m.markReadCalled = true
	m.markReadUserID = userID
	m.markReadSender = otherID
	m.markReadID = messageID
	return m.markReadErr
}

type realtimePublisherFake struct {
	payloads [][]byte
	err      error
}

func (p *realtimePublisherFake) Publish(_ context.Context, payload []byte) error {
	if p.err != nil {
		return p.err
	}
	p.payloads = append(p.payloads, append([]byte(nil), payload...))
	return nil
}

type realtimeDispatcherFake struct {
	payloads [][]byte
}

func (d *realtimeDispatcherFake) Handle(_ context.Context, payload []byte) {
	d.payloads = append(d.payloads, append([]byte(nil), payload...))
}

type notificationModelFake struct {
	rows []*userNotifications.UserNotifications
	err  error
}

func (m *notificationModelFake) CreateIdempotentBatch(
	_ context.Context,
	items []*userNotifications.UserNotifications,
) ([]*userNotifications.UserNotifications, error) {
	if m.err != nil {
		return nil, m.err
	}
	for _, item := range items {
		item.Id = uint64(len(m.rows) + 1)
		item.UserSeq = uint64(len(m.rows) + 1)
		item.CreatedAt = time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
		m.rows = append(m.rows, item)
	}
	return items, nil
}

func TestSendChatMessagePublishesReceiverAndSenderFramesOnce(t *testing.T) {
	model := &messageModelFake{unread: map[int64]int64{5: 2}}
	bus := &realtimePublisherFake{}
	service := NewService(model, bus, nil)

	result, err := service.SendChatMessage(context.Background(), 5, 8, "你好", "client-1")
	if err != nil {
		t.Fatalf("发送失败: %v", err)
	}
	if result.MessageID != 47 || result.ReceiverSeq != 9 || !result.Created {
		t.Fatalf("发送结果不正确: %+v", result)
	}
	if len(bus.payloads) != 2 {
		t.Fatalf("应发布接收者与发送者事件，实际为 %d", len(bus.payloads))
	}
	var receiverEvent hub.ChatRealtimeEvent
	if err := json.Unmarshal(bus.payloads[0], &receiverEvent); err != nil {
		t.Fatal(err)
	}
	if receiverEvent.ReceiverID != 8 || receiverEvent.WebSocketMessage.ReceiverSeq != 9 || receiverEvent.SSENotification.UnreadCounts[5] != 2 {
		t.Fatalf("接收者事件不正确: %+v", receiverEvent)
	}
	var senderEvent hub.ChatRealtimeEvent
	if err := json.Unmarshal(bus.payloads[1], &senderEvent); err != nil {
		t.Fatal(err)
	}
	if senderEvent.ReceiverID != 5 || !senderEvent.SelfSent || !senderEvent.WebSocketMessage.SelfSent || senderEvent.SSENotification.UnreadCounts != nil {
		t.Fatalf("发送者自同步事件不正确: %+v", senderEvent)
	}
}

func TestSendChatMessageDoesNotRepublishIdempotentRetry(t *testing.T) {
	model := &messageModelFake{message: chatMessages.ChatMessages{
		Id: 47, ReceiverSeq: 9, SenderId: 5, ReceiverId: 8, Content: "你好",
		CreatedAt: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
	}}
	bus := &realtimePublisherFake{}
	service := NewService(model, bus, nil)

	result, err := service.SendChatMessage(context.Background(), 5, 8, "你好", "client-1")
	if err != nil || result.Created {
		t.Fatalf("幂等重试应返回已有记录: %+v, %v", result, err)
	}
	if len(bus.payloads) != 0 {
		t.Fatalf("幂等重试不应重复发布事件: %d", len(bus.payloads))
	}
}

func TestSendChatMessageUsesLocalFallbackWhenBusFails(t *testing.T) {
	model := &messageModelFake{}
	bus := &realtimePublisherFake{err: errors.New("publish failed")}
	dispatcher := &realtimeDispatcherFake{}
	service := NewService(model, bus, dispatcher)

	_, err := service.SendChatMessage(context.Background(), 5, 8, "你好", "client-1")
	if err != nil {
		t.Fatalf("Redis 发布失败不应影响已落库消息: %v", err)
	}
	if len(dispatcher.payloads) != 2 {
		t.Fatalf("本机应收到接收者与发送者事件，实际为 %d", len(dispatcher.payloads))
	}
}

func TestSendChatMessageRejectsContentOverLimit(t *testing.T) {
	service := NewService(&messageModelFake{}, nil, nil)
	content := make([]rune, 8001)
	for index := range content {
		content[index] = '界'
	}
	_, err := service.SendChatMessage(context.Background(), 5, 8, string(content), "client-1")
	if err == nil {
		t.Fatal("超长消息必须被拒绝")
	}
}

func TestSendChatMessageWritesReceiverNotificationOnce(t *testing.T) {
	model := &messageModelFake{unread: map[int64]int64{8: 1}}
	notifications := &notificationModelFake{}
	service := NewService(model, nil, nil).WithNotificationModel(notifications)

	if _, err := service.SendChatMessage(context.Background(), 5, 8, "你好", "client-1"); err != nil {
		t.Fatalf("发送失败: %v", err)
	}
	if len(notifications.rows) != 1 {
		t.Fatalf("应写入一条聊天消息通知，实际 %d 条", len(notifications.rows))
	}
	row := notifications.rows[0]
	if row.EventId != "chat-message:47" || row.UserId != 8 || row.Type != constants.NotificationChatMessageType || row.IsRead != 0 {
		t.Fatalf("聊天消息通知字段不正确: %+v", row)
	}
	var payload hub.ChatNotificationPayload
	if err := json.Unmarshal([]byte(row.Payload), &payload); err != nil {
		t.Fatalf("聊天消息通知载荷不合法: %v", err)
	}
	if payload.MessageID != 47 || payload.SenderID != 5 || payload.Content != "你好" {
		t.Fatalf("聊天消息通知载荷不正确: %+v", payload)
	}

	if _, err := service.SendChatMessage(context.Background(), 5, 8, "你好", "client-1"); err != nil {
		t.Fatalf("幂等重试失败: %v", err)
	}
	if len(notifications.rows) != 1 {
		t.Fatalf("幂等重试不应重复写入通知，实际 %d 条", len(notifications.rows))
	}
}

func TestSendChatMessageIgnoresNotificationWriteFailure(t *testing.T) {
	model := &messageModelFake{unread: map[int64]int64{}}
	notifications := &notificationModelFake{err: errors.New("write failed")}
	bus := &realtimePublisherFake{}
	service := NewService(model, bus, nil).WithNotificationModel(notifications)

	result, err := service.SendChatMessage(context.Background(), 5, 8, "你好", "client-1")
	if err != nil || result == nil || !result.Created {
		t.Fatalf("通知写入失败不应阻断消息发送: %+v, %v", result, err)
	}
	if len(bus.payloads) != 2 {
		t.Fatalf("通知写入失败后仍应发布消息事件，实际 %d 条", len(bus.payloads))
	}
}

func TestMarkChatReadPublishesReadAckWithUnreadCounts(t *testing.T) {
	model := &messageModelFake{unread: map[int64]int64{5: 2}}
	bus := &realtimePublisherFake{}
	service := NewService(model, bus, nil)

	if err := service.MarkChatRead(context.Background(), 7, 5, 47); err != nil {
		t.Fatalf("标记聊天已读失败: %v", err)
	}
	if !model.markReadCalled || model.markReadUserID != 7 || model.markReadSender != 5 || model.markReadID != 47 {
		t.Fatalf("聊天已读落库参数不正确: %+v", model)
	}
	if len(bus.payloads) != 1 {
		t.Fatalf("应发布 1 条已读回执事件，实际 %d", len(bus.payloads))
	}
	var event hub.ChatRealtimeEvent
	if err := json.Unmarshal(bus.payloads[0], &event); err != nil {
		t.Fatalf("解析已读事件失败: %v", err)
	}
	if event.Type != constants.RealtimeChatReadEvent || event.ReceiverID != 7 ||
		event.WebSocketMessage == nil || event.SSENotification == nil {
		t.Fatalf("已读事件类型或接收者不正确: %+v", event)
	}
	if event.WebSocketMessage.Type != constants.READ_RECEIPT_ACK || event.WebSocketMessage.MessageId != 47 ||
		event.WebSocketMessage.SenderId != 5 || event.WebSocketMessage.ReceiverId != 7 ||
		event.WebSocketMessage.UnreadCounts[5] != 2 {
		t.Fatalf("已读 WebSocket 帧不正确: %+v", event.WebSocketMessage)
	}
	if event.SSENotification.Type != constants.READ_RECEIPT_ACK || event.SSENotification.MessageId != 47 ||
		event.SSENotification.UnreadCounts[5] != 2 {
		t.Fatalf("已读 SSE 帧不正确: %+v", event.SSENotification)
	}
}

func TestMarkChatReadReportsPersistenceFailure(t *testing.T) {
	model := &messageModelFake{markReadErr: errors.New("mark failed")}
	bus := &realtimePublisherFake{}
	service := NewService(model, bus, nil)

	if err := service.MarkChatRead(context.Background(), 7, 5, 47); err == nil {
		t.Fatal("已读落库失败应返回错误")
	}
	if len(bus.payloads) != 0 {
		t.Fatalf("已读落库失败不应广播回执: %d", len(bus.payloads))
	}
}

var _ MessageModel = (*messageModelFake)(nil)
var _ NotificationModel = (*notificationModelFake)(nil)
var _ RealtimeBus = (*realtimePublisherFake)(nil)
var _ RealtimeDispatcher = (*realtimeDispatcherFake)(nil)
