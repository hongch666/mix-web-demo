package userNotifications

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"reflect"
	"sort"
	"strings"
	"testing"
	"time"

	"app/model/realtimeUserCursors"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

type notificationTestResult struct {
	lastID int64
	rows   int64
}

// LastInsertId 返回固定自增主键
func (r notificationTestResult) LastInsertId() (int64, error) { return r.lastID, nil }

// RowsAffected 返回固定影响行数
func (r notificationTestResult) RowsAffected() (int64, error) { return r.rows, nil }

type notificationQuery struct {
	query string
	args  []any
}

type notificationTestConn struct {
	sqlx.SqlConn
	txCount         int
	execs           []notificationQuery
	queryRows       []notificationQuery
	queryRowCalls   []notificationQuery
	cursors         map[string]uint64
	notifications   []*UserNotifications
	nextID          uint64
	lockedIDs       []uint64
	failExecOn      string
	failQueryRowOn  string
	failQueryRowsOn string
	forcedErr       error
	forcedQueryRow  error
	forcedQueryRows error
	markIDsAffected int64
	markSeqAffected int64
	createTime      time.Time
}

func newNotificationTestConn() *notificationTestConn {
	return &notificationTestConn{
		cursors:    make(map[string]uint64),
		nextID:     100,
		createTime: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
	}
}

func newNotificationTestModel() (*customUserNotificationsModel, *notificationTestConn) {
	conn := newNotificationTestConn()
	return &customUserNotificationsModel{
		defaultUserNotificationsModel: newUserNotificationsModel(conn),
	}, conn
}

func cursorKey(userID int64, streamType string) string {
	return fmt.Sprintf("%d:%s", userID, streamType)
}

// ExecCtx 按 SQL 类型模拟游标插入/保存、通知写入与批量已读更新
func (c *notificationTestConn) ExecCtx(_ context.Context, query string, args ...any) (sql.Result, error) {
	call := notificationQuery{query: query, args: append([]any(nil), args...)}
	c.execs = append(c.execs, call)
	if c.failExecOn != "" && strings.Contains(query, c.failExecOn) {
		if c.forcedErr != nil {
			return nil, c.forcedErr
		}
		return nil, errors.New("forced exec failure")
	}
	switch {
	case strings.Contains(query, "insert into `realtime_user_cursors`"):
		key := cursorKey(args[0].(int64), args[1].(string))
		if _, exists := c.cursors[key]; !exists {
			c.cursors[key] = 0
		}
		return notificationTestResult{rows: 1}, nil
	case strings.Contains(query, "update `realtime_user_cursors`"):
		key := cursorKey(args[1].(int64), args[2].(string))
		c.cursors[key] = args[0].(uint64)
		return notificationTestResult{rows: 1}, nil
	case strings.Contains(query, "insert into `user_notifications`"):
		row := &UserNotifications{
			Id:      c.nextID,
			EventId: args[0].(string),
			UserId:  args[1].(int64),
			UserSeq: args[2].(uint64),
			Type:    args[3].(string),
			Payload: args[4].(string),
			IsRead:  args[5].(int64),
		}
		row.CreatedAt = c.createTime
		c.nextID++
		c.notifications = append(c.notifications, row)
		return notificationTestResult{lastID: int64(row.Id), rows: 1}, nil
	case strings.Contains(query, "update `user_notifications` set is_read = 1 where user_id = ? and id in"):
		for _, id := range args[1:] {
			c.markNotificationRead(args[0].(int64), id.(uint64), false)
		}
		return notificationTestResult{rows: c.markIDsAffected}, nil
	case strings.Contains(query, "update `user_notifications` set is_read = 1 where user_id = ? and user_seq <= ?"):
		for _, row := range c.notifications {
			if row.UserId == args[0].(int64) && row.UserSeq <= args[1].(uint64) && row.IsRead == 0 {
				row.IsRead = 1
			}
		}
		return notificationTestResult{rows: c.markSeqAffected}, nil
	default:
		return notificationTestResult{rows: 1}, nil
	}
}

