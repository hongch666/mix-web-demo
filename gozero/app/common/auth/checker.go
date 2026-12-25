package auth

import "context"

// AdminChecker 管理员身份查询窄接口，供 HTTP 中间件、gRPC 拦截器与组合根统一注入复用
// 由公共契约包定义，避免具体使用方之间互相依赖，实现方 SpringClient 通过结构类型天然满足
type AdminChecker interface {
	IsAdminUser(ctx context.Context, userID int64) (bool, error)
}
