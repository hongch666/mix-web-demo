package realtimeConnections

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"
	"time"

	"app/common/constants"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

type connectionTestResult struct {
	rows int64
}

// LastInsertId 返回固定自增主键
func (r connectionTestResult) LastInsertId() (int64, error) { return 0, nil }

// RowsAffected 返回固定影响行数
func (r connectionTestResult) RowsAffected() (int64, error) { return r.rows, nil }

type connectionExecCall struct {
	query string
	args  []any
}

type connectionTestConn struct {
	sqlx.SqlConn
	txCount  int
	execs    []connectionExecCall
	execFunc func(call connectionExecCall) (sql.Result, error)
}

// ExecCtx 记录执行语句并按测试回调返回结果或错误
func (c *connectionTestConn) ExecCtx(_ context.Context, query string, args ...any) (sql.Result, error) {
	call := connectionExecCall{query: query, args: append([]any(nil), args...)}
	c.execs = append(c.execs, call)
	if c.execFunc != nil {
		return c.execFunc(call)
	}
	return connectionTestResult{rows: 1}, nil
}

// TransactCtx 以当前连接充当事务会话执行回调并记录事务次数
func (c *connectionTestConn) TransactCtx(ctx context.Context, fn func(context.Context, sqlx.Session) error) error {
	c.txCount++
	return fn(ctx, c)
}

func newConnectionTestModel() (*customRealtimeConnectionsModel, *connectionTestConn) {
	conn := &connectionTestConn{}
	return &customRealtimeConnectionsModel{
		defaultRealtimeConnectionsModel: newRealtimeConnectionsModel(conn),
	}, conn
}

// TestRealtimeConnectionsWriteBatchPersistsOpenAndClosedInOrder 校验批量事件在同一事务内按开、关顺序写入
func TestRealtimeConnectionsWriteBatchPersistsOpenAndClosedInOrder(t *testing.T) {
	model, conn := newConnectionTestModel()
	connectedAt := time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
	disconnectedAt := connectedAt.Add(1500 * time.Millisecond)
	events := []Event{
		{
			ConnectionID: "ws-1", ConnectionType: "ws", UserID: 7, InstanceID: "pod:8082",
			RemoteAddr: "127.0.0.1", UserAgent: "agent", ConnectedAt: connectedAt,
		},
		{
			ConnectionID: "ws-1", ConnectionType: "ws", UserID: 7, InstanceID: "pod:8082",
			ConnectedAt: connectedAt, DisconnectedAt: disconnectedAt,
			CloseReason: constants.CloseReasonClientDisconnect,
		},
	}

	if err := model.WriteBatch(context.Background(), events); err != nil {
		t.Fatalf("写入连接审计批次失败: %v", err)
	}
	if conn.txCount != 1 {
		t.Fatalf("应开启 1 个事务，实际 %d", conn.txCount)
	}
	if len(conn.execs) != 2 {
		t.Fatalf("应执行建连与断连各一条 SQL，实际 %d 条", len(conn.execs))
	}

	openCall := conn.execs[0]
	if !strings.Contains(openCall.query, "INSERT INTO") ||
		!strings.Contains(openCall.query, "realtime_connections") ||
		!strings.Contains(openCall.query, "ON DUPLICATE KEY UPDATE") {
		t.Fatalf("建连语句不正确: %s", openCall.query)
	}
	if len(openCall.args) != 7 {
		t.Fatalf("建连参数数量不正确: %d", len(openCall.args))
	}
	if openCall.args[0] != "ws-1" || openCall.args[1] != "ws" || openCall.args[2] != int64(7) ||
		openCall.args[3] != "pod:8082" || openCall.args[4] != "127.0.0.1" || openCall.args[5] != "agent" {
		t.Fatalf("建连参数不正确: %v", openCall.args)
	}
	if connected, ok := openCall.args[6].(time.Time); !ok || !connected.Equal(connectedAt) {
		t.Fatalf("建连时间参数不正确: %v", openCall.args[6])
	}

	closeCall := conn.execs[1]
	if !strings.Contains(closeCall.query, "UPDATE") ||
		!strings.Contains(closeCall.query, "status = 'closed'") ||
		!strings.Contains(closeCall.query, "WHERE connection_id = ? AND status = 'open'") {
		t.Fatalf("断连语句不正确: %s", closeCall.query)
	}
	if len(closeCall.args) != 4 {
		t.Fatalf("断连参数数量不正确: %d", len(closeCall.args))
	}
	if closedAt, ok := closeCall.args[0].(time.Time); !ok || !closedAt.Equal(disconnectedAt) {
		t.Fatalf("断连时间参数不正确: %v", closeCall.args[0])
	}
	if closeCall.args[1] != int64(1500) || closeCall.args[2] != constants.CloseReasonClientDisconnect || closeCall.args[3] != "ws-1" {
		t.Fatalf("断连参数不正确: %v", closeCall.args)
	}
}

