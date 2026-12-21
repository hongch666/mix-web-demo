package notification

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"app/common/constants"
	"app/common/utils"
	"app/internal/client/springClient"
	"app/internal/hub"
	"app/internal/types"
	"app/model/userNotifications"
)

type (
	// NotificationModel 持久化通知并提供游标查询与未读统计
	NotificationModel interface {
		userNotifications.UserNotificationsModel
		CreateIdempotentBatch(context.Context, []*userNotifications.UserNotifications) ([]*userNotifications.UserNotifications, error)
		UnreadCounts(context.Context, []int64) (map[int64]int64, error)
	}
	// NotificationBus 发布跨实例实时通知
	NotificationBus interface {
		Publish(context.Context, []byte) error
	}
	// NotificationDispatcher 在当前实例分发实时通知
	NotificationDispatcher interface {
		Handle(context.Context, []byte)
	}
	// ArticlePublishedEvent 描述文章发布后通知粉丝的 MQ 事件
	ArticlePublishedEvent struct {
		EventID     string `json:"eventId"`
		ArticleID   int64  `json:"articleId"`
		AuthorID    int64  `json:"authorId"`
		AuthorName  string `json:"authorName"`
		Title       string `json:"title"`
		PublishedAt string `json:"publishedAt"`
	}
	// NotificationService 负责文章通知的粉丝分页、幂等存储、实时分发与通知已读广播
	NotificationService struct {
		model      NotificationModel
		spring     springClient.Client
		bus        NotificationBus
		dispatcher NotificationDispatcher
		logger     *utils.ZeroLogger
	}
)

// NewNotificationService 创建通知领域服务
func NewNotificationService(
	model NotificationModel,
	spring springClient.Client,
	bus NotificationBus,
	dispatcher NotificationDispatcher,
	logger ...*utils.ZeroLogger,
) *NotificationService {
	service := &NotificationService{model: model, spring: spring, bus: bus, dispatcher: dispatcher}
	if len(logger) > 0 {
		service.logger = logger[0]
	}
	return service
}

// OutboxEvent 通知队列的跨服务消息信封
type OutboxEvent struct {
	EventID   string          `json:"eventId"`
	EventType string          `json:"eventType"`
	Payload   json.RawMessage `json:"payload"`
}

// InteractionEvent Spring 业务事务中保存的互动通知载荷
type InteractionEvent struct {
	SenderID   int64  `json:"senderId"`
	SenderName string `json:"senderName"`
	ReceiverID int64  `json:"receiverId"`
	ArticleID  int64  `json:"articleId"`
	Title      string `json:"title"`
	RelationID int64  `json:"relationId"`
	CommentID  int64  `json:"commentId"`
	Content    string `json:"content"`
	OccurredAt string `json:"occurredAt"`
}

// ProcessOutboxEvent 校验并分派事件，首个返回值标记永久性错误
func (s *NotificationService) ProcessOutboxEvent(ctx context.Context, body []byte) (bool, error) {
	invalid := func() (bool, error) {
		return true, fmt.Errorf("%s", constants.NOTIFICATION_EVENT_INVALID_ERROR)
	}
	var envelope OutboxEvent
	if err := json.Unmarshal(body, &envelope); err != nil {
		return true, err
	}
	if envelope.EventID == "" || len(envelope.EventID) > 64 {
		return invalid()
	}
	if envelope.EventType == constants.NotificationArticlePublishedType {
		var event ArticlePublishedEvent
		if err := json.Unmarshal(envelope.Payload, &event); err != nil {
			return true, err
		}
		if event.ArticleID <= 0 || event.AuthorID <= 0 {
			return invalid()
		}
		event.EventID = envelope.EventID
		return false, s.ProcessArticlePublished(ctx, event)
	}
	if !hub.IsInteractionNotification(envelope.EventType) {
		return invalid()
	}
	var event InteractionEvent
	if err := json.Unmarshal(envelope.Payload, &event); err != nil {
		return true, err
	}
	if !event.valid(envelope.EventType) {
		return invalid()
	}
	if event.SenderID == event.ReceiverID {
		return false, nil
	}
	return false, s.processInteraction(ctx, envelope, event)
}

func (event InteractionEvent) valid(eventType string) bool {
	if event.SenderID <= 0 || event.ReceiverID <= 0 {
		return false
	}
	if _, err := time.Parse("2006-01-02T15:04:05", event.OccurredAt); err != nil {
		return false
	}
	switch eventType {
	case constants.NotificationUserFollowedType, constants.NotificationUserUnfollowedType:
		return event.RelationID > 0
	case constants.NotificationArticleCommentedType:
		return event.ArticleID > 0 && event.CommentID > 0 && event.Title != "" && event.Content != "" &&
			len([]rune(event.Content)) <= 200
	default:
		return event.ArticleID > 0 && event.RelationID > 0 && event.Title != ""
	}
}

