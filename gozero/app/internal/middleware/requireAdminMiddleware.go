package middleware

import (
	"context"
	"fmt"
	"net/http"

	"app/common/auth"
	"app/common/constants"
	"app/common/exceptions"
	"app/common/keys"
	"app/common/utils"
)

// RequireAdminMiddleware 仅允许管理员访问的外部接口鉴权中间件，身份取自网关透传的请求头上下文
type RequireAdminMiddleware struct {
	adminChecker auth.AdminChecker
	*utils.ZeroLogger
}

// NewRequireAdminMiddleware 创建管理员访问校验中间件
func NewRequireAdminMiddleware(adminChecker auth.AdminChecker, logger *utils.ZeroLogger) *RequireAdminMiddleware {
	return &RequireAdminMiddleware{
		adminChecker: adminChecker,
		ZeroLogger:   logger,
	}
}

// Handle 校验当前请求用户已登录且具备管理员角色，通过后放行到下游 Handler
func (m *RequireAdminMiddleware) Handle(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if err := requireAdminRole(r.Context(), m.adminChecker); err != nil {
			if m.ZeroLogger != nil {
				m.ZeroLogger.WithContext(r.Context()).Warningf(
					constants.REQUIRE_ADMIN_LOG_FAILED, r.URL.Path, err)
			}
			utils.HandleError(w, err)
			return
		}
		next(w, r)
	}
}

// requireAdminRole 校验上下文用户 ID 有效且管理员查询结果为 true，否则返回未登录或 403/500 业务错误
func requireAdminRole(ctx context.Context, checker auth.AdminChecker) error {
	userID, _ := ctx.Value(keys.UserIDKey).(int64)
	if userID <= 0 {
		return exceptions.NewUnauthorizedErrorSame(constants.USER_IDENTITY_MISSING)
	}
	if checker == nil {
		return exceptions.NewForbiddenErrorSame(constants.ADMIN_REQUIRED)
	}
	isAdmin, err := checker.IsAdminUser(ctx, userID)
	if err != nil {
		return exceptions.NewInternalServerError(
			constants.ADMIN_PERMISSION_CHECK_FAILED,
			fmt.Sprintf("%v", err),
		)
	}
	if !isAdmin {
		return exceptions.NewForbiddenErrorSame(constants.ADMIN_REQUIRED)
	}
	return nil
}