func (c *notificationTestConn) markNotificationRead(userID int64, id any, _ bool) {
	var target uint64
	switch value := id.(type) {
	case uint64:
		target = value
	case int64:
		target = uint64(value)
	default:
		return
	}
	for _, row := range c.notifications {
		if row.UserId == userID && row.Id == target {
			row.IsRead = 1
		}
	}
}

// QueryRowCtx 按 SQL 类型模拟游标读取、通知幂等查询、回查与未读数统计
func (c *notificationTestConn) QueryRowCtx(_ context.Context, v any, query string, args ...any) error {
	call := notificationQuery{query: query, args: append([]any(nil), args...)}
	c.queryRowCalls = append(c.queryRowCalls, call)
	if c.failQueryRowOn != "" && strings.Contains(query, c.failQueryRowOn) {
		if c.forcedQueryRow != nil {
			return c.forcedQueryRow
		}
		return errors.New("forced query row failure")
	}
	switch {
	case strings.Contains(query, "select `last_seq` from `realtime_user_cursors`"):
		target, ok := v.(*uint64)
		if !ok {
			return fmt.Errorf("游标查询目标类型不正确: %T", v)
		}
		*target = c.cursors[cursorKey(args[0].(int64), args[1].(string))]
		return nil
	case strings.Contains(query, "from `realtime_user_cursors` where `user_id` = ? and `stream_type` = ? limit 1"):
		lastSeq, exists := c.cursors[cursorKey(args[0].(int64), args[1].(string))]
		if !exists {
			return sqlx.ErrNotFound
		}
		cursor, ok := v.(*realtimeUserCursors.RealtimeUserCursors)
		if !ok {
			return fmt.Errorf("游标记录目标类型不正确: %T", v)
		}
		*cursor = realtimeUserCursors.RealtimeUserCursors{
			UserId: args[0].(int64), StreamType: args[1].(string), LastSeq: lastSeq,
		}
		return nil
	case strings.Contains(query, "from `user_notifications` where `event_id` = ? and `user_id` = ? limit 1"):
		eventID, userID := args[0].(string), args[1].(int64)
		for _, row := range c.notifications {
			if row.EventId == eventID && row.UserId == userID {
				target, ok := v.(*UserNotifications)
				if !ok {
					return fmt.Errorf("通知记录目标类型不正确: %T", v)
				}
				*target = *row
				return nil
			}
		}
		return sqlx.ErrNotFound
	case strings.Contains(query, "from `user_notifications` where `id` = ? limit 1"):
		id := args[0].(uint64)
		for _, row := range c.notifications {
			if row.Id == id {
				target, ok := v.(*UserNotifications)
				if !ok {
					return fmt.Errorf("通知记录目标类型不正确: %T", v)
				}
				*target = *row
				return nil
			}
		}
		return sqlx.ErrNotFound
	case strings.Contains(query, "select count(*) from `user_notifications` where user_id = ? and is_read = 0"):
		target, ok := v.(*int64)
		if !ok {
			return fmt.Errorf("未读数目标类型不正确: %T", v)
		}
		var count int64
		for _, row := range c.notifications {
			if row.UserId == args[0].(int64) && row.IsRead == 0 {
				count++
			}
		}
		*target = count
		return nil
	default:
		return nil
	}
}

