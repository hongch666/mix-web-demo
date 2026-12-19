// Code scaffolded by goctl. Safe to edit.

package chat

import (
	"net/http"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"
	"app/internal/logic/chat"
	"app/internal/middleware"
	"app/internal/svc"
	"app/internal/types"

	"github.com/zeromicro/go-zero/rest/httpx"
)

// SSE连接
func ChatSSEHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	return middleware.ApplyApiLog(svcCtx.RabbitMQPublisher, svcCtx.Logger, func(w http.ResponseWriter, r *http.Request) {
		var req types.ChatSSEConnectReq
		if err := httpx.Parse(r, &req); err != nil {
			utils.HandleErrorWithCode(w, err, constants.HttpBadRequest)
			return
		}

		l := chat.NewChatSSELogic(r.Context(), svcCtx)
		userID, err := l.ResolveUserID(&req, r.Header.Get(constants.HeaderUserID))
		if err != nil {
			utils.HandleError(w, err)
			return
		}
		if !svcCtx.SSEHub.CanAcceptConnection(userID) {
			utils.HandleError(w, exceptions.NewBusinessErrorSame(constants.HttpTooManyRequests, constants.REALTIME_CONNECTION_LIMIT_ERROR))
			return
		}

		// 用带请求上下文的 logger，避免与根 logger（context.Background）一样丢失 trace_id
		l.Info(constants.SSE_CONNECTION_ESTABLISHED_MESSAGE)

		// 委托给 SSEHub 处理连接的完整生命周期
		svcCtx.SSEHub.HandleConnection(w, r, userID, req.LastMessageSeq, req.LastNotificationSeq)
	}, "SSE连接")
}
