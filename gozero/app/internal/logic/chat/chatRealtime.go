package chat

import (
	"context"

	"app/common/constants"
	"app/internal/hub"
	"app/internal/svc"
	"app/internal/types"
)

// ConfigureRealtime 装配聊天发送、已读与实时补发回调，由启动层在服务上下文创建后调用
func ConfigureRealtime(ctx *svc.ServiceContext) {
	if ctx == nil || ctx.ModelContext == nil || ctx.HubContext == nil || ctx.LoggerContext == nil ||
		ctx.ChatHub == nil || ctx.SSEHub == nil {
		return
	}
	if ctx.ChatMessagesModel == nil || ctx.UserNotificationsModel == nil {
		return
	}
	chatService := NewService(ctx.ChatMessagesModel, ctx.RealtimeBus, ctx.RealtimeDispatcher, ctx.Logger).
		WithNotificationModel(ctx.UserNotificationsModel)
	ctx.ChatHub.ConfigureReadMarker(chatService.MarkChatRead)
	ctx.ChatHub.ConfigureMessageSender(func(
		callCtx context.Context,
		senderID int64,
		receiverID int64,
		content string,
		clientMsgID string,
	) (uint64, uint64, string, error) {
		result, err := chatService.SendChatMessage(callCtx, senderID, receiverID, content, clientMsgID)
		if err != nil {
			return 0, 0, "", err
		}
		return result.MessageID, result.ReceiverSeq, result.Timestamp, nil
	})
	syncService := hub.NewSyncService(ctx.ChatMessagesModel, ctx.UserNotificationsModel)
	ctx.ChatHub.ConfigureInitialState(syncService.WSInitial)
	ctx.ChatHub.ConfigureSynchronizer(func(
		callCtx context.Context,
		userID int64,
		lastChatSeq uint64,
		lastNotificationSeq uint64,
	) ([]types.ChatWsMessage, error) {
		result, err := syncService.Sync(callCtx, userID, lastChatSeq, lastNotificationSeq, constants.RealtimeSyncBatchSize)
		if err != nil {
			return nil, err
		}
		frames := result.WSFrames
		return append(frames, hub.SyncDoneWS(result)), nil
	})
	ctx.SSEHub.ConfigureRealtime(syncService.SSEInitial, func(
		callCtx context.Context,
		userID int64,
		lastChatSeq uint64,
		lastNotificationSeq uint64,
	) (hub.SSEReplayResult, error) {
		result, err := syncService.Sync(callCtx, userID, lastChatSeq, lastNotificationSeq, constants.RealtimeSyncBatchSize)
		if err != nil {
			return hub.SSEReplayResult{}, err
		}
		return hub.SSEReplayResult{
			Frames:              result.SSEFrames,
			NextChatSeq:         result.NextChatSeq,
			NextNotificationSeq: result.NextNotificationSeq,
			HasMore:             result.HasMore,
		}, nil
	})
}
