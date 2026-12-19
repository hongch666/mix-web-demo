package chatMessages

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"testing"
	"time"

	"app/model/realtimeUserCursors"

	"github.com/stretchr/testify/assert"
	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

// insertResult 固定自增主键与影响行数的 sql.Result 替身
type insertResult struct{}

// LastInsertId 返回固定主键，供回填逻辑断言
func (insertResult) LastInsertId() (int64, error) { return 42, nil }

// RowsAffected 返回固定影响行数
func (insertResult) RowsAffected() (int64, error) { return 1, nil }

// recordConn 记录 ExecCtx 收到的 SQL 与参数，未使用的方法由嵌入的接口兜底
type recordConn struct {
	sqlx.SqlConn
	execQuery string
	execArgs  []any
}

// ExecCtx 记录 SQL 与参数并返回固定结果
func (c *recordConn) ExecCtx(_ context.Context, query string, args ...any) (sql.Result, error) {
	c.execQuery = query
	c.execArgs = args
	return insertResult{}, nil
}

// QueryRowCtx 按查询类型填充固定记录，模拟游标读取、幂等查询与插入后按主键回查
func (c *recordConn) QueryRowCtx(_ context.Context, v any, query string, _ ...any) error {
	if strings.Contains(query, "realtime_user_cursors") {
		if sequence, ok := v.(*uint64); ok {
			*sequence = 0
		}
		return nil
	}
	if strings.Contains(query, "where `sender_id` = ? and `client_msg_id` = ?") {
		return sqlx.ErrNotFound
	}
	if strings.Contains(query, "where `id` = ?") {
		if message, ok := v.(*ChatMessages); ok {
			*message = ChatMessages{Id: 42, SenderId: 1, ReceiverId: 2, Content: "hello"}
		}
	}
	return nil
}

// TransactCtx 用当前记录连接充当事务会话执行回调，供幂等插入测试使用
func (c *recordConn) TransactCtx(_ context.Context, fn func(context.Context, sqlx.Session) error) error {
	return fn(context.Background(), c)
}

// newRecordModel 组合记录型连接构造模型实例
func newRecordModel() (*customChatMessagesModel, *recordConn) {
	conn := &recordConn{}
	return &customChatMessagesModel{defaultChatMessagesModel: newChatMessagesModel(conn)}, conn
}

// TestCustomChatMessagesModelInsertSkipsGeneratedColumns 校验生成的插入语句不写虚拟生成列，避免 MySQL 报 3105
func TestCustomChatMessagesModelInsertSkipsGeneratedColumns(t *testing.T) {
	model, conn := newRecordModel()

	_, err := model.Insert(context.Background(), &ChatMessages{SenderId: 1, ReceiverId: 2, Content: "hello"})

	assert.NoError(t, err)
	assert.NotContains(t, conn.execQuery, "conversation_low")
	assert.NotContains(t, conn.execQuery, "conversation_high")
	assert.NotContains(t, conn.execQuery, "created_at")
	assert.Equal(t, []any{int64(1), int64(2), "hello", sql.NullString{}, uint64(0), int64(0)}, conn.execArgs)
}

// TestCustomChatMessagesModelUpdateSkipsGeneratedColumns 校验生成的更新语句不写生成列与 created_at
func TestCustomChatMessagesModelUpdateSkipsGeneratedColumns(t *testing.T) {
	model, conn := newRecordModel()

	err := model.Update(context.Background(), &ChatMessages{Id: 7, SenderId: 1, ReceiverId: 2, Content: "hello", IsRead: 1})

	assert.NoError(t, err)
	assert.NotContains(t, conn.execQuery, "conversation_low")
	assert.NotContains(t, conn.execQuery, "conversation_high")
	assert.NotContains(t, conn.execQuery, "created_at")
	assert.Equal(t, []any{int64(1), int64(2), "hello", sql.NullString{}, uint64(0), int64(1), uint64(7)}, conn.execArgs)
}

// TestCustomChatMessagesModelCreateChatMessageBackfillsId 校验幂等插入后回填自增主键
func TestCustomChatMessagesModelCreateChatMessageBackfillsId(t *testing.T) {
	model, conn := newRecordModel()
	message := &ChatMessages{SenderId: 1, ReceiverId: 2, Content: "hello"}

	created, err := model.CreateChatMessageIdempotent(context.Background(), message, "client-1")

	assert.NoError(t, err)
	assert.True(t, created)
	assert.NotContains(t, conn.execQuery, "conversation_low")
	assert.Equal(t, uint64(42), message.Id)
}

type chatQueryCall struct {
	query string
	args  []any
}

