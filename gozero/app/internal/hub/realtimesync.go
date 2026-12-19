package hub

import (
	"context"
	"encoding/json"
	"fmt"
	"sync"
	"time"

	"app/common/constants"
	"app/internal/types"
	"app/model/chatMessages"
	"app/model/userNotifications"
)

type (
	// SyncChatModel 查询聊天接收流游标与补发消息
	SyncChatModel interface {
		GetChatSequence(context.Context, int64) (uint64, error)
		GetMessagesAfterSeq(context.Context, int64, uint64, int) ([]*chatMessages.ChatMessages, bool, error)
		GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error)
	}
	// SyncNotificationModel 查询通知流游标、补发记录与未读数量
	SyncNotificationModel interface {
		userNotifications.UserNotificationsModel
		GetSequence(context.Context, int64) (uint64, error)
		GetAfterSequence(context.Context, int64, uint64, int) ([]*userNotifications.UserNotifications, bool, error)
	}
	// InitialState 描述新连接需要接收的未读数和游标基线
	InitialState struct {
		ChatUnread         map[int64]int64
		NotificationUnread int64
		ChatSeq            uint64
		NotificationSeq    uint64
	}
	// SyncResult 描述一页双流补发结果
	SyncResult struct {
		WSFrames            []types.ChatWsMessage
		SSEFrames           []types.ChatSSEMessage
		NextChatSeq         uint64
		NextNotificationSeq uint64
		HasMore             bool
	}
	// SyncService 从持久化模型读取聊天和通知补发记录
	SyncService struct {
		chat          SyncChatModel
		notifications SyncNotificationModel
	}
	syncNoticePayload struct {
		ArticleID   int64  `json:"article_id"`
		AuthorID    int64  `json:"author_id"`
		AuthorName  string `json:"author_name"`
		Title       string `json:"title"`
		PublishedAt string `json:"published_at"`
	}
)

// NewSyncService 创建实时补发服务
func NewSyncService(chat SyncChatModel, notifications SyncNotificationModel) *SyncService {
	return &SyncService{chat: chat, notifications: notifications}
}

// SSEInitial 创建包含真实聊天未读数、通知未读数与当前序号基线的 connected 帧
func (s *SyncService) SSEInitial(ctx context.Context, userID int64) (types.ChatSSEMessage, error) {
	if s == nil || s.chat == nil || s.notifications == nil {
		return types.ChatSSEMessage{}, fmt.Errorf("%s", constants.CHAT_SYNC_SERVICE_UNAVAILABLE_ERROR)
	}
	state, err := s.InitialState(ctx, userID)
	if err != nil {
		return types.ChatSSEMessage{}, err
	}
	return types.ChatSSEMessage{
		Type:                constants.RealtimeConnectedFrameType,
		UserId:              userID,
		UnreadCounts:        state.ChatUnread,
		NotificationUnread:  state.NotificationUnread,
		LastMessageSeq:      state.ChatSeq,
		LastNotificationSeq: state.NotificationSeq,
		Ts:                  time.Now().Format(constants.DateTimeFormat),
	}, nil
}

// WSInitial 创建包含真实未读数和两个接收流序号基线的 WebSocket 首帧
func (s *SyncService) WSInitial(ctx context.Context, userID int64) (types.ChatWsMessage, error) {
	if s == nil || s.chat == nil || s.notifications == nil {
		return types.ChatWsMessage{}, fmt.Errorf("%s", constants.CHAT_SYNC_SERVICE_UNAVAILABLE_ERROR)
	}
	state, err := s.InitialState(ctx, userID)
	if err != nil {
		return types.ChatWsMessage{}, err
	}
	return types.ChatWsMessage{
		Type:                constants.RealtimeConnectedFrameType,
		UnreadCounts:        state.ChatUnread,
		NotificationUnread:  state.NotificationUnread,
		LastMessageSeq:      state.ChatSeq,
		LastNotificationSeq: state.NotificationSeq,
	}, nil
}

// InitialState 并行读取新连接的未读数与两个接收流的已提交游标基线
func (s *SyncService) InitialState(ctx context.Context, userID int64) (InitialState, error) {
	if s == nil || s.chat == nil || s.notifications == nil {
		return InitialState{}, fmt.Errorf("%s", constants.CHAT_SYNC_SERVICE_UNAVAILABLE_ERROR)
	}
	var state InitialState
	var chatUnreadErr, notificationUnreadErr, chatSeqErr, notificationSeqErr error
	var wait sync.WaitGroup
	wait.Add(4)
	go func() {
		defer wait.Done()
		state.ChatUnread, chatUnreadErr = s.chat.GetAllUnreadCounts(ctx, userID)
	}()
	go func() {
		defer wait.Done()
		state.NotificationUnread, notificationUnreadErr = s.notifications.UnreadCount(ctx, userID)
	}()
	go func() {
		defer wait.Done()
		state.ChatSeq, chatSeqErr = s.chat.GetChatSequence(ctx, userID)
	}()
	go func() {
		defer wait.Done()
		state.NotificationSeq, notificationSeqErr = s.notifications.GetSequence(ctx, userID)
	}()
	wait.Wait()
	if chatUnreadErr != nil {
		return InitialState{}, chatUnreadErr
	}
	if notificationUnreadErr != nil {
		return InitialState{}, notificationUnreadErr
	}
	if chatSeqErr != nil {
		return InitialState{}, chatSeqErr
	}
	if notificationSeqErr != nil {
		return InitialState{}, notificationSeqErr
	}
	if state.ChatUnread == nil {
		state.ChatUnread = make(map[int64]int64)
	}
	return state, nil
}