// TestRealtimeConnectionsWriteBatchSkipsEmptyAndStopsOnError 校验空批次不触达数据库，失败时终止后续写入
func TestRealtimeConnectionsWriteBatchSkipsEmptyAndStopsOnError(t *testing.T) {
	t.Run("空批次", func(t *testing.T) {
		model, conn := newConnectionTestModel()

		if err := model.WriteBatch(context.Background(), nil); err != nil {
			t.Fatalf("空批次不应失败: %v", err)
		}
		if conn.txCount != 0 || len(conn.execs) != 0 {
			t.Fatalf("空批次不应访问数据库: tx=%d execs=%d", conn.txCount, len(conn.execs))
		}
	})

	t.Run("建连失败终止", func(t *testing.T) {
		model, conn := newConnectionTestModel()
		conn.execFunc = func(call connectionExecCall) (sql.Result, error) {
			if strings.Contains(call.query, "INSERT INTO") {
				return nil, errors.New("insert failed")
			}
			return connectionTestResult{rows: 1}, nil
		}
		events := []Event{
			{ConnectionID: "ws-1", ConnectionType: "ws", UserID: 7, ConnectedAt: time.Now()},
			{ConnectionID: "ws-1", ConnectedAt: time.Now(), DisconnectedAt: time.Now().Add(time.Second)},
		}

		err := model.WriteBatch(context.Background(), events)
		if err == nil || !strings.Contains(err.Error(), "insert failed") {
			t.Fatalf("建连失败应返回错误: %v", err)
		}
		if len(conn.execs) != 1 {
			t.Fatalf("建连失败后不应继续执行断连: %d", len(conn.execs))
		}
	})

	t.Run("断连失败", func(t *testing.T) {
		model, conn := newConnectionTestModel()
		conn.execFunc = func(call connectionExecCall) (sql.Result, error) {
			if strings.Contains(call.query, "UPDATE") {
				return nil, errors.New("update failed")
			}
			return connectionTestResult{rows: 1}, nil
		}

		err := model.WriteBatch(context.Background(), []Event{{
			ConnectionID: "ws-1", ConnectedAt: time.Now(), DisconnectedAt: time.Now().Add(time.Second),
		}})
		if err == nil || !strings.Contains(err.Error(), "update failed") {
			t.Fatalf("断连失败应返回错误: %v", err)
		}
	})
}

// TestRealtimeConnectionsCloseInstanceConnections 校验按实例关闭遗留连接使用实例号与重启原因
func TestRealtimeConnectionsCloseInstanceConnections(t *testing.T) {
	model, conn := newConnectionTestModel()
	at := time.Date(2026, 12, 19, 11, 0, 0, 0, time.UTC)

	if err := model.CloseInstanceConnections(context.Background(), "pod:8082", at); err != nil {
		t.Fatalf("关闭实例遗留连接失败: %v", err)
	}
	if len(conn.execs) != 1 {
		t.Fatalf("应执行 1 条更新语句，实际 %d 条", len(conn.execs))
	}
	call := conn.execs[0]
	if !strings.Contains(call.query, "WHERE instance_id = ? AND status = 'open'") {
		t.Fatalf("实例关闭条件不正确: %s", call.query)
	}
	if len(call.args) != 4 || call.args[2] != constants.CloseReasonInstanceRestart || call.args[3] != "pod:8082" {
		t.Fatalf("实例关闭参数不正确: %v", call.args)
	}
	for index := 0; index < 2; index++ {
		if value, ok := call.args[index].(time.Time); !ok || !value.Equal(at) {
			t.Fatalf("第 %d 个时间参数不正确: %v", index, call.args[index])
		}
	}

	conn.execFunc = func(connectionExecCall) (sql.Result, error) { return nil, errors.New("close failed") }
	if err := model.CloseInstanceConnections(context.Background(), "pod:8082", at); err == nil {
		t.Fatal("更新失败应返回错误")
	}
}

// TestRealtimeConnectionsMarkExpiredConnections 校验超时清理按阈值标记 assumed_dead 并透传错误
func TestRealtimeConnectionsMarkExpiredConnections(t *testing.T) {
	model, conn := newConnectionTestModel()
	before := time.Date(2026, 12, 19, 9, 0, 0, 0, time.UTC)

	if err := model.MarkExpiredConnections(context.Background(), before); err != nil {
		t.Fatalf("清理超时连接失败: %v", err)
	}
	if len(conn.execs) != 1 {
		t.Fatalf("应执行 1 条更新语句，实际 %d 条", len(conn.execs))
	}
	call := conn.execs[0]
	if !strings.Contains(call.query, "WHERE status = 'open' AND connected_at < ?") {
		t.Fatalf("超时连接条件不正确: %s", call.query)
	}
	if len(call.args) != 2 || call.args[0] != constants.CloseReasonAssumedDead {
		t.Fatalf("超时连接参数不正确: %v", call.args)
	}
	if value, ok := call.args[1].(time.Time); !ok || !value.Equal(before) {
		t.Fatalf("超时阈值参数不正确: %v", call.args[1])
	}

	conn.execFunc = func(connectionExecCall) (sql.Result, error) { return nil, errors.New("expire failed") }
	if err := model.MarkExpiredConnections(context.Background(), before); err == nil {
		t.Fatal("更新失败应返回错误")
	}
}
