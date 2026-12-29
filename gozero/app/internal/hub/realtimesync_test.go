package hub

import (
	"context"
	"errors"
	"testing"
	"time"

	"app/common/constants"
	"app/model/chatMessages"
	"app/model/userNotifications"
)

type syncChatModelFake struct {
	SyncChatModel
	messages []*chatMessages.ChatMessages
}

func (m *syncChatModelFake) GetChatSequence(context.Context, int64) (uint64, error) {
	return 10, nil
}

func (m *syncChatModelFake) GetMessagesAfterSeq(_ context.Context, _ int64, _ uint64, _ int) ([]*chatMessages.ChatMessages, bool, error) {
	return m.messages, true, nil
}

func (m *syncChatModelFake) GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error) {
	return map[int64]int64{5: 2}, nil
}

type syncNotificationModelFake struct {
	SyncNotificationModel
	rows []*userNotifications.UserNotifications
}

func (m *syncNotificationModelFake) GetSequence(context.Context, int64) (uint64, error) {
	return 4, nil
}

func (m *syncNotificationModelFake) GetAfterSequence(_ context.Context, _ int64, _ uint64, _ int) ([]*userNotifications.UserNotifications, bool, error) {
	return m.rows, false, nil
}

func (m *syncNotificationModelFake) UnreadCount(context.Context, int64) (int64, error) {
	return 3, nil
}

func TestSyncBuildsReplayFramesAndRetainsIndependentCursors(t *testing.T) {
	service := NewSyncService(
		&syncChatModelFake{messages: []*chatMessages.ChatMessages{{
			Id: 17, SenderId: 5, ReceiverId: 7, Content: "你好", ReceiverSeq: 8,
			CreatedAt: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
		}}},
		&syncNotificationModelFake{rows: []*userNotifications.UserNotifications{{
			Id: 29, UserId: 7, UserSeq: 3, Type: "article_published",
			Payload:   `{"article_id":11,"author_id":5,"author_name":"作者","title":"新文章","published_at":"2026-12-19T10:00:00"}`,
			CreatedAt: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
		}}},
	)

	result, err := service.Sync(context.Background(), 7, 7, 2, 100)
	if err != nil {
		t.Fatalf("补发失败: %v", err)
	}
	if len(result.WSFrames) != 2 || len(result.SSEFrames) != 2 || !result.HasMore {
		t.Fatalf("补发帧数或分页标记不正确: %+v", result)
	}
	if result.NextChatSeq != 8 || result.NextNotificationSeq != 3 {
		t.Fatalf("两个流的游标应独立推进: chat=%d notice=%d", result.NextChatSeq, result.NextNotificationSeq)
	}
	if !result.WSFrames[0].Replayed || result.SSEFrames[1].Notice.NotificationSeq != 3 || result.SSEFrames[1].Id != "notice:3" {
		t.Fatalf("补发帧缺少游标或补发标记: %+v", result)
	}
}

func TestSyncReplaysChatMessageNotification(t *testing.T) {
	service := NewSyncService(
		&syncChatModelFake{},
		&syncNotificationModelFake{rows: []*userNotifications.UserNotifications{{
			Id: 30, UserId: 7, UserSeq: 5, Type: constants.NotificationChatMessageType,
			Payload:   `{"message_id":47,"sender_id":5,"content":"你好"}`,
			CreatedAt: time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC),
		}}},
	)

	result, err := service.Sync(context.Background(), 7, 0, 4, 100)
	if err != nil {
		t.Fatalf("补发聊天通知失败: %v", err)
	}
	if len(result.SSEFrames) != 1 || result.SSEFrames[0].Type != constants.NotificationChatMessageType ||
		result.SSEFrames[0].Id != "notice:5" || result.SSEFrames[0].Notice == nil ||
		result.SSEFrames[0].Notice.SenderId != 5 || result.SSEFrames[0].Notice.MessageId != 47 ||
		result.SSEFrames[0].Notice.Content != "你好" {
		t.Fatalf("聊天通知补发帧不正确: %+v", result.SSEFrames)
	}
}

// syncChatModelScripted 可注入错误与结果的聊天同步模型替身
type syncChatModelScripted struct {
	SyncChatModel
	unread      map[int64]int64
	unreadErr   error
	seq         uint64
	seqErr      error
	messages    []*chatMessages.ChatMessages
	hasMore     bool
	messagesErr error
}

// GetAllUnreadCounts 返回预置未读映射或错误
func (m *syncChatModelScripted) GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error) {
	return m.unread, m.unreadErr
}

