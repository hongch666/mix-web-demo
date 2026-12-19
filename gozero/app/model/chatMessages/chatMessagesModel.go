package chatMessages

import (
	"context"
	"database/sql"
	"errors"
	"fmt"

	"app/common/constants"
	"app/model/realtimeUserCursors"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

var _ ChatMessagesModel = (*customChatMessagesModel)(nil)

type (
	// ChatMessagesModel 聊天消息数据访问接口，提供消息 CRUD、历史分页查询、未读统计与已读标记能力
	ChatMessagesModel interface {
		chatMessagesModel
		CreateChatMessageIdempotent(context.Context, *ChatMessages, string) (bool, error)
		GetChatHistory(context.Context, int64, int64, int, int) ([]*ChatMessages, int64, error)
		GetMessagesAfterSeq(context.Context, int64, uint64, int) ([]*ChatMessages, bool, error)
		GetChatSequence(context.Context, int64) (uint64, error)
		GetUnreadCount(context.Context, int64, int64) (int64, error)
		GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error)
		MarkAsRead(context.Context, uint64) error
		MarkChatHistoryAsRead(context.Context, int64, int64) error
		MarkChatHistoryAsReadThrough(context.Context, int64, int64, uint64) error
	}
	// customChatMessagesModel 聊天消息模型的扩展实现，在生成的基础模型上追加业务方法
	customChatMessagesModel struct {
		*defaultChatMessagesModel
	}
)

// NewChatMessagesModel 创建聊天消息模型实例
func NewChatMessagesModel(conn sqlx.SqlConn) ChatMessagesModel {
	return &customChatMessagesModel{defaultChatMessagesModel: newChatMessagesModel(conn)}
}

// CreateChatMessageIdempotent 在接收者游标事务锁内分配序号并写入消息，同一幂等键只创建一条记录
func (m *customChatMessagesModel) CreateChatMessageIdempotent(
	ctx context.Context,
	message *ChatMessages,
	clientMsgID string,
) (bool, error) {
	if message == nil {
		return false, fmt.Errorf("%s", constants.CHAT_MESSAGE_INVALID_ERROR)
	}
	message.ClientMsgId = sql.NullString{String: clientMsgID, Valid: clientMsgID != ""}
	created := false
	transactionErr := m.conn.TransactCtx(ctx, func(txCtx context.Context, session sqlx.Session) error {
		sessionConn := sqlx.NewSqlConnFromSession(session)
		cursorModel := realtimeUserCursors.NewRealtimeUserCursorsModel(sessionConn)
		sequence, err := cursorModel.LockSequence(txCtx, message.ReceiverId, constants.RealtimeStreamChat)
		if err != nil {
			return err
		}
		txModel := newChatMessagesModel(sessionConn)
		if clientMsgID != "" {
			existing, existingErr := txModel.FindOneBySenderIdClientMsgId(txCtx, message.SenderId, message.ClientMsgId)
			if existingErr == nil {
				if existing.ReceiverId != message.ReceiverId || existing.Content != message.Content {
					return ErrIdempotencyConflict
				}
				*message = *existing
				return nil
			}
			if !errors.Is(existingErr, ErrNotFound) {
				return existingErr
			}
		}
		message.ReceiverSeq = sequence + 1
		result, err := txModel.Insert(txCtx, message)
		if err != nil {
			return err
		}
		id, err := result.LastInsertId()
		if err != nil {
			return err
		}
		if saveErr := cursorModel.SaveSequence(txCtx, message.ReceiverId, constants.RealtimeStreamChat, message.ReceiverSeq); saveErr != nil {
			return saveErr
		}
		stored, err := txModel.FindOne(txCtx, uint64(id))
		if err != nil {
			return err
		}
		*message = *stored
		created = true
		return nil
	})
	if transactionErr == nil || clientMsgID == "" {
		return created, transactionErr
	}
	existing, lookupErr := m.FindOneBySenderIdClientMsgId(ctx, message.SenderId, message.ClientMsgId)
	if lookupErr != nil {
		return false, transactionErr
	}
	if existing.ReceiverId != message.ReceiverId || existing.Content != message.Content {
		return false, ErrIdempotencyConflict
	}
	*message = *existing
	return false, nil
}