func (s *NotificationService) processInteraction(ctx context.Context, envelope OutboxEvent, event InteractionEvent) error {
	if s == nil || s.model == nil {
		return fmt.Errorf("%s", constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	payload, err := json.Marshal(hub.InteractionNotificationPayload{
		SenderID: event.SenderID, SenderName: event.SenderName, ArticleID: event.ArticleID,
		Title: event.Title, RelationID: event.RelationID, CommentID: event.CommentID,
		Content: event.Content, OccurredAt: event.OccurredAt,
	})
	if err != nil {
		return err
	}
	created, err := s.model.CreateIdempotentBatch(ctx, []*userNotifications.UserNotifications{{
		EventId: envelope.EventID, UserId: event.ReceiverID, Type: envelope.EventType, Payload: string(payload),
	}})
	if err != nil {
		return err
	}
	s.publishCreatedBestEffort(ctx, created)
	return nil
}

func (s *NotificationService) publishCreatedBestEffort(ctx context.Context, rows []*userNotifications.UserNotifications) {
	if err := s.publishCreated(ctx, rows); err != nil && s.logger != nil {
		s.logger.Errorf(constants.NOTIFICATION_EVENT_PROCESS_FAIL, err)
	}
}

// ProcessArticlePublished 分页读取粉丝并批量幂等写入通知，成功创建的新通知才实时广播
func (s *NotificationService) ProcessArticlePublished(ctx context.Context, event ArticlePublishedEvent) error {
	if s == nil || s.model == nil || s.spring == nil {
		return fmt.Errorf("%s", constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	if event.EventID == "" || event.ArticleID <= 0 || event.AuthorID <= 0 {
		return fmt.Errorf("%s", constants.NOTIFICATION_EVENT_INVALID_ERROR)
	}
	payload, err := json.Marshal(hub.ArticleNotificationPayload{
		ArticleID: event.ArticleID, AuthorID: event.AuthorID,
		AuthorName: event.AuthorName, Title: event.Title, PublishedAt: event.PublishedAt,
	})
	if err != nil {
		return fmt.Errorf(constants.NOTIFICATION_EVENT_SERIALIZE_ERROR, err)
	}
	afterID := uint64(0)
	for {
		page, err := s.spring.GetFollowerIDs(ctx, event.AuthorID, afterID, constants.NOTIFICATION_FOLLOWER_BATCH_SIZE)
		if err != nil {
			return err
		}
		if len(page.IDs) == 0 {
			if page.HasMore {
				return fmt.Errorf("%s", constants.NOTIFICATION_FOLLOWER_CURSOR_INVALID_ERROR)
			}
			return nil
		}
		notifications := make([]*userNotifications.UserNotifications, 0, len(page.IDs))
		seen := make(map[int64]struct{}, len(page.IDs))
		for _, userID := range page.IDs {
			if userID <= 0 {
				continue
			}
			if _, exists := seen[userID]; exists {
				continue
			}
			seen[userID] = struct{}{}
			notifications = append(notifications, &userNotifications.UserNotifications{
				EventId: event.EventID, UserId: userID, Type: constants.NotificationArticlePublishedType,
				Payload: string(payload), IsRead: 0,
			})
		}
		created, err := s.model.CreateIdempotentBatch(ctx, notifications)
		if err != nil {
			return err
		}
		s.publishCreatedBestEffort(ctx, created)
		if !page.HasMore {
			return nil
		}
		if page.NextCursor <= afterID {
			return fmt.Errorf("%s", constants.NOTIFICATION_FOLLOWER_CURSOR_INVALID_ERROR)
		}
		afterID = page.NextCursor
	}
}

// MarkIDsRead 标记指定通知已读并广播实际变更 ID，避免将 ID 之前未选择的通知误标为已读
func (s *NotificationService) MarkIDsRead(ctx context.Context, userID int64, ids []uint64) (int64, int64, []uint64, error) {
	if s == nil || s.model == nil {
		return 0, 0, nil, fmt.Errorf("%s", constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	updated, unread, updatedIDs, err := s.model.MarkIDsRead(ctx, userID, ids)
	if err != nil || len(updatedIDs) == 0 {
		return updated, unread, updatedIDs, err
	}
	frame := &types.ChatWsMessage{
		Type:            constants.NotificationReadFrameType,
		NotificationIds: updatedIDs,
		UnreadCount:     unread,
	}
	sseFrame := &types.ChatSSEMessage{
		Type:            constants.NotificationReadFrameType,
		UserId:          userID,
		NotificationIds: updatedIDs,
		UnreadCount:     unread,
	}
	return updated, unread, updatedIDs, s.publishEvent(ctx, constants.RealtimeNotificationReadEvent, userID, frame, sseFrame)
}

// MarkReadThrough 标记用户通知游标边界内通知已读并同步全部在线连接
func (s *NotificationService) MarkReadThrough(ctx context.Context, userID int64, maxSeq *uint64) (int64, int64, uint64, error) {
	if s == nil || s.model == nil {
		return 0, 0, 0, fmt.Errorf("%s", constants.NOTIFICATION_SERVICE_UNAVAILABLE_ERROR)
	}
	updated, unread, boundary, err := s.model.MarkReadThrough(ctx, userID, maxSeq)
	if err != nil || updated == 0 {
		return updated, unread, boundary, err
	}
	frame := &types.ChatWsMessage{
		Type:               constants.NotificationReadFrameType,
		MaxNotificationSeq: boundary,
		UnreadCount:        unread,
	}
	sseFrame := &types.ChatSSEMessage{
		Type:               constants.NotificationReadFrameType,
		UserId:             userID,
		MaxNotificationSeq: boundary,
		UnreadCount:        unread,
	}
	return updated, unread, boundary, s.publishEvent(ctx, constants.RealtimeNotificationReadEvent, userID, frame, sseFrame)
}

// publishCreated 将本批新建通知逐条转换为实时事件并广播给对应用户
func (s *NotificationService) publishCreated(ctx context.Context, rows []*userNotifications.UserNotifications) error {
	if len(rows) == 0 {
		return nil
	}
	userIDs := make([]int64, 0, len(rows))
	for _, row := range rows {
		userIDs = append(userIDs, row.UserId)
	}
	unreadCounts, err := s.model.UnreadCounts(ctx, userIDs)
	if err != nil {
		return err
	}
	for _, row := range rows {
		fields, err := hub.ParseNotificationPayload(row.Type, row.Payload)
		if err != nil {
			return fmt.Errorf(constants.NOTIFICATION_PAYLOAD_INVALID_ERROR, err)
		}
		unread := unreadCounts[row.UserId]
		notice := &types.NotificationNotice{
			NotificationId:  row.Id,
			NotificationSeq: row.UserSeq,
			Type:            row.Type,
			ArticleId:       fields.ArticleID,
			Title:           fields.Title,
			AuthorId:        fields.AuthorID,
			AuthorName:      fields.AuthorName,
			PublishedAt:     fields.PublishedAt,
			SenderId:        fields.SenderID,
			SenderName:      fields.SenderName,
			MessageId:       fields.MessageID,
			Content:         fields.Content,
			UnreadCount:     unread,
		}
		wsFrame := &types.ChatWsMessage{Type: constants.NotificationNoticeFrameType, Notice: notice}
		sseFrame := &types.ChatSSEMessage{
			Id:     fmt.Sprintf("notice:%d", row.UserSeq),
			Type:   row.Type,
			Ts:     time.Now().Format(constants.DateTimeFormat),
			UserId: row.UserId,
			Notice: notice,
		}
		if err := s.publishEvent(ctx, row.Type, row.UserId, wsFrame, sseFrame); err != nil {
			return err
		}
	}
	return nil
}

// publishEvent 序列化事件并发布到实时总线，总线不可用或失败时回退本机分发
func (s *NotificationService) publishEvent(
	ctx context.Context,
	eventType string,
	userID int64,
	wsFrame *types.ChatWsMessage,
	sseFrame *types.ChatSSEMessage,
) error {
	payload, err := json.Marshal(hub.ChatRealtimeEvent{
		Type: eventType, ReceiverID: userID, WebSocketMessage: wsFrame, SSENotification: sseFrame,
	})
	if err != nil {
		return fmt.Errorf(constants.WS_SERIALIZE_MESSAGE_ERROR, err)
	}
	if s.bus != nil {
		if err := s.bus.Publish(ctx, payload); err == nil {
			return nil
		} else if s.logger != nil {
			s.logger.Error(fmt.Sprintf(constants.REDIS_REALTIME_PUBLISH_ERROR, err))
		}
	}
	if s.dispatcher != nil {
		s.dispatcher.Handle(ctx, payload)
	}
	return nil
}
