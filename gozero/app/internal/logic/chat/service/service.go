package service

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"strings"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"
	"app/internal/hub"
	"app/internal/types"
	"app/model/chatMessages"
	"app/model/userNotifications"
)

type (
	// MessageModel 聊天发送服务依赖的消息持久化能力
	MessageModel interface {
		CreateChatMessageIdempotent(context.Context, *chatMessages.ChatMessages, string) (bool, error)
		GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error)
		MarkChatHistoryAsReadThrough(context.Context, int64, int64, uint64) error
	}
	// RealtimeBus 跨实例实时消息发布能力
	RealtimeBus interface {
		Publish(context.Context, []byte) error
	}
	// RealtimeDispatcher 当前实例实时消息分发能力
	RealtimeDispatcher interface {
		Handle(context.Context, []byte)
	}
	// NotificationModel 聊天消息通知持久化能力
	NotificationModel interface {
		CreateIdempotentBatch(context.Context, []*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error)
	}
	// Result 聊天消息发送结果
	Result struct {
		MessageID   uint64
		ReceiverSeq uint64
		ClientMsgID string
		Timestamp   string
		Created     bool
	}
	// Service 统一承接 HTTP 与 WebSocket 的消息校验、幂等落库和实时事件发布
	Service struct {
		model         MessageModel
		notifications NotificationModel
		bus           RealtimeBus
		dispatcher    RealtimeDispatcher
		logger        *utils.ZeroLogger
	}
)

// NewService 创建共享的聊天发送服务
func NewService(model MessageModel, bus RealtimeBus, dispatcher RealtimeDispatcher, logger ...*utils.ZeroLogger) *Service {
	service := &Service{model: model, bus: bus, dispatcher: dispatcher}
	if len(logger) > 0 {
		service.logger = logger[0]
	}
	return service
}

// WithNotificationModel 注入聊天消息通知持久化模型
func (s *Service) WithNotificationModel(model NotificationModel) *Service {
	if s != nil {
		s.notifications = model
	}
	return s
}

// MarkChatRead 将当前用户收到的指定会话消息标记为已读并广播最新未读状态
func (s *Service) MarkChatRead(ctx context.Context, readerID, senderID int64, messageID uint64) error {
	if s == nil || s.model == nil {
		return exceptions.NewInternalServerErrorSame(constants.CHAT_MODEL_NOT_INITIALIZED_ERROR)
	}
	if err := s.model.MarkChatHistoryAsReadThrough(ctx, readerID, senderID, messageID); err != nil {
		return err
	}
	unreadCounts, err := s.model.GetAllUnreadCounts(ctx, readerID)
	if err != nil {
		s.logError(fmt.Sprintf(constants.GET_UNREAD_COUNT_MESSAGE_ERROR, err))
		unreadCounts = make(map[int64]int64)
	}
	wsFrame := &types.ChatWsMessage{
		Type:         constants.READ_RECEIPT_ACK,
		SenderId:     senderID,
		ReceiverId:   readerID,
		MessageId:    messageID,
		UnreadCounts: unreadCounts,
	}
	sseFrame := &types.ChatSSEMessage{
		Type:         constants.READ_RECEIPT_ACK,
		UserId:       readerID,
		SenderId:     senderID,
		ReceiverId:   readerID,
		MessageId:    messageID,
		UnreadCounts: unreadCounts,
	}
	payload, err := marshalEvent(constants.RealtimeChatReadEvent, readerID, false, wsFrame, sseFrame)
	if err != nil {
		return err
	}
	s.publish(ctx, payload)
	return nil
}

// SendChatMessage 按连接身份发送消息，成功落库后通知接收者及发送者的所有在线连接
func (s *Service) SendChatMessage(
	ctx context.Context,
	senderID int64,
	receiverID int64,
	content string,
	clientMsgID string,
) (*Result, error) {
	if s == nil || s.model == nil {
		return nil, exceptions.NewInternalServerErrorSame(constants.CHAT_MODEL_NOT_INITIALIZED_ERROR)
	}
	content = strings.TrimSpace(content)
	if senderID <= 0 || receiverID <= 0 || senderID == receiverID || content == "" {
		return nil, exceptions.NewBadRequestErrorSame(constants.WS_SEND_REQUEST_INVALID_ERROR)
	}
	if len([]rune(content)) > constants.WebSocketMessageMaxRunes {
		return nil, exceptions.NewBadRequestErrorSame(constants.WS_SEND_CONTENT_TOO_LONG_ERROR)
	}
	if len(clientMsgID) > constants.ClientMessageIDMaxLength {
		return nil, exceptions.NewBadRequestErrorSame(constants.WS_SEND_CLIENT_MSG_ID_INVALID_ERROR)
	}

	message := &chatMessages.ChatMessages{SenderId: senderID, ReceiverId: receiverID, Content: content, IsRead: 0}
	created, err := s.model.CreateChatMessageIdempotent(ctx, message, clientMsgID)
	if err != nil {
		if errors.Is(err, chatMessages.ErrIdempotencyConflict) {
			return nil, exceptions.NewBusinessError(constants.HttpConflict, constants.CHAT_IDEMPOTENCY_CONFLICT_ERROR, err.Error())
		}
		return nil, err
	}
	result := &Result{
		MessageID:   message.Id,
		ReceiverSeq: message.ReceiverSeq,
		ClientMsgID: clientMsgID,
		Timestamp:   message.CreatedAt.Format(constants.DateTimeFormat),
		Created:     created,
	}
	if !created {
		return result, nil
	}
	s.createChatNotification(ctx, message)

	unreadCounts, unreadErr := s.model.GetAllUnreadCounts(ctx, receiverID)
	if unreadErr != nil {
		s.logError(fmt.Sprintf(constants.GET_UNREAD_COUNT_MESSAGE_ERROR, unreadErr))
		unreadCounts = make(map[int64]int64)
	}
	receiverWS, receiverSSE := buildMessageFrames(message, clientMsgID, receiverID, false, unreadCounts)
	receiverEvent, err := marshalEvent(constants.RealtimeChatMessageEvent, receiverID, false, receiverWS, receiverSSE)
	if err != nil {
		return nil, err
	}
	s.publish(ctx, receiverEvent)

	senderWS, senderSSE := buildMessageFrames(message, clientMsgID, senderID, true, nil)
	senderEvent, err := marshalEvent(constants.RealtimeChatMessageEvent, senderID, true, senderWS, senderSSE)
	if err != nil {
		return nil, err
	}
	s.publish(ctx, senderEvent)
	return result, nil
}