type scriptedChatConn struct {
	sqlx.SqlConn
	execs          []chatQueryCall
	queryRowCalls  []chatQueryCall
	queryRowsCalls []chatQueryCall
	execFunc       func(query string, args []any) (sql.Result, error)
	queryRowFunc   func(v any, query string, args []any) error
	queryRowsFunc  func(v any, query string, args []any) error
}

// ExecCtx 记录执行语句并调用脚本回调或返回固定主键结果
func (c *scriptedChatConn) ExecCtx(_ context.Context, query string, args ...any) (sql.Result, error) {
	c.execs = append(c.execs, chatQueryCall{query: query, args: append([]any(nil), args...)})
	if c.execFunc != nil {
		return c.execFunc(query, args)
	}
	return insertResult{}, nil
}

// QueryRowCtx 记录单行查询并调用脚本回调
func (c *scriptedChatConn) QueryRowCtx(_ context.Context, v any, query string, args ...any) error {
	c.queryRowCalls = append(c.queryRowCalls, chatQueryCall{query: query, args: append([]any(nil), args...)})
	if c.queryRowFunc != nil {
		return c.queryRowFunc(v, query, args)
	}
	return nil
}

// QueryRowsCtx 记录多行查询并调用脚本回调
func (c *scriptedChatConn) QueryRowsCtx(_ context.Context, v any, query string, args ...any) error {
	c.queryRowsCalls = append(c.queryRowsCalls, chatQueryCall{query: query, args: append([]any(nil), args...)})
	if c.queryRowsFunc != nil {
		return c.queryRowsFunc(v, query, args)
	}
	return nil
}

// TransactCtx 以当前连接充当会话执行事务回调
func (c *scriptedChatConn) TransactCtx(ctx context.Context, fn func(context.Context, sqlx.Session) error) error {
	return fn(ctx, c)
}

func newScriptedChatModel() (*customChatMessagesModel, *scriptedChatConn) {
	conn := &scriptedChatConn{}
	return &customChatMessagesModel{defaultChatMessagesModel: newChatMessagesModel(conn)}, conn
}

func isCursorLockQuery(query string) bool {
	return strings.Contains(query, "select `last_seq` from `realtime_user_cursors`")
}

func isSenderClientLookup(query string) bool {
	return strings.Contains(query, "where `sender_id` = ? and `client_msg_id` = ?")
}

func isMessageFindByID(query string) bool {
	return strings.Contains(query, "from `chat_messages` where `id` = ?")
}

// TestChatMessagesCreateIdempotentRejectsNilMessage 校验空消息直接返回业务错误
func TestChatMessagesCreateIdempotentRejectsNilMessage(t *testing.T) {
	model, conn := newScriptedChatModel()

	created, err := model.CreateChatMessageIdempotent(context.Background(), nil, "client-1")
	if err == nil || created {
		t.Fatalf("空消息应返回错误: created=%v err=%v", created, err)
	}
	assert.Empty(t, conn.execs)
	assert.Empty(t, conn.queryRowCalls)
}

// TestChatMessagesCreateIdempotentAllocatesSequenceAndSavesCursor 校验新建消息按接收者游标分配序号并回写游标
func TestChatMessagesCreateIdempotentAllocatesSequenceAndSavesCursor(t *testing.T) {
	model, conn := newScriptedChatModel()
	conn.queryRowFunc = func(v any, query string, _ []any) error {
		switch {
		case isCursorLockQuery(query):
			sequence, ok := v.(*uint64)
			if !ok {
				t.Fatalf("游标查询目标不正确: %T", v)
			}
			*sequence = 5
			return nil
		case isSenderClientLookup(query):
			return sqlx.ErrNotFound
		case isMessageFindByID(query):
			message, ok := v.(*ChatMessages)
			if !ok {
				t.Fatalf("消息回查目标不正确: %T", v)
			}
			*message = ChatMessages{
				Id: 42, SenderId: 1, ReceiverId: 2, Content: "hello", ReceiverSeq: 6,
				ClientMsgId: sql.NullString{String: "client-1", Valid: true},
				CreatedAt:   time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
			}
			return nil
		default:
			return nil
		}
	}
	message := &ChatMessages{SenderId: 1, ReceiverId: 2, Content: "hello"}

	created, err := model.CreateChatMessageIdempotent(context.Background(), message, "client-1")
	if err != nil || !created {
		t.Fatalf("新建消息应成功: created=%v err=%v", created, err)
	}
	if message.Id != 42 || message.ReceiverSeq != 6 || !message.ClientMsgId.Valid || message.ClientMsgId.String != "client-1" {
		t.Fatalf("消息回填结果不正确: %+v", message)
	}

	var inserted bool
	var savedCursor bool
	for _, call := range conn.execs {
		if strings.Contains(call.query, "insert into `chat_messages`") {
			inserted = true
			if len(call.args) != 6 || call.args[4] != uint64(6) {
				t.Fatalf("消息插入参数不规范: %v", call.args)
			}
		}
		if strings.Contains(call.query, "update `realtime_user_cursors`") {
			savedCursor = true
			if len(call.args) != 3 || call.args[0] != uint64(6) || call.args[1] != int64(2) || call.args[2] != "chat" {
				t.Fatalf("聊天游标保存参数不正确: %v", call.args)
			}
		}
	}
	if !inserted || !savedCursor {
		t.Fatalf("缺少消息插入或游标保存: inserted=%v cursor=%v", inserted, savedCursor)
	}
}

