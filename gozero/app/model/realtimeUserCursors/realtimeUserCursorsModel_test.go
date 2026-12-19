package realtimeUserCursors

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

type cursorTestResult struct {
	lastID int64
	rows   int64
}

// LastInsertId 返回固定自增主键
func (r cursorTestResult) LastInsertId() (int64, error) { return r.lastID, nil }

// RowsAffected 返回固定影响行数
func (r cursorTestResult) RowsAffected() (int64, error) { return r.rows, nil }

type cursorTestConn struct {
	sqlx.SqlConn
	execQueries      []string
	execArgs         [][]any
	execErr          error
	queryRowQueries  []string
	queryRowArgs     [][]any
	queryRowCallback func(v any) error
}

// ExecCtx 记录 SQL 与参数并返回固定结果或预设错误
func (c *cursorTestConn) ExecCtx(_ context.Context, query string, args ...any) (sql.Result, error) {
	c.execQueries = append(c.execQueries, query)
	c.execArgs = append(c.execArgs, append([]any(nil), args...))
	if c.execErr != nil {
		return nil, c.execErr
	}
	return cursorTestResult{rows: 1}, nil
}

// QueryRowCtx 记录查询与参数并调用测试回调填充结果
func (c *cursorTestConn) QueryRowCtx(_ context.Context, v any, query string, args ...any) error {
	c.queryRowQueries = append(c.queryRowQueries, query)
	c.queryRowArgs = append(c.queryRowArgs, append([]any(nil), args...))
	if c.queryRowCallback != nil {
		return c.queryRowCallback(v)
	}
	return nil
}

func newCursorTestModel() (*customRealtimeUserCursorsModel, *cursorTestConn) {
	conn := &cursorTestConn{}
	return &customRealtimeUserCursorsModel{
		defaultRealtimeUserCursorsModel: newRealtimeUserCursorsModel(conn),
	}, conn
}

// TestRealtimeUserCursorsGetSequenceHandlesFoundMissingAndError 校验查询游标存在、缺失和数据库失败三种结果
func TestRealtimeUserCursorsGetSequenceHandlesFoundMissingAndError(t *testing.T) {
	tests := []struct {
		name     string
		callback func(v any) error
		want     uint64
		wantErr  error
	}{
		{
			name: "存在记录返回最后序号",
			callback: func(v any) error {
				cursor, ok := v.(*RealtimeUserCursors)
				if !ok {
					t.Fatalf("查询目标不是游标记录: %T", v)
				}
				cursor.LastSeq = 18
				return nil
			},
			want: 18,
		},
		{
			name:     "记录不存在返回零值",
			callback: func(v any) error { return sqlx.ErrNotFound },
			want:     0,
		},
		{
			name:     "数据库失败返回错误",
			callback: func(v any) error { return errors.New("db down") },
			want:     0,
			wantErr:  errors.New("db down"),
		},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			model, conn := newCursorTestModel()
			conn.queryRowCallback = test.callback

			sequence, err := model.GetSequence(context.Background(), 7, "chat")

			if test.wantErr != nil {
				if err == nil || err.Error() != test.wantErr.Error() {
					t.Fatalf("错误结果不正确: %v", err)
				}
			} else if err != nil {
				t.Fatalf("查询失败: %v", err)
			}
			if sequence != test.want {
				t.Fatalf("游标序号 = %d，期望 %d", sequence, test.want)
			}
			if len(conn.queryRowQueries) != 1 || !strings.Contains(conn.queryRowQueries[0], "realtime_user_cursors") {
				t.Fatalf("查询语句不正确: %v", conn.queryRowQueries)
			}
			if len(conn.queryRowArgs[0]) != 2 || conn.queryRowArgs[0][0] != int64(7) || conn.queryRowArgs[0][1] != "chat" {
				t.Fatalf("查询参数不正确: %v", conn.queryRowArgs)
			}
		})
	}
}

