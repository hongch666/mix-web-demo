package realtimeConnections

import (
	"context"
	"fmt"
	"time"

	"app/common/constants"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

var _ RealtimeConnectionsModel = (*customRealtimeConnectionsModel)(nil)

type (
	// Event 保存一条连接审计事件，DisconnectedAt 为零值时表示连接建立记录
	Event struct {
		ConnectionID   string
		ConnectionType string
		UserID         int64
		InstanceID     string
		RemoteAddr     string
		UserAgent      string
		ConnectedAt    time.Time
		DisconnectedAt time.Time
		CloseReason    string
	}
	// RealtimeConnectionsModel 在 goctl 生成的基础 CRUD 接口上补充连接审计业务 SQL 能力
	RealtimeConnectionsModel interface {
		realtimeConnectionsModel
		// WriteBatch 在一个事务内按事件顺序写入连接建立与关闭记录
		WriteBatch(context.Context, []Event) error
		// CloseInstanceConnections 关闭指定实例遗留的未断开连接
		CloseInstanceConnections(context.Context, string, time.Time) error
		// MarkExpiredConnections 将长时间未断开的连接标记为 assumed_dead
		MarkExpiredConnections(context.Context, time.Time) error
	}
	// customRealtimeConnectionsModel 基于生成模型扩展连接审计业务方法
	customRealtimeConnectionsModel struct {
		*defaultRealtimeConnectionsModel
	}
)

// NewRealtimeConnectionsModel 创建连接审计模型实例
func NewRealtimeConnectionsModel(conn sqlx.SqlConn) RealtimeConnectionsModel {
	return &customRealtimeConnectionsModel{
		defaultRealtimeConnectionsModel: newRealtimeConnectionsModel(conn),
	}
}

// WriteBatch 在一个事务内顺序写入连接建立与关闭事件，保证同一连接先开后关
func (m *customRealtimeConnectionsModel) WriteBatch(ctx context.Context, events []Event) error {
	if len(events) == 0 {
		return nil
	}
	return m.conn.TransactCtx(ctx, func(txCtx context.Context, session sqlx.Session) error {
		txModel := &customRealtimeConnectionsModel{
			defaultRealtimeConnectionsModel: newRealtimeConnectionsModel(sqlx.NewSqlConnFromSession(session)),
		}
		for _, event := range events {
			if event.DisconnectedAt.IsZero() {
				if err := txModel.insertOpen(txCtx, event); err != nil {
					return err
				}
				continue
			}
			if err := txModel.markClosed(txCtx, event); err != nil {
				return err
			}
		}
		return nil
	})
}

// CloseInstanceConnections 将指定实例上一次运行遗留的 open 连接置为 instance_restart
func (m *customRealtimeConnectionsModel) CloseInstanceConnections(ctx context.Context, instanceID string, at time.Time) error {
	_, err := m.conn.ExecCtx(ctx, `
		UPDATE realtime_connections
		SET status = 'closed', disconnected_at = ?, duration_ms = TIMESTAMPDIFF(MICROSECOND, connected_at, ?) / 1000,
			close_reason = ?
		WHERE instance_id = ? AND status = 'open'
	`, at, at, constants.CloseReasonInstanceRestart, instanceID)
	return err
}

// MarkExpiredConnections 将 connected_at 早于阈值的 open 连接标记为 assumed_dead
func (m *customRealtimeConnectionsModel) MarkExpiredConnections(ctx context.Context, before time.Time) error {
	_, err := m.conn.ExecCtx(ctx, `
		UPDATE realtime_connections
		SET status = 'closed', disconnected_at = CURRENT_TIMESTAMP(3),
			duration_ms = TIMESTAMPDIFF(MICROSECOND, connected_at, CURRENT_TIMESTAMP(3)) / 1000,
			close_reason = ?
		WHERE status = 'open' AND connected_at < ?
	`, constants.CloseReasonAssumedDead, before)
	return err
}

// insertOpen 插入一条状态为 open 的连接建立记录，重复连接 ID 时保持幂等
func (m *customRealtimeConnectionsModel) insertOpen(ctx context.Context, event Event) error {
	_, err := m.conn.ExecCtx(ctx, fmt.Sprintf(`
		INSERT INTO %s
			(connection_id, connection_type, user_id, instance_id, remote_addr, user_agent, status, connected_at)
		VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
		ON DUPLICATE KEY UPDATE connection_id = connection_id
	`, m.table), event.ConnectionID, event.ConnectionType, event.UserID, event.InstanceID, event.RemoteAddr, event.UserAgent, event.ConnectedAt)
	return err
}

// markClosed 将 open 连接置为 closed 并写入断开时间、时长与关闭原因
func (m *customRealtimeConnectionsModel) markClosed(ctx context.Context, event Event) error {
	_, err := m.conn.ExecCtx(ctx, fmt.Sprintf(`
		UPDATE %s
		SET status = 'closed', disconnected_at = ?, duration_ms = ?, close_reason = ?
		WHERE connection_id = ? AND status = 'open'
	`, m.table), event.DisconnectedAt, event.DisconnectedAt.Sub(event.ConnectedAt).Milliseconds(), event.CloseReason, event.ConnectionID)
	return err
}