// GetMessagesAfterSeq 按接收者用户级序号查询补发消息，并通过多取一条判断是否还有后续数据
func (m *customChatMessagesModel) GetMessagesAfterSeq(
	ctx context.Context,
	userID int64,
	afterSeq uint64,
	limit int,
) ([]*ChatMessages, bool, error) {
	if limit <= 0 {
		return nil, false, nil
	}
	rows := make([]ChatMessages, 0, limit+1)
	err := m.conn.QueryRowsCtx(ctx, &rows,
		fmt.Sprintf("select %s from %s where receiver_id = ? and receiver_seq > ? order by receiver_seq asc limit ?", chatMessagesRows, m.table),
		userID, afterSeq, limit+1)
	if err != nil {
		return nil, false, err
	}
	hasMore := len(rows) > limit
	if hasMore {
		rows = rows[:limit]
	}
	result := make([]*ChatMessages, 0, len(rows))
	for i := range rows {
		result = append(result, &rows[i])
	}
	return result, hasMore, nil
}

// GetChatSequence 返回用户聊天接收流当前已提交的最高序号
func (m *customChatMessagesModel) GetChatSequence(ctx context.Context, userID int64) (uint64, error) {
	return realtimeUserCursors.NewRealtimeUserCursorsModel(m.conn).GetSequence(ctx, userID, constants.RealtimeStreamChat)
}

// GetChatHistory 分页查询两人之间的聊天记录并返回消息总数，按创建时间升序排列
// 会话键用虚拟生成列 conversation_low/conversation_high 表达，等值命中 idx_conversation_created 并免排序
func (m *customChatMessagesModel) GetChatHistory(ctx context.Context, userID, otherID int64, offset, limit int) ([]*ChatMessages, int64, error) {
	low, high := userID, otherID
	if low > high {
		low, high = high, low
	}
	where := "conversation_low = ? and conversation_high = ?"

	var total int64
	countQuery := fmt.Sprintf("select count(*) from %s where %s", m.table, where)
	if err := m.conn.QueryRowCtx(ctx, &total, countQuery, low, high); err != nil {
		return nil, 0, err
	}
	var messages []ChatMessages
	dataQuery := fmt.Sprintf("select %s from %s where %s order by created_at asc, id asc limit ? offset ?", chatMessagesRows, m.table, where)
	if err := m.conn.QueryRowsCtx(ctx, &messages, dataQuery, low, high, limit, offset); err != nil {
		return nil, 0, err
	}
	result := make([]*ChatMessages, 0, len(messages))
	for i := range messages {
		result = append(result, &messages[i])
	}
	return result, total, nil
}

// GetUnreadCount 统计指定用户收到来自另一用户的未读消息数
func (m *customChatMessagesModel) GetUnreadCount(ctx context.Context, userID, otherID int64) (int64, error) {
	var count int64
	err := m.conn.QueryRowCtx(ctx, &count, fmt.Sprintf("select count(*) from %s where receiver_id = ? and sender_id = ? and is_read = 0", m.table), userID, otherID)
	return count, err
}

// GetAllUnreadCounts 按发送者分组统计用户收到的全部未读消息数
func (m *customChatMessagesModel) GetAllUnreadCounts(ctx context.Context, userID int64) (map[int64]int64, error) {
	var rows []struct {
		SenderID int64 `db:"sender_id"`
		Count    int64 `db:"count"`
	}
	query := fmt.Sprintf("select sender_id, count(*) as count from %s where receiver_id = ? and is_read = 0 group by sender_id", m.table)
	if err := m.conn.QueryRowsCtx(ctx, &rows, query, userID); err != nil {
		return nil, err
	}
	result := make(map[int64]int64)
	for _, row := range rows {
		result[row.SenderID] = row.Count
	}
	return result, nil
}

// MarkAsRead 按消息 id 将单条消息标记为已读
func (m *customChatMessagesModel) MarkAsRead(ctx context.Context, messageID uint64) error {
	_, err := m.conn.ExecCtx(ctx, fmt.Sprintf("update %s set is_read = 1 where id = ?", m.table), messageID)
	return err
}

// MarkChatHistoryAsRead 将用户收到来自另一用户的全部消息标记为已读
func (m *customChatMessagesModel) MarkChatHistoryAsRead(ctx context.Context, userID, otherID int64) error {
	_, err := m.conn.ExecCtx(ctx, fmt.Sprintf("update %s set is_read = 1 where receiver_id = ? and sender_id = ?", m.table), userID, otherID)
	return err
}

// MarkChatHistoryAsReadThrough 将指定会话中 id 不超过 lastMessageID 的未读消息批量标记为已读
func (m *customChatMessagesModel) MarkChatHistoryAsReadThrough(
	ctx context.Context,
	userID int64,
	otherID int64,
	lastMessageID uint64,
) error {
	query := fmt.Sprintf(
		"update %s set is_read = 1 where receiver_id = ? and sender_id = ? and id <= ? and is_read = 0",
		m.table,
	)
	_, err := m.conn.ExecCtx(ctx, query, userID, otherID, lastMessageID)
	return err
}
