package chatMessages

import (
	"errors"

	"app/common/constants"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

var ErrNotFound = sqlx.ErrNotFound

// ErrIdempotencyConflict 客户端消息幂等键已用于不同的接收者或内容
var ErrIdempotencyConflict = errors.New(constants.CHAT_IDEMPOTENCY_CONFLICT_ERROR)
