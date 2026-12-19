package hub

import (
	"encoding/json"

	"app/common/constants"
	"app/internal/types"
)

// ChatRealtimeEvent 跨 Pod 传递的聊天实时事件，仅服务内部使用，不对外暴露；对外帧结构见 ChatSSEMessage 与 ChatWsMessage
type ChatRealtimeEvent struct {
	Type             string                `json:"type"`
	ReceiverID       int64                 `json:"receiver_id"`
	SelfSent         bool                  `json:"self_sent,omitempty"`
	WebSocketMessage *types.ChatWsMessage  `json:"websocket_message,omitempty"`
	SSENotification  *types.ChatSSEMessage `json:"sse_notification,omitempty"`
}

// ArticleNotificationPayload 文章发布通知的持久化载荷
type ArticleNotificationPayload struct {
	ArticleID   int64  `json:"article_id"`
	AuthorID    int64  `json:"author_id"`
	AuthorName  string `json:"author_name"`
	Title       string `json:"title"`
	PublishedAt string `json:"published_at"`
}

// ChatNotificationPayload 聊天消息通知的持久化载荷
type ChatNotificationPayload struct {
	MessageID  uint64 `json:"message_id"`
	SenderID   int64  `json:"sender_id"`
	SenderName string `json:"sender_name,omitempty"`
	Content    string `json:"content"`
}

// NotificationPayloadFields 解析通知载荷后的统一字段集合
type NotificationPayloadFields struct {
	ArticleID   int64
	AuthorID    int64
	AuthorName  string
	Title       string
	PublishedAt string
	SenderID    int64
	SenderName  string
	MessageID   uint64
	Content     string
}

// ParseNotificationPayload 按通知类型解析持久化载荷，文章通知与聊天消息通知共用统一解析入口
func ParseNotificationPayload(notificationType, raw string) (NotificationPayloadFields, error) {
	if notificationType == constants.NotificationChatMessageType {
		var payload ChatNotificationPayload
		if err := json.Unmarshal([]byte(raw), &payload); err != nil {
			return NotificationPayloadFields{}, err
		}
		return NotificationPayloadFields{
			SenderID: payload.SenderID, SenderName: payload.SenderName,
			MessageID: payload.MessageID, Content: payload.Content,
		}, nil
	}
	var payload ArticleNotificationPayload
	if err := json.Unmarshal([]byte(raw), &payload); err != nil {
		return NotificationPayloadFields{}, err
	}
	return NotificationPayloadFields{
		ArticleID: payload.ArticleID, AuthorID: payload.AuthorID,
		AuthorName: payload.AuthorName, Title: payload.Title,
		PublishedAt: payload.PublishedAt,
	}, nil
}