// QueryRowsCtx 模拟补发列表、通知列表、锁未读 ID 与批量未读统计查询
func (c *notificationTestConn) QueryRowsCtx(_ context.Context, v any, query string, args ...any) error {
	call := notificationQuery{query: query, args: append([]any(nil), args...)}
	c.queryRows = append(c.queryRows, call)
	if c.failQueryRowsOn != "" && strings.Contains(query, c.failQueryRowsOn) {
		if c.forcedQueryRows != nil {
			return c.forcedQueryRows
		}
		return errors.New("forced query rows failure")
	}
	switch {
	case strings.Contains(query, "select id from `user_notifications`") && strings.Contains(query, "for update"):
		target, ok := v.(*[]uint64)
		if !ok {
			return fmt.Errorf("锁未读 ID 目标类型不正确: %T", v)
		}
		*target = append([]uint64(nil), c.lockedIDs...)
		return nil
	case strings.Contains(query, "from `user_notifications` where user_id = ? and user_seq > ? order by user_seq asc limit ?"):
		target, ok := v.(*[]UserNotifications)
		if !ok {
			return fmt.Errorf("补发列表目标类型不正确: %T", v)
		}
		userID, afterSeq, limit := args[0].(int64), args[1].(uint64), args[2].(int)
		rows := c.filterNotifications(userID, func(row *UserNotifications) bool {
			return row.UserSeq > afterSeq
		}, true, limit)
		*target = rows
		return nil
	case strings.Contains(query, "from `user_notifications` where user_id = ? and user_seq < ? order by user_seq desc limit ?"):
		target, ok := v.(*[]UserNotifications)
		if !ok {
			return fmt.Errorf("通知列表目标类型不正确: %T", v)
		}
		userID, beforeSeq, limit := args[0].(int64), args[1].(uint64), args[2].(int)
		rows := c.filterNotifications(userID, func(row *UserNotifications) bool {
			return row.UserSeq < beforeSeq
		}, false, limit)
		*target = rows
		return nil
	case strings.Contains(query, "from `user_notifications` where user_id = ? order by user_seq desc limit ?"):
		target, ok := v.(*[]UserNotifications)
		if !ok {
			return fmt.Errorf("通知列表目标类型不正确: %T", v)
		}
		userID, limit := args[0].(int64), args[1].(int)
		rows := c.filterNotifications(userID, func(*UserNotifications) bool { return true }, false, limit)
		*target = rows
		return nil
	case strings.Contains(query, "select user_id, count(*) as count from `user_notifications` where user_id in"):
		fillUnreadCountRows(v, c.unreadCountsForArgs(args))
		return nil
	default:
		return nil
	}
}

func (c *notificationTestConn) filterNotifications(
	userID int64,
	keep func(*UserNotifications) bool,
	asc bool,
	limit int,
) []UserNotifications {
	rows := make([]UserNotifications, 0)
	for _, row := range c.notifications {
		if row.UserId != userID || !keep(row) {
			continue
		}
		rows = append(rows, *row)
	}
	sort.Slice(rows, func(left, right int) bool {
		if asc {
			return rows[left].UserSeq < rows[right].UserSeq
		}
		return rows[left].UserSeq > rows[right].UserSeq
	})
	if limit >= 0 && len(rows) > limit {
		rows = rows[:limit]
	}
	return rows
}

func (c *notificationTestConn) unreadCountsForArgs(args []any) map[int64]int64 {
	counts := make(map[int64]int64)
	for _, raw := range args {
		userID := raw.(int64)
		counts[userID] = 0
	}
	for _, row := range c.notifications {
		if row.IsRead != 0 {
			continue
		}
		if _, exists := counts[row.UserId]; exists {
			counts[row.UserId]++
		}
	}
	return counts
}

func fillUnreadCountRows(v any, counts map[int64]int64) {
	sliceValue := reflect.ValueOf(v).Elem()
	elemType := sliceValue.Type().Elem()
	result := reflect.MakeSlice(sliceValue.Type(), 0, len(counts))
	for userID, count := range counts {
		row := reflect.New(elemType).Elem()
		row.FieldByName("UserID").SetInt(userID)
		row.FieldByName("Count").SetInt(count)
		result = reflect.Append(result, row)
	}
	sliceValue.Set(result)
}

// TransactCtx 以当前连接充当会话并在同一连接状态上执行事务回调
func (c *notificationTestConn) TransactCtx(ctx context.Context, fn func(context.Context, sqlx.Session) error) error {
	c.txCount++
	return fn(ctx, c)
}

