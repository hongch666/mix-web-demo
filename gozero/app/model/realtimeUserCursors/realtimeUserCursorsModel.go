package realtimeUserCursors

import (
	"context"
	"errors"
	"fmt"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

var _ RealtimeUserCursorsModel = (*customRealtimeUserCursorsModel)(nil)

type (
	// RealtimeUserCursorsModel 在 goctl 生成的基础 CRUD 接口上补充用户数据流游标业务 SQL 能力
	RealtimeUserCursorsModel interface {
		realtimeUserCursorsModel
		// GetSequence 查询用户指定数据流的最后分配序号，记录不存在时返回 0
		GetSequence(context.Context, int64, string) (uint64, error)
		// LockSequence 确保游标行存在并加行锁读取当前序号，供事务内更新使用
		LockSequence(context.Context, int64, string) (uint64, error)
		// SaveSequence 在事务内更新用户指定数据流的最后分配序号
		SaveSequence(context.Context, int64, string, uint64) error
	}
	// customRealtimeUserCursorsModel 基于生成模型扩展游标业务方法
	customRealtimeUserCursorsModel struct {
		*defaultRealtimeUserCursorsModel
	}
)

// NewRealtimeUserCursorsModel 创建实时数据流游标模型实例
func NewRealtimeUserCursorsModel(conn sqlx.SqlConn) RealtimeUserCursorsModel {
	return &customRealtimeUserCursorsModel{
		defaultRealtimeUserCursorsModel: newRealtimeUserCursorsModel(conn),
	}
}

// GetSequence 查询用户指定数据流的最后分配序号，记录不存在时返回 0
func (m *customRealtimeUserCursorsModel) GetSequence(ctx context.Context, userID int64, streamType string) (uint64, error) {
	cursor, err := m.FindOneByUserIdStreamType(ctx, userID, streamType)
	if err != nil {
		if errors.Is(err, ErrNotFound) {
			return 0, nil
		}
		return 0, err
	}
	return cursor.LastSeq, nil
}

// LockSequence 确保游标行存在并加行锁读取当前序号
func (m *customRealtimeUserCursorsModel) LockSequence(ctx context.Context, userID int64, streamType string) (uint64, error) {
	if _, err := m.conn.ExecCtx(ctx, fmt.Sprintf(
		"insert into %s (`user_id`, `stream_type`, `last_seq`) values (?, ?, 0) on duplicate key update `last_seq` = `last_seq`",
		m.table), userID, streamType); err != nil {
		return 0, err
	}
	var sequence uint64
	err := m.conn.QueryRowCtx(ctx, &sequence, fmt.Sprintf(
		"select `last_seq` from %s where `user_id` = ? and `stream_type` = ? for update",
		m.table), userID, streamType)
	return sequence, err
}

// SaveSequence 更新用户指定数据流的最后分配序号
func (m *customRealtimeUserCursorsModel) SaveSequence(ctx context.Context, userID int64, streamType string, sequence uint64) error {
	_, err := m.conn.ExecCtx(ctx, fmt.Sprintf(
		"update %s set `last_seq` = ? where `user_id` = ? and `stream_type` = ?",
		m.table), sequence, userID, streamType)
	return err
}