// TestChatMessagesCreateIdempotentReturnsExistingAndDetectsConflict 校验同一幂等键返回原消息，内容或接收者变化返回冲突
func TestChatMessagesCreateIdempotentReturnsExistingAndDetectsConflict(t *testing.T) {
	t.Run("相同幂等键回填已有记录", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		conn.queryRowFunc = func(v any, query string, _ []any) error {
			switch {
			case isCursorLockQuery(query):
				*v.(*uint64) = 5
				return nil
			case isSenderClientLookup(query):
				*v.(*ChatMessages) = ChatMessages{
					Id: 77, SenderId: 1, ReceiverId: 2, Content: "hello", ReceiverSeq: 4,
				}
				return nil
			default:
				return nil
			}
		}
		message := &ChatMessages{SenderId: 1, ReceiverId: 2, Content: "hello"}

		created, err := model.CreateChatMessageIdempotent(context.Background(), message, "client-1")
		if err != nil || created {
			t.Fatalf("重复消息不应新建: created=%v err=%v", created, err)
		}
		if message.Id != 77 || message.ReceiverSeq != 4 {
			t.Fatalf("应回填已有消息: %+v", message)
		}
		for _, call := range conn.execs {
			if strings.Contains(call.query, "insert into `chat_messages`") ||
				strings.Contains(call.query, "update `realtime_user_cursors`") {
				t.Fatalf("重复消息不应插入消息或推进游标: %+v", call)
			}
		}
	})

	t.Run("幂等键内容冲突", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		conn.queryRowFunc = func(v any, query string, _ []any) error {
			switch {
			case isCursorLockQuery(query):
				*v.(*uint64) = 5
				return nil
			case isSenderClientLookup(query):
				*v.(*ChatMessages) = ChatMessages{Id: 77, SenderId: 1, ReceiverId: 2, Content: "other"}
				return nil
			default:
				return nil
			}
		}
		message := &ChatMessages{SenderId: 1, ReceiverId: 2, Content: "hello"}

		created, err := model.CreateChatMessageIdempotent(context.Background(), message, "client-1")
		if !errors.Is(err, ErrIdempotencyConflict) || created {
			t.Fatalf("相同幂等键不同内容应冲突: created=%v err=%v", created, err)
		}
	})
}

// TestChatMessagesCreateIdempotentReturnsLookupError 校验幂等查询数据库失败时不继续插入
func TestChatMessagesCreateIdempotentReturnsLookupError(t *testing.T) {
	model, conn := newScriptedChatModel()
	lookupErr := errors.New("lookup failed")
	conn.queryRowFunc = func(_ any, query string, _ []any) error {
		if isCursorLockQuery(query) {
			return nil
		}
		if isSenderClientLookup(query) {
			return lookupErr
		}
		return nil
	}

	message := &ChatMessages{SenderId: 1, ReceiverId: 2, Content: "hello"}
	created, err := model.CreateChatMessageIdempotent(context.Background(), message, "client-1")
	if !errors.Is(err, lookupErr) || created {
		t.Fatalf("幂等查询失败应返回错误: created=%v err=%v", created, err)
	}
	for _, call := range conn.execs {
		if strings.Contains(call.query, "insert into `chat_messages`") {
			t.Fatalf("幂等查询失败不应插入消息: %q", call.query)
		}
	}
}