// TestUserNotificationsCreateIdempotentBatchAllocatesSequencesAndSkipsExisting 校验按用户排序、已有事件幂等跳过及未通知序号推进
func TestUserNotificationsCreateIdempotentBatchAllocatesSequencesAndSkipsExisting(t *testing.T) {
	model, conn := newNotificationTestModel()
	conn.cursors[cursorKey(7, "notification")] = 3
	conn.notifications = append(conn.notifications, &UserNotifications{
		Id: 1, EventId: "evt-existing", UserId: 7, UserSeq: 3, Type: "article_published", Payload: "{}",
	})
	existingInput := &UserNotifications{EventId: "evt-existing", UserId: 7, Type: "article_published", Payload: "{}"}
	newUser7 := &UserNotifications{EventId: "evt-new-7", UserId: 7, Type: "chat_message", Payload: `{"content":"hi"}`}
	newUser5 := &UserNotifications{EventId: "evt-new-5", UserId: 5, Type: "chat_message", Payload: `{"content":"yo"}`}

	created, err := model.CreateIdempotentBatch(context.Background(), []*UserNotifications{newUser7, newUser5, existingInput})
	if err != nil {
		t.Fatalf("创建通知批次失败: %v", err)
	}
	if conn.txCount != 1 {
		t.Fatalf("应开启 1 个事务，实际 %d", conn.txCount)
	}
	if len(created) != 2 {
		t.Fatalf("新建通知数 = %d，期望 2", len(created))
	}
	if created[0].UserId != 5 || created[0].UserSeq != 1 || created[1].UserId != 7 || created[1].UserSeq != 4 {
		t.Fatalf("新建通知时间顺序或序号不正确: %+v, %+v", created[0], created[1])
	}
	if conn.cursors[cursorKey(5, "notification")] != 1 || conn.cursors[cursorKey(7, "notification")] != 4 {
		t.Fatalf("通知游标未正确推进: %v", conn.cursors)
	}
	if existingInput.Id != 1 || existingInput.UserSeq != 3 {
		t.Fatalf("已有事件应回填原记录: %+v", existingInput)
	}
	if newUser5.Id == 0 || newUser5.UserSeq != 1 || newUser7.UserSeq != 4 {
		t.Fatalf("输入通知对象未回填存储结果: user5=%+v user7=%+v", newUser5, newUser7)
	}
	inserted := 0
	for _, exec := range conn.execs {
		if strings.Contains(exec.query, "insert into `user_notifications`") {
			inserted++
		}
	}
	if inserted != 2 {
		t.Fatalf("应只插入 2 条新通知，实际 %d", inserted)
	}
}

// TestUserNotificationsCreateIdempotentBatchRejectsInvalidInputAndErrors 校验非法参数和事务各阶段失败均返回错误
func TestUserNotificationsCreateIdempotentBatchRejectsInvalidInputAndErrors(t *testing.T) {
	tests := []struct {
		name  string
		items []*UserNotifications
		setup func(*notificationTestConn)
	}{
		{name: "空通知对象", items: []*UserNotifications{nil}},
		{name: "无效用户", items: []*UserNotifications{{EventId: "e", UserId: 0}}},
		{name: "空事件 ID", items: []*UserNotifications{{UserId: 7}}},
		{
			name:  "游标写入失败",
			items: []*UserNotifications{{EventId: "e", UserId: 7}},
			setup: func(c *notificationTestConn) {
				c.failExecOn = "insert into `realtime_user_cursors`"
			},
		},
		{
			name:  "幂等查询失败",
			items: []*UserNotifications{{EventId: "e", UserId: 7}},
			setup: func(c *notificationTestConn) {
				c.failQueryRowOn = "event_id"
			},
		},
		{
			name:  "通知写入失败",
			items: []*UserNotifications{{EventId: "e", UserId: 7}},
			setup: func(c *notificationTestConn) {
				c.failExecOn = "insert into `user_notifications`"
			},
		},
		{
			name:  "游标保存失败",
			items: []*UserNotifications{{EventId: "e", UserId: 7}},
			setup: func(c *notificationTestConn) {
				c.failExecOn = "update `realtime_user_cursors`"
			},
		},
	}

	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			model, conn := newNotificationTestModel()
			if test.setup != nil {
				test.setup(conn)
			}

			created, err := model.CreateIdempotentBatch(context.Background(), test.items)
			if err == nil {
				t.Fatalf("应返回错误，created=%+v", created)
			}
		})
	}
}