// Sync 按接收流游标并行查询一页聊天与通知补发记录
func (s *SyncService) Sync(ctx context.Context, userID int64, chatSeq, notificationSeq uint64, limit int) (SyncResult, error) {
	if s == nil || s.chat == nil || s.notifications == nil {
		return SyncResult{}, fmt.Errorf("%s", constants.CHAT_SYNC_SERVICE_UNAVAILABLE_ERROR)
	}
	var messages []*chatMessages.ChatMessages
	var notifications []*userNotifications.UserNotifications
	var chatHasMore, notificationHasMore bool
	var notificationUnread int64
	var chatErr, notificationErr, unreadErr error
	var wait sync.WaitGroup
	wait.Add(3)
	go func() {
		defer wait.Done()
		messages, chatHasMore, chatErr = s.chat.GetMessagesAfterSeq(ctx, userID, chatSeq, limit)
	}()
	go func() {
		defer wait.Done()
		notifications, notificationHasMore, notificationErr = s.notifications.GetAfterSequence(ctx, userID, notificationSeq, limit)
	}()
	go func() {
		defer wait.Done()
		notificationUnread, unreadErr = s.notifications.UnreadCount(ctx, userID)
	}()
	wait.Wait()
	if chatErr != nil {
		return SyncResult{}, chatErr
	}
	if notificationErr != nil {
		return SyncResult{}, notificationErr
	}
	if unreadErr != nil {
		return SyncResult{}, unreadErr
	}
	result := SyncResult{
		NextChatSeq:         chatSeq,
		NextNotificationSeq: notificationSeq,
		HasMore:             chatHasMore || notificationHasMore,
		WSFrames:            make([]types.ChatWsMessage, 0, len(messages)+len(notifications)),
		SSEFrames:           make([]types.ChatSSEMessage, 0, len(messages)+len(notifications)),
	}
	for _, message := range messages {
		timestamp := message.CreatedAt.Format(constants.DateTimeFormat)
		result.WSFrames = append(result.WSFrames, types.ChatWsMessage{
			Type: constants.ChatMessageFrameType, SenderId: message.SenderId,
			ReceiverId: message.ReceiverId, Content: message.Content, MessageId: message.Id,
			ReceiverSeq: message.ReceiverSeq, Timestamp: timestamp, Replayed: true,
		})
		result.SSEFrames = append(result.SSEFrames, types.ChatSSEMessage{
			Id: fmt.Sprintf("chat:%d", message.ReceiverSeq), Type: constants.ChatMessageFrameType,
			Ts: timestamp, UserId: userID, Replayed: true,
			Message: &types.ChatMessageItem{
				Id: message.Id, SenderId: message.SenderId, ReceiverId: message.ReceiverId,
				Content: message.Content, IsRead: int8(message.IsRead),
				CreatedAt: timestamp, ReceiverSeq: message.ReceiverSeq,
			},
		})
		result.NextChatSeq = message.ReceiverSeq
	}
	for _, notification := range notifications {
		var payload syncNoticePayload
		if err := json.Unmarshal([]byte(notification.Payload), &payload); err != nil {
			return SyncResult{}, fmt.Errorf(constants.NOTIFICATION_PAYLOAD_INVALID_ERROR, err)
		}
		notice := &types.NotificationNotice{
			NotificationId: notification.Id, NotificationSeq: notification.UserSeq,
			Type: notification.Type, ArticleId: payload.ArticleID,
			Title: payload.Title, AuthorId: payload.AuthorID,
			AuthorName: payload.AuthorName, PublishedAt: payload.PublishedAt,
			UnreadCount: notificationUnread,
		}
		result.WSFrames = append(result.WSFrames, types.ChatWsMessage{
			Type: constants.NotificationNoticeFrameType, Notice: notice, Replayed: true,
		})
		result.SSEFrames = append(result.SSEFrames, types.ChatSSEMessage{
			Id:     fmt.Sprintf("notice:%d", notification.UserSeq),
			Type:   constants.NotificationArticlePublishedType,
			Ts:     notification.CreatedAt.Format(constants.DateTimeFormat),
			UserId: userID, Notice: notice, Replayed: true,
		})
		result.NextNotificationSeq = notification.UserSeq
	}
	return result, nil
}

// SyncDoneWS 构造 WebSocket 单页同步完成帧
func SyncDoneWS(result SyncResult) types.ChatWsMessage {
	return types.ChatWsMessage{
		Type:                constants.ChatSyncDoneFrameType,
		NextMessageSeq:      result.NextChatSeq,
		NextNotificationSeq: result.NextNotificationSeq,
		HasMore:             result.HasMore,
	}
}

// SyncDoneSSE 构造 SSE 单页同步完成帧
func SyncDoneSSE(result SyncResult, userID int64) types.ChatSSEMessage {
	return types.ChatSSEMessage{
		Type:                constants.ChatSyncDoneFrameType,
		UserId:              userID,
		NextMessageSeq:      result.NextChatSeq,
		NextNotificationSeq: result.NextNotificationSeq,
		HasMore:             result.HasMore,
		Ts:                  time.Now().Format(constants.DateTimeFormat),
	}
}