// GetChatSequence 返回预置聊天游标或错误
func (m *syncChatModelScripted) GetChatSequence(context.Context, int64) (uint64, error) {
	return m.seq, m.seqErr
}

// GetMessagesAfterSeq 返回预置补发消息、分页标记或错误
func (m *syncChatModelScripted) GetMessagesAfterSeq(context.Context, int64, uint64, int) ([]*chatMessages.ChatMessages, bool, error) {
	return m.messages, m.hasMore, m.messagesErr
}

// syncNotificationModelScripted 可注入错误与结果的通知同步模型替身
type syncNotificationModelScripted struct {
	SyncNotificationModel
	unread    int64
	unreadErr error
	seq       uint64
	seqErr    error
	rows      []*userNotifications.UserNotifications
	hasMore   bool
	rowsErr   error
}

// GetSequence 返回预置通知游标或错误
func (m *syncNotificationModelScripted) GetSequence(context.Context, int64) (uint64, error) {
	return m.seq, m.seqErr
}

// GetAfterSequence 返回预置通知补发记录、分页标记或错误
func (m *syncNotificationModelScripted) GetAfterSequence(context.Context, int64, uint64, int) ([]*userNotifications.UserNotifications, bool, error) {
	return m.rows, m.hasMore, m.rowsErr
}

// UnreadCount 返回预置通知未读数或错误
func (m *syncNotificationModelScripted) UnreadCount(context.Context, int64) (int64, error) {
	return m.unread, m.unreadErr
}

// TestSyncServiceNilDependencyGuards 覆盖服务与依赖缺失时的错误返回分支
func TestSyncServiceNilDependencyGuards(t *testing.T) {
	var nilService *SyncService
	if _, err := nilService.SSEInitial(context.Background(), 7); err == nil {
		t.Fatal("nil 服务 SSEInitial 应报错")
	}
	if _, err := nilService.WSInitial(context.Background(), 7); err == nil {
		t.Fatal("nil 服务 WSInitial 应报错")
	}
	if _, err := nilService.InitialState(context.Background(), 7); err == nil {
		t.Fatal("nil 服务 InitialState 应报错")
	}
	if _, err := nilService.Sync(context.Background(), 7, 1, 2, 10); err == nil {
		t.Fatal("nil 服务 Sync 应报错")
	}

	empty := &SyncService{}
	if _, err := empty.SSEInitial(context.Background(), 7); err == nil {
		t.Fatal("缺少依赖 SSEInitial 应报错")
	}
	if _, err := empty.WSInitial(context.Background(), 7); err == nil {
		t.Fatal("缺少依赖 WSInitial 应报错")
	}
	if _, err := empty.InitialState(context.Background(), 7); err == nil {
		t.Fatal("缺少依赖 InitialState 应报错")
	}
	if _, err := empty.Sync(context.Background(), 7, 1, 2, 10); err == nil {
		t.Fatal("缺少依赖 Sync 应报错")
	}
	noChat := &SyncService{notifications: &syncNotificationModelScripted{}}
	if _, err := noChat.SSEInitial(context.Background(), 7); err == nil {
		t.Fatal("缺少聊天模型应报错")
	}
	noNotice := &SyncService{chat: &syncChatModelScripted{}}
	if _, err := noNotice.WSInitial(context.Background(), 7); err == nil {
		t.Fatal("缺少通知模型应报错")
	}
}