// TestUserNotificationsCreateIdempotentWrapsBatch 校验单条创建返回是否新建
func TestUserNotificationsCreateIdempotentWrapsBatch(t *testing.T) {
	model, conn := newNotificationTestModel()
	created, err := model.CreateIdempotent(context.Background(), &UserNotifications{
		EventId: "evt-1", UserId: 7, Type: "chat_message", Payload: "{}",
	})
	if err != nil || !created {
		t.Fatalf("单条新建应返回 created=true: created=%v err=%v", created, err)
	}

	again := &UserNotifications{EventId: "evt-1", UserId: 7, Type: "chat_message", Payload: "{}"}
	created, err = model.CreateIdempotent(context.Background(), again)
	if err != nil || created {
		t.Fatalf("重复事件应返回 created=false: created=%v err=%v", created, err)
	}
	if again.Id != 100 {
		t.Fatalf("重复事件应回填原通知 ID，实际 %d", again.Id)
	}
	if len(conn.notifications) != 1 {
		t.Fatalf("重复事件不应新增通知: %d", len(conn.notifications))
	}
}

// TestUserNotificationsUnreadQueries 校验未读数批量统计、单用户统计与输入为空的行为
func TestUserNotificationsUnreadQueries(t *testing.T) {
	model, conn := newNotificationTestModel()
	conn.notifications = []*UserNotifications{
		{Id: 1, EventId: "e1", UserId: 7, UserSeq: 1, IsRead: 0},
		{Id: 2, EventId: "e2", UserId: 7, UserSeq: 2, IsRead: 0},
		{Id: 3, EventId: "e3", UserId: 8, UserSeq: 1, IsRead: 0},
		{Id: 4, EventId: "e4", UserId: 8, UserSeq: 2, IsRead: 1},
	}

	counts, err := model.UnreadCounts(context.Background(), []int64{7, 8, 9})
	if err != nil {
		t.Fatalf("批量未读统计失败: %v", err)
	}
	if counts[7] != 2 || counts[8] != 1 || counts[9] != 0 {
		t.Fatalf("批量未读统计结果不正确: %v", counts)
	}
	if len(conn.queryRows) != 1 || !strings.Contains(conn.queryRows[0].query, "group by user_id") {
		t.Fatalf("批量未读统计语句不正确: %+v", conn.queryRows)
	}

	count, err := model.UnreadCount(context.Background(), 7)
	if err != nil || count != 2 {
		t.Fatalf("单用户未读数不正确: count=%d err=%v", count, err)
	}

	emptyCounts, err := model.UnreadCounts(context.Background(), nil)
	if err != nil || len(emptyCounts) != 0 {
		t.Fatalf("空用户列表应返回空映射: %v, %v", emptyCounts, err)
	}

	conn.failQueryRowOn = "select count(*)"
	if _, err := model.UnreadCount(context.Background(), 7); err == nil {
		t.Fatal("未读数查询失败应返回错误")
	}
}

