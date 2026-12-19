package userNotifications

import (
	"context"
	"errors"
	"fmt"
	"sort"
	"strings"

	"app/common/constants"
	"app/model/realtimeUserCursors"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

var _ UserNotificationsModel = (*customUserNotificationsModel)(nil)

type (
	// UserNotificationsModel 用户通知数据访问接口，提供幂等批量创建、列表分页、未读统计与已读更新能力
	UserNotificationsModel interface {
		userNotificationsModel
		CreateIdempotent(context.Context, *UserNotifications) (bool, error)
		CreateIdempotentBatch(context.Context, []*UserNotifications) ([]*UserNotifications, error)
		UnreadCounts(context.Context, []int64) (map[int64]int64, error)
		GetSequence(context.Context, int64) (uint64, error)
		GetAfterSequence(context.Context, int64, uint64, int) ([]*UserNotifications, bool, error)
		List(context.Context, int64, *uint64, int) ([]*UserNotifications, bool, error)
		UnreadCount(context.Context, int64) (int64, error)
		MarkIDsRead(context.Context, int64, []uint64) (int64, int64, []uint64, error)
		MarkReadThrough(context.Context, int64, *uint64) (int64, int64, uint64, error)
	}
	// customUserNotificationsModel 在生成的基础模型上追加通知序号分配与业务查询方法
	customUserNotificationsModel struct {
		*defaultUserNotificationsModel
	}
)

// NewUserNotificationsModel 创建用户通知模型实例
func NewUserNotificationsModel(conn sqlx.SqlConn) UserNotificationsModel {
	return &customUserNotificationsModel{defaultUserNotificationsModel: newUserNotificationsModel(conn)}
}

// CreateIdempotent 幂等创建单条通知，返回本次是否新建
func (m *customUserNotificationsModel) CreateIdempotent(ctx context.Context, notification *UserNotifications) (bool, error) {
	created, err := m.CreateIdempotentBatch(ctx, []*UserNotifications{notification})
	if err != nil {
		return false, err
	}
	return len(created) > 0, nil
}

// CreateIdempotentBatch 按用户升序加锁分配通知序号并在单个事务内幂等创建一批通知
func (m *customUserNotificationsModel) CreateIdempotentBatch(ctx context.Context, notifications []*UserNotifications) ([]*UserNotifications, error) {
	items := append([]*UserNotifications(nil), notifications...)
	for _, notification := range items {
		if notification == nil || notification.UserId <= 0 || notification.EventId == "" {
			return nil, fmt.Errorf("%s", constants.NOTIFICATION_WRITE_INVALID_ERROR)
		}
	}
	sort.SliceStable(items, func(left, right int) bool {
		return items[left].UserId < items[right].UserId
	})
	created := make([]*UserNotifications, 0, len(items))
	transactionErr := m.conn.TransactCtx(ctx, func(txCtx context.Context, session sqlx.Session) error {
		sessionConn := sqlx.NewSqlConnFromSession(session)
		txModel := &customUserNotificationsModel{defaultUserNotificationsModel: newUserNotificationsModel(sessionConn)}
		cursorModel := realtimeUserCursors.NewRealtimeUserCursorsModel(sessionConn)
		for index := 0; index < len(items); {
			userID := items[index].UserId
			end := index
			for end < len(items) && items[end].UserId == userID {
				end++
			}
			sequence, err := cursorModel.LockSequence(txCtx, userID, constants.RealtimeStreamNotification)
			if err != nil {
				return err
			}
			nextSequence := sequence
			for _, notification := range items[index:end] {
				existing, lookupErr := txModel.FindOneByEventIdUserId(txCtx, notification.EventId, notification.UserId)
				if lookupErr == nil {
					*notification = *existing
					continue
				}
				if !errors.Is(lookupErr, ErrNotFound) {
					return lookupErr
				}
				nextSequence++
				notification.UserSeq = nextSequence
				result, err := txModel.Insert(txCtx, notification)
				if err != nil {
					return err
				}
				id, err := result.LastInsertId()
				if err != nil {
					return err
				}
				stored, err := txModel.FindOne(txCtx, uint64(id))
				if err != nil {
					return err
				}
				*notification = *stored
				created = append(created, notification)
			}
			if nextSequence != sequence {
				if err := cursorModel.SaveSequence(txCtx, userID, constants.RealtimeStreamNotification, nextSequence); err != nil {
					return err
				}
			}
			index = end
		}
		return nil
	})
	return created, transactionErr
}

// UnreadCounts 批量统计用户未读通知数量，入参中无未读记录的用户返回 0
func (m *customUserNotificationsModel) UnreadCounts(ctx context.Context, userIDs []int64) (map[int64]int64, error) {
	counts := make(map[int64]int64, len(userIDs))
	if len(userIDs) == 0 {
		return counts, nil
	}
	placeholders := strings.TrimSuffix(strings.Repeat("?,", len(userIDs)), ",")
	args := make([]any, len(userIDs))
	for index, userID := range userIDs {
		args[index] = userID
		counts[userID] = 0
	}
	var rows []struct {
		UserID int64 `db:"user_id"`
		Count  int64 `db:"count"`
	}
	query := fmt.Sprintf("select user_id, count(*) as count from %s where user_id in (%s) and is_read = 0 group by user_id", m.table, placeholders)
	if err := m.conn.QueryRowsCtx(ctx, &rows, query, args...); err != nil {
		return nil, err
	}
	for _, row := range rows {
		counts[row.UserID] = row.Count
	}
	return counts, nil
}

// GetSequence 返回用户通知流当前已提交的最高序号
func (m *customUserNotificationsModel) GetSequence(ctx context.Context, userID int64) (uint64, error) {
	return realtimeUserCursors.NewRealtimeUserCursorsModel(m.conn).GetSequence(ctx, userID, constants.RealtimeStreamNotification)
}

// GetAfterSequence 按用户通知序号升序读取补发数据，并通过多取一条判断是否还有后续数据
func (m *customUserNotificationsModel) GetAfterSequence(ctx context.Context, userID int64, afterSeq uint64, limit int) ([]*UserNotifications, bool, error) {
	if limit <= 0 {
		return nil, false, nil
	}
	rows := make([]UserNotifications, 0, limit+1)
	err := m.conn.QueryRowsCtx(ctx, &rows,
		fmt.Sprintf("select %s from %s where user_id = ? and user_seq > ? order by user_seq asc limit ?", userNotificationsRows, m.table),
		userID, afterSeq, limit+1)
	if err != nil {
		return nil, false, err
	}
	hasMore := len(rows) > limit
	if hasMore {
		rows = rows[:limit]
	}
	result := make([]*UserNotifications, 0, len(rows))
	for i := range rows {
		result = append(result, &rows[i])
	}
	return result, hasMore, nil
}

// List 按用户通知序号倒序分页返回通知
func (m *customUserNotificationsModel) List(ctx context.Context, userID int64, beforeSeq *uint64, limit int) ([]*UserNotifications, bool, error) {
	if limit <= 0 {
		return nil, false, nil
	}
	query := fmt.Sprintf("select %s from %s where user_id = ?", userNotificationsRows, m.table)
	args := []any{userID}
	if beforeSeq != nil {
		query += " and user_seq < ?"
		args = append(args, *beforeSeq)
	}
	query += " order by user_seq desc limit ?"
	args = append(args, limit+1)
	rows := make([]UserNotifications, 0, limit+1)
	if err := m.conn.QueryRowsCtx(ctx, &rows, query, args...); err != nil {
		return nil, false, err
	}
	hasMore := len(rows) > limit
	if hasMore {
		rows = rows[:limit]
	}
	result := make([]*UserNotifications, 0, len(rows))
	for i := range rows {
		result = append(result, &rows[i])
	}
	return result, hasMore, nil
}

// UnreadCount 返回用户当前未读通知数量
func (m *customUserNotificationsModel) UnreadCount(ctx context.Context, userID int64) (int64, error) {
	var count int64
	err := m.conn.QueryRowCtx(ctx, &count,
		fmt.Sprintf("select count(*) from %s where user_id = ? and is_read = 0", m.table), userID)
	return count, err
}

// MarkIDsRead 只标记指定用户持有的未读通知，并返回实际更新条数、剩余未读数与更新 ID
func (m *customUserNotificationsModel) MarkIDsRead(ctx context.Context, userID int64, ids []uint64) (int64, int64, []uint64, error) {
	if len(ids) == 0 {
		count, err := m.UnreadCount(ctx, userID)
		return 0, count, nil, err
	}
	var updatedIDs []uint64
	var updated int64
	err := m.conn.TransactCtx(ctx, func(txCtx context.Context, session sqlx.Session) error {
		txModel := &customUserNotificationsModel{
			defaultUserNotificationsModel: newUserNotificationsModel(sqlx.NewSqlConnFromSession(session)),
		}
		selected, err := txModel.lockUnreadIDs(txCtx, userID, ids)
		if err != nil {
			return err
		}
		if len(selected) == 0 {
			updatedIDs = selected
			return nil
		}
		count, err := txModel.markReadIDs(txCtx, userID, selected)
		if err != nil {
			return err
		}
		updatedIDs = selected
		updated = count
		return nil
	})
	if err != nil {
		return 0, 0, nil, err
	}
	count, err := m.UnreadCount(ctx, userID)
	return updated, count, updatedIDs, err
}

// MarkReadThrough 标记用户通知序号边界内的通知已读并返回边界、更新数与剩余未读数
func (m *customUserNotificationsModel) MarkReadThrough(ctx context.Context, userID int64, maxSeq *uint64) (int64, int64, uint64, error) {
	var updated int64
	var boundary uint64
	err := m.conn.TransactCtx(ctx, func(txCtx context.Context, session sqlx.Session) error {
		sessionConn := sqlx.NewSqlConnFromSession(session)
		cursorModel := realtimeUserCursors.NewRealtimeUserCursorsModel(sessionConn)
		txModel := &customUserNotificationsModel{
			defaultUserNotificationsModel: newUserNotificationsModel(sessionConn),
		}
		lastSeq, err := cursorModel.LockSequence(txCtx, userID, constants.RealtimeStreamNotification)
		if err != nil {
			return err
		}
		boundary = lastSeq
		if maxSeq != nil && *maxSeq < boundary {
			boundary = *maxSeq
		}
		count, err := txModel.markReadThrough(txCtx, userID, boundary)
		if err != nil {
			return err
		}
		updated = count
		return nil
	})
	if err != nil {
		return 0, 0, 0, err
	}
	count, err := m.UnreadCount(ctx, userID)
	return updated, count, boundary, err
}

// lockUnreadIDs 在当前事务内锁定用户持有的未读通知 ID，过滤已读与不属于该用户的记录
func (m *customUserNotificationsModel) lockUnreadIDs(ctx context.Context, userID int64, ids []uint64) ([]uint64, error) {
	placeholders := strings.TrimSuffix(strings.Repeat("?,", len(ids)), ",")
	args := make([]any, 0, len(ids)+1)
	args = append(args, userID)
	for _, id := range ids {
		args = append(args, id)
	}
	var lockedIDs []uint64
	if err := m.conn.QueryRowsCtx(ctx, &lockedIDs,
		fmt.Sprintf("select id from %s where user_id = ? and id in (%s) and is_read = 0 for update", m.table, placeholders), args...); err != nil {
		return nil, err
	}
	return lockedIDs, nil
}

// markReadIDs 在当前事务内将已锁定的未读通知批量标记为已读
func (m *customUserNotificationsModel) markReadIDs(ctx context.Context, userID int64, ids []uint64) (int64, error) {
	placeholders := strings.TrimSuffix(strings.Repeat("?,", len(ids)), ",")
	args := make([]any, 0, len(ids)+1)
	args = append(args, userID)
	for _, id := range ids {
		args = append(args, id)
	}
	result, err := m.conn.ExecCtx(ctx,
		fmt.Sprintf("update %s set is_read = 1 where user_id = ? and id in (%s) and is_read = 0", m.table, placeholders), args...)
	if err != nil {
		return 0, err
	}
	return result.RowsAffected()
}

// markReadThrough 在当前事务内将通知序号小于等于边界的未读通知标记为已读
func (m *customUserNotificationsModel) markReadThrough(ctx context.Context, userID int64, boundary uint64) (int64, error) {
	result, err := m.conn.ExecCtx(ctx,
		fmt.Sprintf("update %s set is_read = 1 where user_id = ? and user_seq <= ? and is_read = 0", m.table),
		userID, boundary)
	if err != nil {
		return 0, err
	}
	return result.RowsAffected()
}