// TestSyncServiceInitialStateAndFrames 覆盖首帧构造、空未读映射回填与四类查询错误传播
func TestSyncServiceInitialStateAndFrames(t *testing.T) {
	service := NewSyncService(
		&syncChatModelScripted{unread: nil, seq: 12},
		&syncNotificationModelScripted{unread: 4, seq: 8},
	)
	state, err := service.InitialState(context.Background(), 7)
	if err != nil {
		t.Fatalf("读取初始状态失败: %v", err)
	}
	if state.ChatSeq != 12 || state.NotificationSeq != 8 || state.NotificationUnread != 4 || state.ChatUnread == nil {
		t.Fatalf("初始状态不正确: %+v", state)
	}

	sseFrame, err := service.SSEInitial(context.Background(), 7)
	if err != nil {
		t.Fatalf("构造 SSE 首帧失败: %v", err)
	}
	if sseFrame.Type != constants.RealtimeConnectedFrameType || sseFrame.UserId != 7 ||
		sseFrame.NotificationUnread != 4 || sseFrame.LastMessageSeq != 12 || sseFrame.LastNotificationSeq != 8 ||
		sseFrame.Ts == "" || sseFrame.UnreadCounts == nil {
		t.Fatalf("SSE 首帧内容不正确: %+v", sseFrame)
	}
	wsFrame, err := service.WSInitial(context.Background(), 7)
	if err != nil {
		t.Fatalf("构造 WS 首帧失败: %v", err)
	}
	if wsFrame.Type != constants.RealtimeConnectedFrameType || wsFrame.NotificationUnread != 4 ||
		wsFrame.LastMessageSeq != 12 || wsFrame.LastNotificationSeq != 8 {
		t.Fatalf("WS 首帧内容不正确: %+v", wsFrame)
	}

	errorCases := []struct {
		name string
		chat *syncChatModelScripted
		noti *syncNotificationModelScripted
	}{
		{
			name: "聊天未读失败",
			chat: &syncChatModelScripted{unreadErr: errors.New("chat unread")},
			noti: &syncNotificationModelScripted{},
		},
		{
			name: "通知未读失败",
			chat: &syncChatModelScripted{},
			noti: &syncNotificationModelScripted{unreadErr: errors.New("notice unread")},
		},
		{
			name: "聊天游标失败",
			chat: &syncChatModelScripted{seqErr: errors.New("chat seq")},
			noti: &syncNotificationModelScripted{},
		},
		{
			name: "通知游标失败",
			chat: &syncChatModelScripted{},
			noti: &syncNotificationModelScripted{seqErr: errors.New("notice seq")},
		},
	}
	for _, c := range errorCases {
		t.Run(c.name, func(t *testing.T) {
			svc := NewSyncService(c.chat, c.noti)
			if _, err := svc.InitialState(context.Background(), 7); err == nil {
				t.Fatal("InitialState 应返回错误")
			}
			if _, err := svc.SSEInitial(context.Background(), 7); err == nil {
				t.Fatal("SSEInitial 应传播错误")
			}
			if _, err := svc.WSInitial(context.Background(), 7); err == nil {
				t.Fatal("WSInitial 应传播错误")
			}
		})
	}
}

// TestSyncServiceErrorAndDoneBranches 覆盖补发查询错误、非法载荷、空结果与完成帧构造分支
func TestSyncServiceErrorAndDoneBranches(t *testing.T) {
	errorCases := []struct {
		name string
		chat *syncChatModelScripted
		noti *syncNotificationModelScripted
	}{
		{name: "聊天补发失败", chat: &syncChatModelScripted{messagesErr: errors.New("chat failed")}, noti: &syncNotificationModelScripted{}},
		{name: "通知补发失败", chat: &syncChatModelScripted{}, noti: &syncNotificationModelScripted{rowsErr: errors.New("notice failed")}},
		{name: "未读数失败", chat: &syncChatModelScripted{}, noti: &syncNotificationModelScripted{unreadErr: errors.New("unread failed")}},
		{name: "通知载荷非法", chat: &syncChatModelScripted{}, noti: &syncNotificationModelScripted{rows: []*userNotifications.UserNotifications{{
			Id: 1, UserId: 7, UserSeq: 3, Type: constants.NotificationArticlePublishedType, Payload: "not-json",
		}}}},
	}
	for _, c := range errorCases {
		t.Run(c.name, func(t *testing.T) {
			svc := NewSyncService(c.chat, c.noti)
			if _, err := svc.Sync(context.Background(), 7, 1, 2, 10); err == nil {
				t.Fatal("Sync 应返回错误")
			}
		})
	}

	emptyService := NewSyncService(&syncChatModelScripted{}, &syncNotificationModelScripted{})
	result, err := emptyService.Sync(context.Background(), 7, 3, 4, 10)
	if err != nil {
		t.Fatalf("空补发失败: %v", err)
	}
	if result.HasMore || result.NextChatSeq != 3 || result.NextNotificationSeq != 4 ||
		len(result.WSFrames) != 0 || len(result.SSEFrames) != 0 {
		t.Fatalf("空补发结果不正确: %+v", result)
	}

	result.NextChatSeq = 9
	result.NextNotificationSeq = 10
	result.HasMore = true
	wsDone := SyncDoneWS(result)
	if wsDone.Type != constants.ChatSyncDoneFrameType || wsDone.NextMessageSeq != 9 ||
		wsDone.NextNotificationSeq != 10 || !wsDone.HasMore {
		t.Fatalf("WS 完成帧不正确: %+v", wsDone)
	}
	sseDone := SyncDoneSSE(result, 7)
	if sseDone.Type != constants.ChatSyncDoneFrameType || sseDone.UserId != 7 ||
		sseDone.NextMessageSeq != 9 || sseDone.NextNotificationSeq != 10 || !sseDone.HasMore || sseDone.Ts == "" {
		t.Fatalf("SSE 完成帧不正确: %+v", sseDone)
	}
}