// TestUserNotificationsSequenceAndReplayQueries 校验游标读取、补发分页与通知列表游标过滤
func TestUserNotificationsSequenceAndReplayQueries(t *testing.T) {
	model, conn := newNotificationTestModel()
	conn.cursors[cursorKey(7, "notification")] = 5
	conn.notifications = []*UserNotifications{
		{Id: 1, EventId: "e1", UserId: 7, UserSeq: 1, Payload: "1"},
		{Id: 2, EventId: "e2", UserId: 7, UserSeq: 2, Payload: "2"},
		{Id: 3, EventId: "e3", UserId: 7, UserSeq: 3, Payload: "3"},
		{Id: 4, EventId: "e4", UserId: 7, UserSeq: 4, Payload: "4"},
		{Id: 5, EventId: "e5", UserId: 8, UserSeq: 1, Payload: "5"},
	}

	sequence, err := model.GetSequence(context.Background(), 7)
	if err != nil || sequence != 5 {
		t.Fatalf("通知游标读取不正确: seq=%d err=%v", sequence, err)
	}
	missing, err := model.GetSequence(context.Background(), 9)
	if err != nil || missing != 0 {
		t.Fatalf("缺失游标应返回 0: seq=%d err=%v", missing, err)
	}

	rows, hasMore, err := model.GetAfterSequence(context.Background(), 7, 1, 2)
	if err != nil {
		t.Fatalf("补发查询失败: %v", err)
	}
	if len(rows) != 2 || rows[0].UserSeq != 2 || rows[1].UserSeq != 3 || !hasMore {
		t.Fatalf("补发查询结果不正确: hasMore=%v rows=%+v", hasMore, rows)
	}
	if _, _, replayErr := model.GetAfterSequence(context.Background(), 7, 1, 0); replayErr != nil {
		t.Fatalf("零页大小不应失败: %v", replayErr)
	}

	list, hasMore, err := model.List(context.Background(), 7, nil, 2)
	if err != nil || len(list) != 2 || list[0].UserSeq != 4 || list[1].UserSeq != 3 || !hasMore {
		t.Fatalf("通知首屏列表不正确: hasMore=%v rows=%+v err=%v", hasMore, list, err)
	}
	before := uint64(4)
	list, hasMore, err = model.List(context.Background(), 7, &before, 2)
	if err != nil || len(list) != 2 || list[0].UserSeq != 3 || list[1].UserSeq != 2 || !hasMore {
		t.Fatalf("通知翻页列表不正确: hasMore=%v rows=%+v err=%v", hasMore, list, err)
	}
	if conn.queryRows[len(conn.queryRows)-1].args[1] != uint64(4) {
		t.Fatalf("通知列表未传递 before_seq: %v", conn.queryRows[len(conn.queryRows)-1].args)
	}
	noMore, hasMore, err := model.List(context.Background(), 7, &before, 10)
	if err != nil || len(noMore) != 3 || hasMore {
		t.Fatalf("通知末页结果不正确: hasMore=%v rows=%+v err=%v", hasMore, noMore, err)
	}
	if _, _, err := model.List(context.Background(), 7, nil, 0); err != nil {
		t.Fatalf("零页大小列表不应失败: %v", err)
	}

	conn.failQueryRowOn = "stream_type"
	if _, err := model.GetSequence(context.Background(), 9); err == nil {
		t.Fatal("游标查询失败应返回错误")
	}
}

// TestUserNotificationsMarkIDsRead 校验单条已读锁定、批量更新、空列表与无未读记录分支
func TestUserNotificationsMarkIDsRead(t *testing.T) {
	t.Run("标记指定未读通知", func(t *testing.T) {
		model, conn := newNotificationTestModel()
		conn.notifications = []*UserNotifications{
			{Id: 10, EventId: "e10", UserId: 7, UserSeq: 1, IsRead: 0},
			{Id: 11, EventId: "e11", UserId: 7, UserSeq: 2, IsRead: 0},
			{Id: 12, EventId: "e12", UserId: 7, UserSeq: 3, IsRead: 0},
			{Id: 13, EventId: "e13", UserId: 8, UserSeq: 1, IsRead: 0},
		}
		conn.lockedIDs = []uint64{11, 12}
		conn.markIDsAffected = 2

		updated, unread, updatedIDs, err := model.MarkIDsRead(context.Background(), 7, []uint64{11, 12})
		if err != nil {
			t.Fatalf("标记指定已读失败: %v", err)
		}
		if updated != 2 || unread != 1 || len(updatedIDs) != 2 || updatedIDs[0] != 11 || updatedIDs[1] != 12 {
			t.Fatalf("单条已读结果不正确: updated=%d unread=%d ids=%v", updated, unread, updatedIDs)
		}
		if conn.txCount != 1 {
			t.Fatalf("应开启 1 个事务，实际 %d", conn.txCount)
		}
		if len(conn.queryRows) != 1 || !strings.Contains(conn.queryRows[0].query, "for update") {
			t.Fatalf("未读通知应使用加锁查询: %+v", conn.queryRows)
		}
		updateFound := false
		for _, exec := range conn.execs {
			if strings.Contains(exec.query, "id in") {
				updateFound = true
			}
		}
		if !updateFound {
			t.Fatal("未执行指定通知已读更新")
		}
	})

	t.Run("空 ID 只查询未读数", func(t *testing.T) {
		model, conn := newNotificationTestModel()
		conn.notifications = []*UserNotifications{{Id: 1, EventId: "e1", UserId: 7, UserSeq: 1}}

		updated, unread, updatedIDs, err := model.MarkIDsRead(context.Background(), 7, nil)
		if err != nil || updated != 0 || unread != 1 || updatedIDs != nil {
			t.Fatalf("空 ID 已读结果不正确: updated=%d unread=%d ids=%v err=%v", updated, unread, updatedIDs, err)
		}
		if conn.txCount != 0 || len(conn.execs) != 0 {
			t.Fatalf("空 ID 不应开启事务或更新: tx=%d execs=%+v", conn.txCount, conn.execs)
		}
	})

	t.Run("锁定为空时跳过更新", func(t *testing.T) {
		model, conn := newNotificationTestModel()
		conn.notifications = []*UserNotifications{{Id: 1, EventId: "e1", UserId: 7, UserSeq: 1}}
		conn.lockedIDs = nil

		updated, unread, updatedIDs, err := model.MarkIDsRead(context.Background(), 7, []uint64{1})
		if err != nil || updated != 0 || unread != 1 || len(updatedIDs) != 0 {
			t.Fatalf("锁定为空结果不正确: updated=%d unread=%d ids=%v err=%v", updated, unread, updatedIDs, err)
		}
		if len(conn.execs) != 0 {
			t.Fatalf("锁定为空不应执行已读更新: %+v", conn.execs)
		}
	})

	t.Run("锁定查询失败", func(t *testing.T) {
		model, conn := newNotificationTestModel()
		conn.failQueryRowsOn = "select id from `user_notifications`"
		if _, _, _, err := model.MarkIDsRead(context.Background(), 7, []uint64{1}); err == nil {
			t.Fatal("锁定通知失败应返回错误")
		}
	})
}