// createChatNotification 为新建聊天消息写入接收者的用户通知记录，失败只记录日志不阻断消息发送
func (s *Service) createChatNotification(ctx context.Context, message *chatMessages.ChatMessages) {
	if s == nil || s.notifications == nil || message == nil || message.Id == 0 || message.ReceiverId <= 0 {
		return
	}
	payload, err := json.Marshal(hub.ChatNotificationPayload{
		MessageID: message.Id, SenderID: message.SenderId, Content: message.Content,
	})
	if err != nil {
		s.logError(fmt.Sprintf(constants.NOTIFICATION_CHAT_MESSAGE_WRITE_FAILED, err))
		return
	}
	notification := &userNotifications.UserNotifications{
		EventId: fmt.Sprintf(constants.NOTIFICATION_CHAT_MESSAGE_EVENT_ID_FORMAT, message.Id),
		UserId:  message.ReceiverId, Type: constants.NotificationChatMessageType,
		Payload: string(payload), IsRead: 0,
	}
	if _, err := s.notifications.CreateIdempotentBatch(ctx, []*userNotifications.UserNotifications{notification}); err != nil {
		s.logError(fmt.Sprintf(constants.NOTIFICATION_CHAT_MESSAGE_WRITE_FAILED, err))
	}
}

// buildMessageFrames 构造聊天消息的 WebSocket 与 SSE 下行帧
func buildMessageFrames(
	message *chatMessages.ChatMessages,
	clientMsgID string,
	userID int64,
	selfSent bool,
	unreadCounts map[int64]int64,
) (*types.ChatWsMessage, *types.ChatSSEMessage) {
	timestamp := message.CreatedAt.Format(constants.DateTimeFormat)
	wsFrame := &types.ChatWsMessage{
		Type:        constants.ChatMessageFrameType,
		SenderId:    message.SenderId,
		ReceiverId:  message.ReceiverId,
		Content:     message.Content,
		MessageId:   message.Id,
		Timestamp:   timestamp,
		ClientMsgId: clientMsgID,
		ReceiverSeq: message.ReceiverSeq,
		SelfSent:    selfSent,
	}
	sseFrame := &types.ChatSSEMessage{
		Id:     fmt.Sprintf("chat:%d", message.ReceiverSeq),
		Type:   constants.ChatMessageFrameType,
		Ts:     timestamp,
		UserId: userID,
		Message: &types.ChatMessageItem{
			Id:          message.Id,
			SenderId:    message.SenderId,
			ReceiverId:  message.ReceiverId,
			Content:     message.Content,
			IsRead:      int8(message.IsRead),
			CreatedAt:   timestamp,
			ReceiverSeq: message.ReceiverSeq,
		},
		SelfSent: selfSent,
	}
	if !selfSent {
		sseFrame.UnreadCounts = unreadCounts
	}
	return wsFrame, sseFrame
}

// marshalEvent 序列化跨实例实时事件载荷
func marshalEvent(
	typeName string,
	receiverID int64,
	selfSent bool,
	wsFrame *types.ChatWsMessage,
	sseFrame *types.ChatSSEMessage,
) ([]byte, error) {
	payload, err := json.Marshal(hub.ChatRealtimeEvent{
		Type:             typeName,
		ReceiverID:       receiverID,
		SelfSent:         selfSent,
		WebSocketMessage: wsFrame,
		SSENotification:  sseFrame,
	})
	if err != nil {
		return nil, fmt.Errorf(constants.WS_SERIALIZE_MESSAGE_ERROR, err)
	}
	return payload, nil
}

// publish 发布实时事件，总线不可用或失败时回退本机分发
func (s *Service) publish(ctx context.Context, payload []byte) {
	if s.bus != nil {
		if err := s.bus.Publish(ctx, payload); err == nil {
			return
		} else {
			s.logError(fmt.Sprintf(constants.REDIS_REALTIME_PUBLISH_ERROR, err))
		}
	}
	if s.dispatcher != nil {
		s.dispatcher.Handle(ctx, payload)
	}
}

// logError 使用注入 logger 记录实时发送错误
func (s *Service) logError(message string) {
	if s != nil && s.logger != nil {
		s.logger.Error(message)
	}
}
