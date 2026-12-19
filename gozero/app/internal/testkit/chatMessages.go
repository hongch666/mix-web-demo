package testkit

import (
	"context"
	"time"

	"app/model/chatMessages"
)

// ChatMessageModelFake 聊天消息模型的内存替身，用字段注入查询结果与错误，并记录调用参数供断言
type ChatMessageModelFake struct {
	chatMessages.ChatMessagesModel
	Created   *chatMessages.ChatMessages
	CreateNew bool
	CreateErr error
	Unread    map[int64]int64
	UnreadErr error
	Messages  []*chatMessages.ChatMessages
	Total     int64
	// HistoryErr 模拟历史查询失败，MarkErr 模拟标记已读失败
	HistoryErr error
	MarkErr    error

	HistoryOffset int
	HistoryLimit  int
	MarkCalled    bool

	SingleUnread  int64
	SingleErr     error
	SingleUserID  int64
	SingleOtherID int64
}

// CreateChatMessageIdempotent 模拟幂等消息创建并为新消息回填主键与用户序号
func (m *ChatMessageModelFake) CreateChatMessageIdempotent(_ context.Context, message *chatMessages.ChatMessages, clientMsgID string) (bool, error) {
	if m.CreateErr != nil {
		return false, m.CreateErr
	}
	if m.Created != nil && !m.CreateNew {
		*message = *m.Created
		return false, nil
	}
	m.Created = message
	message.Id = 42
	message.ReceiverSeq = 7
	message.ClientMsgId.String = clientMsgID
	message.ClientMsgId.Valid = clientMsgID != ""
	message.CreatedAt = time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	return true, nil
}

// GetMessagesAfterSeq 测试替身返回预置的聊天补发记录
func (m *ChatMessageModelFake) GetMessagesAfterSeq(_ context.Context, _ int64, _ uint64, limit int) ([]*chatMessages.ChatMessages, bool, error) {
	if len(m.Messages) > limit {
		return m.Messages[:limit], true, nil
	}
	return m.Messages, false, nil
}

// GetChatSequence 返回测试替身的固定聊天游标
func (m *ChatMessageModelFake) GetChatSequence(context.Context, int64) (uint64, error) {
	return 7, nil
}

// GetAllUnreadCounts 返回预置的未读映射或错误
func (m *ChatMessageModelFake) GetAllUnreadCounts(_ context.Context, _ int64) (map[int64]int64, error) {
	return m.Unread, m.UnreadErr
}

// GetUnreadCount 记录查询的两个用户并返回预置未读数或错误
func (m *ChatMessageModelFake) GetUnreadCount(_ context.Context, userID, otherID int64) (int64, error) {
	m.SingleUserID, m.SingleOtherID = userID, otherID
	return m.SingleUnread, m.SingleErr
}

// GetChatHistory 记录分页参数并返回预置消息列表、总数或错误
func (m *ChatMessageModelFake) GetChatHistory(_ context.Context, _, _ int64, offset, limit int) ([]*chatMessages.ChatMessages, int64, error) {
	m.HistoryOffset, m.HistoryLimit = offset, limit
	return m.Messages, m.Total, m.HistoryErr
}

// MarkChatHistoryAsRead 标记调用发生并返回预置错误
func (m *ChatMessageModelFake) MarkChatHistoryAsRead(_ context.Context, _, _ int64) error {
	m.MarkCalled = true
	return m.MarkErr
}