// TestUserNotificationsMarkReadThrough 校验全部已读按游标边界与显式最大序号取较小值并返回剩余未读数
func TestUserNotificationsMarkReadThrough(t *testing.T) {
	tests := []struct {
		name         string
		maxSeq       *uint64
		wantBoundary uint64
	}{
		{name: "缺省使用当前最高游标", maxSeq: nil, wantBoundary: 10},
		{name: "显式较小边界", maxSeq: func() *uint64 { value := uint64(6); return &value }(), wantBoundary: 6},
		{name: "显式较大边界不超过游标", maxSeq: func() *uint64 { value := uint64(20); return &value }(), wantBoundary: 10},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			model, conn := newNotificationTestModel()
			conn.cursors[cursorKey(7, "notification")] = 10
			conn.notifications = []*UserNotifications{
				{Id: 1, EventId: "e1", UserId: 7, UserSeq: 2, IsRead: 0},
				{Id: 2, EventId: "e2", UserId: 7, UserSeq: 5, IsRead: 0},
				{Id: 3, EventId: "e3", UserId: 7, UserSeq: 8, IsRead: 0},
				{Id: 4, EventId: "e4", UserId: 7, UserSeq: 12, IsRead: 0},
			}
			var expectedUpdated int64
			for _, row := range conn.notifications {
				if row.UserSeq <= test.wantBoundary {
					expectedUpdated++
				}
			}
			conn.markSeqAffected = expectedUpdated

			updated, unread, boundary, err := model.MarkReadThrough(context.Background(), 7, test.maxSeq)
			if err != nil {
				t.Fatalf("全部已读失败: %v", err)
			}
			if boundary != test.wantBoundary || updated != expectedUpdated || unread != 4-expectedUpdated {
				t.Fatalf("全部已读结果不正确: boundary=%d updated=%d unread=%d", boundary, updated, unread)
			}
			if conn.txCount != 1 {
				t.Fatalf("全部已读应开启 1 个事务，实际 %d", conn.txCount)
			}
			found := false
			for _, exec := range conn.execs {
				if strings.Contains(exec.query, "user_seq <= ?") {
					found = true
					if len(exec.args) != 2 || exec.args[0] != int64(7) || exec.args[1] != test.wantBoundary {
						t.Fatalf("全部已读更新参数不正确: %v", exec.args)
					}
				}
			}
			if !found {
				t.Fatal("未执行全部已读更新")
			}
		})
	}

	t.Run("游标锁定失败", func(t *testing.T) {
		model, conn := newNotificationTestModel()
		conn.failExecOn = "insert into `realtime_user_cursors`"
		if _, _, _, err := model.MarkReadThrough(context.Background(), 7, nil); err == nil {
			t.Fatal("游标锁定失败应返回错误")
		}
	})
}
