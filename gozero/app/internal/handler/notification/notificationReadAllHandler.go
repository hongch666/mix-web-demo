// Code scaffolded by goctl. Safe to edit.

package notification

import (
	"net/http"

	"app/common/constants"
	"app/common/utils"
	"app/internal/logic/notification"
	"app/internal/middleware"
	"app/internal/svc"
	"app/internal/types"

	"github.com/zeromicro/go-zero/rest/httpx"
)

// 标记全部通知已读
func NotificationReadAllHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	handler := func(w http.ResponseWriter, r *http.Request) {
		var req types.NotificationReadAllReq
		if err := httpx.Parse(r, &req); err != nil {
			utils.HandleErrorWithCode(w, err, constants.HttpBadRequest)
			return
		}

		l := notification.NewNotificationReadAllLogic(r.Context(), svcCtx)
		resp, err := l.NotificationReadAll(&req)
		if err != nil {
			utils.HandleError(w, err)
			return
		}
		utils.Success(w, resp)
	}
	return middleware.ApplyApiLog(svcCtx.RabbitMQPublisher, svcCtx.Logger, handler, "标记全部通知已读")
}