// TestRealtimeUserCursorsLockSequenceEnsuresRowAndLocksForUpdate 校验构造行并加锁读取序号
func TestRealtimeUserCursorsLockSequenceEnsuresRowAndLocksForUpdate(t *testing.T) {
	model, conn := newCursorTestModel()
	conn.queryRowCallback = func(v any) error {
		sequence, ok := v.(*uint64)
		if !ok {
			t.Fatalf("查询目标不是序号指针: %T", v)
		}
		*sequence = 9
		return nil
	}

	sequence, err := model.LockSequence(context.Background(), 7, "notification")
	if err != nil {
		t.Fatalf("锁定游标失败: %v", err)
	}
	if sequence != 9 {
		t.Fatalf("游标序号 = %d，期望 9", sequence)
	}
	if len(conn.execQueries) != 1 || !strings.Contains(conn.execQueries[0], "on duplicate key update") {
		t.Fatalf("游标构造语句不正确: %v", conn.execQueries)
	}
	if len(conn.execArgs[0]) != 2 || conn.execArgs[0][0] != int64(7) || conn.execArgs[0][1] != "notification" {
		t.Fatalf("游标构造参数不正确: %v", conn.execArgs)
	}
	if len(conn.queryRowQueries) != 1 || !strings.Contains(conn.queryRowQueries[0], "for update") {
		t.Fatalf("游标查询缺少行锁: %v", conn.queryRowQueries)
	}
	if len(conn.queryRowArgs[0]) != 2 || conn.queryRowArgs[0][0] != int64(7) || conn.queryRowArgs[0][1] != "notification" {
		t.Fatalf("游标查询参数不正确: %v", conn.queryRowArgs)
	}
}

// TestRealtimeUserCursorsLockSequenceReturnsExecAndQueryErrors 校验构造行或读取序号失败时返回错误
func TestRealtimeUserCursorsLockSequenceReturnsExecAndQueryErrors(t *testing.T) {
	t.Run("构造游标失败", func(t *testing.T) {
		model, conn := newCursorTestModel()
		conn.execErr = errors.New("insert failed")

		if _, err := model.LockSequence(context.Background(), 7, "chat"); err == nil || !strings.Contains(err.Error(), "insert failed") {
			t.Fatalf("构造游标失败应返回错误: %v", err)
		}
		if len(conn.queryRowQueries) != 0 {
			t.Fatalf("构造游标失败不应继续查询: %v", conn.queryRowQueries)
		}
	})

	t.Run("读取游标失败", func(t *testing.T) {
		model, conn := newCursorTestModel()
		conn.queryRowCallback = func(any) error { return errors.New("select failed") }

		if _, err := model.LockSequence(context.Background(), 7, "chat"); err == nil || !strings.Contains(err.Error(), "select failed") {
			t.Fatalf("读取游标失败应返回错误: %v", err)
		}
	})
}

// TestRealtimeUserCursorsSaveSequenceUpdatesCursor 校验保存序号使用序号、用户和流类型参数并透传错误
func TestRealtimeUserCursorsSaveSequenceUpdatesCursor(t *testing.T) {
	model, conn := newCursorTestModel()

	if err := model.SaveSequence(context.Background(), 7, "chat", 12); err != nil {
		t.Fatalf("保存游标失败: %v", err)
	}
	if len(conn.execQueries) != 1 || !strings.Contains(conn.execQueries[0], "update") ||
		!strings.Contains(conn.execQueries[0], "last_seq") {
		t.Fatalf("游标更新语句不正确: %v", conn.execQueries)
	}
	if len(conn.execArgs[0]) != 3 || conn.execArgs[0][0] != uint64(12) ||
		conn.execArgs[0][1] != int64(7) || conn.execArgs[0][2] != "chat" {
		t.Fatalf("游标更新参数不正确: %v", conn.execArgs)
	}

	conn.execErr = errors.New("update failed")
	if err := model.SaveSequence(context.Background(), 7, "chat", 13); err == nil || !strings.Contains(err.Error(), "update failed") {
		t.Fatalf("游标更新失败应返回错误: %v", err)
	}
}