// TestChatMessagesGetMessagesAfterSeq 校验补发分页多取一条、零页大小与查询失败
func TestChatMessagesGetMessagesAfterSeq(t *testing.T) {
	t.Run("按接收者序号升序截断", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		conn.queryRowsFunc = func(v any, query string, args []any) error {
			if !strings.Contains(query, "where receiver_id = ? and receiver_seq > ? order by receiver_seq asc limit ?") {
				t.Fatalf("补发查询语句不正确: %s", query)
			}
			target, ok := v.(*[]ChatMessages)
			if !ok {
				t.Fatalf("补发目标类型不正确: %T", v)
			}
			*target = []ChatMessages{
				{Id: 1, ReceiverId: 7, ReceiverSeq: 2},
				{Id: 2, ReceiverId: 7, ReceiverSeq: 3},
				{Id: 3, ReceiverId: 7, ReceiverSeq: 4},
			}
			if len(args) != 3 || args[0] != int64(7) || args[1] != uint64(1) || args[2] != 3 {
				t.Fatalf("补发查询参数不正确: %v", args)
			}
			return nil
		}

		rows, hasMore, err := model.GetMessagesAfterSeq(context.Background(), 7, 1, 2)
		if err != nil || len(rows) != 2 || rows[0].ReceiverSeq != 2 || rows[1].ReceiverSeq != 3 || !hasMore {
			t.Fatalf("补发结果不正确: rows=%+v hasMore=%v err=%v", rows, hasMore, err)
		}
	})

	t.Run("零页大小不查询", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		rows, hasMore, err := model.GetMessagesAfterSeq(context.Background(), 7, 1, 0)
		if err != nil || rows != nil || hasMore {
			t.Fatalf("零页大小应返回空结果: rows=%v hasMore=%v err=%v", rows, hasMore, err)
		}
		if len(conn.queryRowsCalls) != 0 {
			t.Fatalf("零页大小不应查询: %+v", conn.queryRowsCalls)
		}
	})

	t.Run("查询失败透传错误", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		conn.queryRowsFunc = func(any, string, []any) error { return errors.New("replay failed") }
		if _, _, err := model.GetMessagesAfterSeq(context.Background(), 7, 1, 2); err == nil {
			t.Fatal("补发查询失败应返回错误")
		}
	})
}

// TestChatMessagesGetChatSequence 校验聊天游标存在、缺失与失败分支
func TestChatMessagesGetChatSequence(t *testing.T) {
	t.Run("存在游标", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		conn.queryRowFunc = func(v any, query string, _ []any) error {
			if !strings.Contains(query, "realtime_user_cursors") ||
				!strings.Contains(query, "`stream_type` = ?") {
				t.Fatalf("聊天游标查询语句不正确: %s", query)
			}
			cursor, ok := v.(*realtimeUserCursors.RealtimeUserCursors)
			if !ok {
				t.Fatalf("聊天游标目标类型不正确: %T", v)
			}
			cursor.LastSeq = 11
			return nil
		}
		sequence, err := model.GetChatSequence(context.Background(), 7)
		if err != nil || sequence != 11 {
			t.Fatalf("聊天游标不正确: sequence=%d err=%v", sequence, err)
		}
	})

	t.Run("游标缺失返回零值", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		conn.queryRowFunc = func(any, string, []any) error { return sqlx.ErrNotFound }
		sequence, err := model.GetChatSequence(context.Background(), 7)
		if err != nil || sequence != 0 {
			t.Fatalf("缺失游标应返回 0: sequence=%d err=%v", sequence, err)
		}
	})

	t.Run("查询失败透传错误", func(t *testing.T) {
		model, conn := newScriptedChatModel()
		conn.queryRowFunc = func(any, string, []any) error { return errors.New("cursor failed") }
		if _, err := model.GetChatSequence(context.Background(), 7); err == nil {
			t.Fatal("游标查询失败应返回错误")
		}
	})
}

// TestChatMessagesMarkChatHistoryAsReadThrough 校验按最后消息 ID 标记会话已读的 SQL 与错误透传
func TestChatMessagesMarkChatHistoryAsReadThrough(t *testing.T) {
	model, conn := newScriptedChatModel()

	if err := model.MarkChatHistoryAsReadThrough(context.Background(), 7, 8, 42); err != nil {
		t.Fatalf("标记会话已读失败: %v", err)
	}
	if len(conn.execs) != 1 {
		t.Fatalf("应执行 1 条更新语句，实际 %d", len(conn.execs))
	}
	call := conn.execs[0]
	if !strings.Contains(call.query, "where receiver_id = ? and sender_id = ? and id <= ? and is_read = 0") {
		t.Fatalf("会话已读语句不正确: %s", call.query)
	}
	if len(call.args) != 3 || call.args[0] != int64(7) || call.args[1] != int64(8) || call.args[2] != uint64(42) {
		t.Fatalf("会话已读参数不正确: %v", call.args)
	}

	conn.execFunc = func(string, []any) (sql.Result, error) { return nil, errors.New("mark failed") }
	if err := model.MarkChatHistoryAsReadThrough(context.Background(), 7, 8, 42); err == nil {
		t.Fatal("会话已读更新失败应返回错误")
	}
}