// TestSyncServiceRunsIndependentQueriesConcurrently 用屏障验证初始四路与补发三路查询通过 mr.Finish 并发执行
func TestSyncServiceRunsIndependentQueriesConcurrently(t *testing.T) {
	arrived := make(chan string, 4)
	release := make(chan struct{})

	chat := &syncChatModelBarrier{
		arrived: arrived,
		release: release,
	}
	notifications := &syncNotificationModelBarrier{
		arrived: arrived,
		release: release,
	}
	service := NewSyncService(chat, notifications)

	runWithBarrier := func(t *testing.T, want int, invoke func() error) {
		t.Helper()
		done := make(chan error, 1)
		go func() { done <- invoke() }()
		for i := 0; i < want; i++ {
			select {
			case <-arrived:
			case <-time.After(time.Second):
				close(release)
				t.Fatalf("独立查询未并发到达屏障，期望 %d 路，实际 %d 路", want, i)
			}
		}
		close(release)
		if err := <-done; err != nil {
			t.Fatalf("并发查询失败: %v", err)
		}
	}

	t.Run("初始状态四路并发", func(t *testing.T) {
		runWithBarrier(t, 4, func() error {
			state, err := service.InitialState(context.Background(), 7)
			if err == nil && (state.ChatSeq != 10 || state.NotificationSeq != 4 || state.NotificationUnread != 3) {
				t.Errorf("初始状态不正确: %+v", state)
			}
			return err
		})
	})

	arrived = make(chan string, 3)
	release = make(chan struct{})
	chat.arrived, chat.release = arrived, release
	notifications.arrived, notifications.release = arrived, release
	t.Run("补发三路并发", func(t *testing.T) {
		runWithBarrier(t, 3, func() error {
			result, err := service.Sync(context.Background(), 7, 1, 2, 10)
			if err == nil && (result.NextChatSeq != 1 || result.NextNotificationSeq != 2) {
				t.Errorf("补发游标不正确: %+v", result)
			}
			return err
		})
	})
}

// syncChatModelBarrier 在每次查询到达时通知屏障并等待统一放行
type syncChatModelBarrier struct {
	SyncChatModel
	arrived chan string
	release chan struct{}
}

// GetChatSequence 通知到达屏障后返回预置游标
func (m *syncChatModelBarrier) GetChatSequence(context.Context, int64) (uint64, error) {
	m.arrived <- "chat-seq"
	<-m.release
	return 10, nil
}

// GetAllUnreadCounts 通知到达屏障后返回预置未读映射
func (m *syncChatModelBarrier) GetAllUnreadCounts(context.Context, int64) (map[int64]int64, error) {
	m.arrived <- "chat-unread"
	<-m.release
	return map[int64]int64{5: 2}, nil
}

// GetMessagesAfterSeq 通知到达屏障后返回空补发页
func (m *syncChatModelBarrier) GetMessagesAfterSeq(context.Context, int64, uint64, int) ([]*chatMessages.ChatMessages, bool, error) {
	m.arrived <- "chat-messages"
	<-m.release
	return nil, false, nil
}

// syncNotificationModelBarrier 在每次通知查询到达时通知屏障并等待统一放行
type syncNotificationModelBarrier struct {
	SyncNotificationModel
	arrived chan string
	release chan struct{}
}

// GetSequence 通知到达屏障后返回预置游标
func (m *syncNotificationModelBarrier) GetSequence(context.Context, int64) (uint64, error) {
	m.arrived <- "notice-seq"
	<-m.release
	return 4, nil
}

// UnreadCount 通知到达屏障后返回预置未读数
func (m *syncNotificationModelBarrier) UnreadCount(context.Context, int64) (int64, error) {
	m.arrived <- "notice-unread"
	<-m.release
	return 3, nil
}

// GetAfterSequence 通知到达屏障后返回空补发页
func (m *syncNotificationModelBarrier) GetAfterSequence(context.Context, int64, uint64, int) ([]*userNotifications.UserNotifications, bool, error) {
	m.arrived <- "notice-rows"
	<-m.release
	return nil, false, nil
}
