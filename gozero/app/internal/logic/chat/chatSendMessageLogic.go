// Code scaffolded by goctl. Safe to edit.

package chat

import (
	"context"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"
	chatservice "app/internal/logic/chat/service"
	"app/internal/svc"
	"app/internal/types"
)

// ChatSendMessageLogic 处理发送聊天消息接口请求的逻辑对象
type ChatSendMessageLogic struct {
	ctx    context.Context
	svcCtx *svc.ServiceContext
	*utils.ZeroLogger
}

// 发送消息
func NewChatSendMessageLogic(ctx context.Context, svcCtx *svc.ServiceContext) *ChatSendMessageLogic {
	return &ChatSendMessageLogic{
		ctx:        ctx,
		svcCtx:     svcCtx,
		ZeroLogger: svcCtx.Logger.WithContext(ctx),
	}
}

// ChatSendMessage 处理发送聊天消息接口请求，消息落库后经实时总线或本机分发器推送 WebSocket 消息与 SSE 通知
func (l *ChatSendMessageLogic) ChatSendMessage(req *types.ChatSendMessageReq) (resp *types.ChatSendMessageResp, err error) {
	service := chatservice.NewService(l.svcCtx.ChatMessagesModel, l.svcCtx.RealtimeBus, l.svcCtx.RealtimeDispatcher, l.ZeroLogger).
		WithNotificationModel(l.svcCtx.UserNotificationsModel)
	result, err := service.SendChatMessage(l.ctx, req.SenderId, req.ReceiverId, req.Content, req.ClientMsgId)
	if err != nil {
		l.Error(constants.CREATE_MESSAGE_ERROR + ": " + err.Error())
		if businessErr, ok := exceptions.IsBusinessError(err); ok {
			return nil, businessErr
		}
		return nil, exceptions.NewInternalServerError(constants.CREATE_MESSAGE_ERROR, err.Error())
	}
	l.Info(constants.CHAT_MESSAGE_SEND_SUCCESS)
	resp = &types.ChatSendMessageResp{
		MessageId:   result.MessageID,
		ClientMsgId: req.ClientMsgId,
	}

	return
}
