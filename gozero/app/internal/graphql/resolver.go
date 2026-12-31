package graphql

import (
	"app/common/constants"
	"context"

	"app/common/exceptions"
	"app/common/keys"
	"app/common/validation"
	"app/internal/svc"
)

// Resolver 持有子图 resolver 使用的业务服务与参数校验器
type Resolver struct {
	services  *svc.ServiceContext
	validator *validation.RequestValidator
}

func viewerID(ctx context.Context) int64 {
	id, _ := ctx.Value(keys.UserIDKey).(int64)
	return id
}

func requireViewer(ctx context.Context) (int64, error) {
	id := viewerID(ctx)
	if id <= 0 {
		return 0, exceptions.NewUnauthorizedErrorSame(constants.GRAPHQL_LOGIN_REQUIRED)
	}
	return id, nil
}
