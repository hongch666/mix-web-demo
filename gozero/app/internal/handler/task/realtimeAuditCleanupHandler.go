// Code scaffolded by goctl. Safe to edit.

package task

import (
	"net/http"

	"app/common/constants"
	"app/common/utils"
	"app/internal/logic/task"
	"app/internal/middleware"
	"app/internal/svc"
	"app/internal/types"

	"github.com/zeromicro/go-zero/rest/httpx"
)

// 手动触发连接审计超时清理任务
func RealtimeAuditCleanupHandler(svcCtx *svc.ServiceContext) http.HandlerFunc {
	handler := func(w http.ResponseWriter, r *http.Request) {
		var req types.RealtimeAuditCleanupReq
		if err := httpx.Parse(r, &req); err != nil {
			utils.HandleErrorWithCode(w, err, constants.HttpBadRequest)
			return
		}

		l := task.NewRealtimeAuditCleanupLogic(r.Context(), svcCtx)
		resp, err := l.RealtimeAuditCleanup(&req)
		if err != nil {
			utils.HandleError(w, err)
			return
		}
		utils.Success(w, resp)
	}
	return middleware.ApplyApiLogSkipMq(svcCtx.RabbitMQPublisher, svcCtx.Logger, handler, "手动触发连接审计超时清理任务")
}
