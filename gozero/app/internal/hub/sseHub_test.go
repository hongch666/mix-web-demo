package hub

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"app/common/constants"
	commontestkit "app/common/testkit"
	"app/internal/types"
)

// 验证该测试场景的预期行为

func TestSSEHubRegisterSendAndUnregister(t *testing.T) {
	hub := newSSEHubForTest()
	send := make(chan any, 1)
	hub.RegisterClient(context.Background(), 7, "connection", send, make(chan bool))
	hub.SendNotificationToUser(context.Background(), 7, &types.ChatSSEMessage{Type: "message"})
	if len(send) != 1 {
		t.Fatal("registered client should receive notification")
	}
	hub.UnregisterClient(context.Background(), 7, "connection")
	if len(hub.clients) != 0 {
		t.Fatal("last client should be removed from hub")
	}
}

// 验证该测试场景的预期行为

func TestSSEHubIgnoresEmptyConnectionIDAndNilNotification(t *testing.T) {
	hub := newSSEHubForTest()
	send := make(chan any, 1)
	hub.RegisterClient(context.Background(), 7, "", send, make(chan bool))
	hub.SendNotificationToUser(context.Background(), 7, nil)
	if len(hub.clients) != 0 || len(send) != 0 {
		t.Fatal("invalid registration or notification should be ignored")
	}
}

// 验证该测试场景的预期行为

func TestFormatSSEMessage(t *testing.T) {
	if FormatSSEMessage(nil) != "" {
		t.Fatal("nil SSE payload should be empty")
	}
	message := FormatSSEMessage(map[string]string{"type": "message"})
	if message != "data: {\"type\":\"message\"}\n\n" {
		t.Fatalf("unexpected SSE format: %q", message)
	}
}

func TestFormatSSEMessageUsesCursorIDExceptForSelfSentFrames(t *testing.T) {
	frame := &types.ChatSSEMessage{Id: "chat:8", Type: "message"}
	formatted := FormatSSEMessage(frame)
	if !strings.HasPrefix(formatted, "id: chat:8\ndata: ") {
		t.Fatalf("SSE 消息应包含事件 ID: %q", formatted)
	}
	valueFormatted := FormatSSEMessage(*frame)
	if !strings.HasPrefix(valueFormatted, "id: chat:8\ndata: ") {
		t.Fatalf("值类型补发帧应包含事件 ID: %q", valueFormatted)
	}
	frame.SelfSent = true
	formatted = FormatSSEMessage(frame)
	if strings.HasPrefix(formatted, "id:") {
		t.Fatalf("自同步帧不应推进 SSE 游标: %q", formatted)
	}
}

func TestSSEHubRejectsConnectionOverUserLimit(t *testing.T) {
	hub := newSSEHubForTest()
	for index := 0; index < constants.RealtimeMaxConnectionsPerUser; index++ {
		if !hub.RegisterClient(context.Background(), 7, NewConnectionID("sse"), make(chan any, 1), make(chan bool)) {
			t.Fatalf("第 %d 条连接未注册", index)
		}
	}
	if hub.RegisterClient(context.Background(), 7, "overflow", make(chan any, 1), make(chan bool)) {
		t.Fatal("超过单用户连接上限的连接应被拒绝")
	}
}

// 验证该测试场景的预期行为

func TestSSEHubBroadcastsToAllUsers(t *testing.T) {
	hub := newSSEHubForTest()
	first := make(chan any, 1)
	second := make(chan any, 1)
	hub.RegisterClient(context.Background(), 7, "first", first, make(chan bool))
	hub.RegisterClient(context.Background(), 8, "second", second, make(chan bool))
	hub.BroadcastNotification(context.Background(), "broadcast")
	if <-first != "broadcast" || <-second != "broadcast" {
		t.Fatal("broadcast should reach every registered client")
	}
}

// sseTestWriter 记录 SSE 写出内容并可按写出次数注入失败与触发回调
type sseTestWriter struct {
	header  http.Header
	mu      sync.Mutex
	buf     strings.Builder
	writes  int
	failAt  int
	onWrite func(writes int, content string)
}

// Header 返回可写的响应头集合
func (w *sseTestWriter) Header() http.Header {
	if w.header == nil {
		w.header = make(http.Header)
	}
	return w.header
}

// Write 记录写出内容，命中失败序号时返回错误
func (w *sseTestWriter) Write(p []byte) (int, error) {
	w.mu.Lock()
	w.writes++
	current := w.writes
	failed := w.failAt > 0 && current == w.failAt
	if !failed {
		w.buf.Write(p)
	}
	callback := w.onWrite
	w.mu.Unlock()
	if callback != nil {
		callback(current, string(p))
	}
	if failed {
		return 0, errors.New("write failed")
	}
	return len(p), nil
}

// WriteHeader 记录状态码，当前测试不需要额外处理
func (w *sseTestWriter) WriteHeader(int) {}

// Flush 满足 http.Flusher，验证连接处理中的刷新分支
func (w *sseTestWriter) Flush() {}

// String 返回累计写出的内容
func (w *sseTestWriter) String() string {
	w.mu.Lock()
	defer w.mu.Unlock()
	return w.buf.String()
}

// waitSSEClient 读取用户当前注册的 SSE 客户端
func waitSSEClient(t *testing.T, hub *SSEHubManager, userID int64) *SSEClient {
	t.Helper()
	hub.mu.RLock()
	defer hub.mu.RUnlock()
	for _, client := range hub.clients[userID] {
		return client
	}
	t.Fatalf("用户 %d 未注册 SSE 连接", userID)
	return nil
}

// TestSSEHubRegisterAndUnregisterEdgeBranches 覆盖重复注册、关闭后拒绝与无效注销分支
func TestSSEHubRegisterAndUnregisterEdgeBranches(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	hub := NewSSEHub(logger)
	if !hub.CanAcceptConnection(7) {
		t.Fatal("初始状态应允许连接")
	}
	var nilHub *SSEHubManager
	if !nilHub.CanAcceptConnection(7) {
		t.Fatal("nil Hub 应允许连接")
	}
	if !hub.RegisterClient(context.Background(), 7, "same", make(chan any, 1), make(chan bool)) {
		t.Fatal("首次注册应成功")
	}
	if hub.RegisterClient(context.Background(), 7, "same", make(chan any, 1), make(chan bool)) {
		t.Fatal("重复连接标识应被拒绝")
	}
	hub.UnregisterClient(context.Background(), 7, "")
	hub.UnregisterClient(context.Background(), 99, "missing")
	hub.UnregisterClient(context.Background(), 7, "missing")
	hub.UnregisterClient(context.Background(), 7, "same")
	hub.UnregisterClient(context.Background(), 7, "same")

	hub.mu.Lock()
	hub.closing = true
	hub.mu.Unlock()
	if hub.RegisterClient(context.Background(), 8, "closed", make(chan any, 1), make(chan bool)) {
		t.Fatal("关闭后不应再注册")
	}
}

// TestSSEHubCloseAllAndBroadcastBranches 覆盖关闭广播、空客户端与发送缓冲满分支
func TestSSEHubCloseAllAndBroadcastBranches(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	hub := NewSSEHub(logger)
	full := make(chan any)
	ready := make(chan bool, 1)
	hub.clients[7] = map[string]*SSEClient{
		"nil":    nil,
		"full":   {UserID: 7, ConnectionID: "full", SendCh: full},
		"closed": {UserID: 7, ConnectionID: "closed", SendCh: make(chan any, 1), CloseCh: make(chan bool, 1)},
	}
	hub.BroadcastNotification(context.Background(), map[string]string{"type": "notice"})
	hub.SendNotificationToUser(context.Background(), 7, &types.ChatSSEMessage{Type: "message"})
	if len(ready) != 0 {
		t.Fatal("无缓冲通道不应收到消息")
	}
	hub.CloseAll()
	if len(hub.clients[7]["closed"].CloseCh) != 1 {
		t.Fatal("关闭信号应推送到缓冲关闭通道")
	}

	emptyHub := &SSEHubManager{clients: map[int64]map[string]*SSEClient{}}
	emptyHub.BroadcastNotification(context.Background(), "none")
	emptyHub.SendNotificationToUser(context.Background(), 1, &types.ChatSSEMessage{Type: "none"})
	emptyHub.CloseAll()
}

// TestResolveSSECursorsBranches 覆盖双游标与 Last-Event-ID 各类解析分支
func TestResolveSSECursorsBranches(t *testing.T) {
	chat := uint64(3)
	notice := uint64(4)
	req := httptest.NewRequest(http.MethodGet, "/sse", nil)

	if _, _, ok := resolveSSECursors(req, []*uint64{nil, nil}, 1, 2); ok {
		t.Fatal("双游标均为空且无请求头时不应补发")
	}
	chatSeq, noticeSeq, ok := resolveSSECursors(req, []*uint64{&chat, nil}, 1, 2)
	if !ok || chatSeq != 3 || noticeSeq != 2 {
		t.Fatalf("仅聊天游标结果不正确: %d %d %v", chatSeq, noticeSeq, ok)
	}
	chatSeq, noticeSeq, ok = resolveSSECursors(req, []*uint64{nil, &notice}, 1, 2)
	if !ok || chatSeq != 1 || noticeSeq != 4 {
		t.Fatalf("仅通知游标结果不正确: %d %d %v", chatSeq, noticeSeq, ok)
	}

	req.Header.Set("Last-Event-ID", "chat:8")
	if chatSeq, noticeSeq, ok = resolveSSECursors(req, nil, 1, 2); !ok || chatSeq != 8 || noticeSeq != 2 {
		t.Fatalf("聊天事件 ID 解析不正确: %d %d %v", chatSeq, noticeSeq, ok)
	}
	req.Header.Set("Last-Event-ID", "chat:bad")
	if _, _, ok = resolveSSECursors(req, nil, 1, 2); ok {
		t.Fatal("非法聊天事件 ID 不应补发")
	}
	req.Header.Set("Last-Event-ID", "notice:9")
	if chatSeq, noticeSeq, ok = resolveSSECursors(req, nil, 1, 2); !ok || chatSeq != 1 || noticeSeq != 9 {
		t.Fatalf("通知事件 ID 解析不正确: %d %d %v", chatSeq, noticeSeq, ok)
	}
	req.Header.Set("Last-Event-ID", "notice:bad")
	if _, _, ok = resolveSSECursors(req, nil, 1, 2); ok {
		t.Fatal("非法通知事件 ID 不应补发")
	}
	req.Header.Set("Last-Event-ID", "other:1")
	if _, _, ok = resolveSSECursors(req, nil, 1, 2); ok {
		t.Fatal("未知前缀不应补发")
	}
}

// TestSSEHubHandleConnectionRejectsWhenClosing 校验 Hub 关闭后新连接返回限流错误
func TestSSEHubHandleConnectionRejectsWhenClosing(t *testing.T) {
	hub := &SSEHubManager{clients: map[int64]map[string]*SSEClient{}, closing: true}
	recorder := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodGet, "/sse", nil)
	hub.HandleConnection(recorder, req, 7)
	if recorder.Code != constants.HttpTooManyRequests {
		t.Fatalf("关闭后应返回限流状态码，实际 %d", recorder.Code)
	}
}

// TestSSEHubHandleConnectionReplaysInitialStateAndFrames 覆盖首帧初始化、补发帧与完成帧写出
func TestSSEHubHandleConnectionReplaysInitialStateAndFrames(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	hub := NewSSEHub(logger)
	auditStore := &auditStoreFake{}
	writer := NewAuditWriterWithStore(auditStore, logger, "unit-test:8082")
	hub.ConfigureAudit(writer)

	var replayUserID int64
	var replayChatSeq, replayNoticeSeq uint64
	var replayCalls int
	hub.ConfigureRealtime(
		func(context.Context, int64) (types.ChatSSEMessage, error) {
			return types.ChatSSEMessage{LastMessageSeq: 10, LastNotificationSeq: 5, UnreadCounts: map[int64]int64{2: 1}}, nil
		},
		func(_ context.Context, userID int64, chatSeq, noticeSeq uint64) (SSEReplayResult, error) {
			replayCalls++
			replayUserID, replayChatSeq, replayNoticeSeq = userID, chatSeq, noticeSeq
			return SSEReplayResult{
				Frames:              []types.ChatSSEMessage{{Id: "chat:11", Type: constants.ChatMessageFrameType}},
				NextChatSeq:         11,
				NextNotificationSeq: noticeSeq,
			}, nil
		},
	)

	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	output := &sseTestWriter{}
	output.onWrite = func(_ int, content string) {
		if strings.Contains(content, constants.ChatSyncDoneFrameType) {
			cancel()
		}
	}
	req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
	hub.HandleConnection(output, req, 7, nil, uint64Ptr(5))

	text := output.String()
	if !strings.Contains(text, constants.RealtimeConnectedFrameType) ||
		!strings.Contains(text, "id: chat:11") || !strings.Contains(text, constants.ChatSyncDoneFrameType) {
		t.Fatalf("SSE 输出缺少首帧、补发帧或完成帧: %s", text)
	}
	if replayCalls != 1 || replayUserID != 7 || replayChatSeq != 10 || replayNoticeSeq != 5 {
		t.Fatalf("补发参数不正确: calls=%d user=%d chat=%d notice=%d", replayCalls, replayUserID, replayChatSeq, replayNoticeSeq)
	}
	if output.Header().Get(constants.HeaderContentType) != "text/event-stream" {
		t.Fatal("SSE 响应头 Content-Type 不正确")
	}
	hub.mu.RLock()
	remaining := len(hub.clients)
	hub.mu.RUnlock()
	if remaining != 0 {
		t.Fatalf("连接结束后应注销客户端，剩余 %d", remaining)
	}
	writer.Close()
	if len(auditStore.events) < 2 {
		t.Fatalf("连接建立与关闭应写入审计记录，实际 %d 条", len(auditStore.events))
	}
}

// TestSSEHubHandleConnectionReplayPaginationBranches 覆盖补发翻页、游标不变中断与错误返回分支
func TestSSEHubHandleConnectionReplayPaginationBranches(t *testing.T) {
	t.Run("游标不前进时结束补发", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		hub.ConfigureRealtime(nil, func(_ context.Context, _ int64, chatSeq, noticeSeq uint64) (SSEReplayResult, error) {
			return SSEReplayResult{NextChatSeq: chatSeq, NextNotificationSeq: noticeSeq, HasMore: true}, nil
		})
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		output := &sseTestWriter{}
		output.onWrite = func(_ int, content string) {
			if strings.Contains(content, constants.ChatSyncDoneFrameType) {
				cancel()
			}
		}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
		chatSeq, noticeSeq := uint64(1), uint64(2)
		hub.HandleConnection(output, req, 7, &chatSeq, &noticeSeq)
		if !strings.Contains(output.String(), `"has_more":true`) {
			t.Fatalf("游标不变时应输出 has_more 完成帧: %s", output.String())
		}
	})

	t.Run("补发查询失败提前返回", func(t *testing.T) {
		logger := commontestkit.NewTestLogger(t)
		hub := NewSSEHub(logger)
		hub.ConfigureRealtime(nil, func(context.Context, int64, uint64, uint64) (SSEReplayResult, error) {
			return SSEReplayResult{}, errors.New("replay failed")
		})
		output := &sseTestWriter{}
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
		chatSeq, noticeSeq := uint64(1), uint64(2)
		hub.HandleConnection(output, req, 7, &chatSeq, &noticeSeq)
		if strings.Contains(output.String(), constants.ChatSyncDoneFrameType) {
			t.Fatal("补发失败不应输出完成帧")
		}
	})

	t.Run("补发期间收到关闭信号", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		hub.ConfigureRealtime(nil, func(ctx context.Context, userID int64, _, _ uint64) (SSEReplayResult, error) {
			client := waitSSEClient(t, hub, userID)
			client.CloseCh <- true
			return SSEReplayResult{HasMore: true, NextChatSeq: 9}, nil
		})
		output := &sseTestWriter{}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil)
		chatSeq := uint64(1)
		hub.HandleConnection(output, req, 7, &chatSeq, uint64Ptr(2))
		if strings.Contains(output.String(), constants.ChatSyncDoneFrameType) {
			t.Fatal("关闭后不应继续输出完成帧")
		}
	})

	t.Run("补发期间上下文取消", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		hub.ConfigureRealtime(nil, func(context.Context, int64, uint64, uint64) (SSEReplayResult, error) {
			cancel()
			return SSEReplayResult{HasMore: true, NextChatSeq: 9}, nil
		})
		output := &sseTestWriter{}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
		chatSeq := uint64(1)
		hub.HandleConnection(output, req, 7, &chatSeq, uint64Ptr(2))
		if strings.Contains(output.String(), constants.ChatSyncDoneFrameType) {
			t.Fatal("上下文取消后不应继续输出完成帧")
		}
	})

	t.Run("补发多页后正常完成", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		calls := 0
		hub.ConfigureRealtime(nil, func(_ context.Context, _ int64, chatSeq, noticeSeq uint64) (SSEReplayResult, error) {
			calls++
			if calls == 1 {
				return SSEReplayResult{Frames: []types.ChatSSEMessage{{Id: "chat:2", Type: "chat_message"}}, NextChatSeq: 2, NextNotificationSeq: noticeSeq, HasMore: true}, nil
			}
			return SSEReplayResult{NextChatSeq: 2, NextNotificationSeq: noticeSeq}, nil
		})
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		output := &sseTestWriter{}
		output.onWrite = func(_ int, content string) {
			if strings.Contains(content, constants.ChatSyncDoneFrameType) {
				cancel()
			}
		}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
		chatSeq, noticeSeq := uint64(1), uint64(2)
		hub.HandleConnection(output, req, 7, &chatSeq, &noticeSeq)
		if calls != 2 || !strings.Contains(output.String(), "id: chat:2") {
			t.Fatalf("多页补发不正确: calls=%d output=%s", calls, output.String())
		}
	})
}

// TestSSEHubHandleConnectionEarlyReturnBranches 覆盖初始化失败、写出失败与关闭信号分支
func TestSSEHubHandleConnectionEarlyReturnBranches(t *testing.T) {
	t.Run("初始化状态失败", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		hub.ConfigureRealtime(func(context.Context, int64) (types.ChatSSEMessage, error) {
			return types.ChatSSEMessage{}, errors.New("init failed")
		}, nil)
		output := &sseTestWriter{}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil)
		hub.HandleConnection(output, req, 7)
		if output.String() != "" {
			t.Fatalf("初始化失败不应输出帧: %s", output.String())
		}
	})

	t.Run("首帧写出失败", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		output := &sseTestWriter{failAt: 1}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil)
		hub.HandleConnection(output, req, 7)
		if len(hub.clients) != 0 {
			t.Fatal("写出失败后应注销客户端")
		}
	})

	t.Run("补发帧写出失败", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		hub.ConfigureRealtime(nil, func(context.Context, int64, uint64, uint64) (SSEReplayResult, error) {
			return SSEReplayResult{Frames: []types.ChatSSEMessage{{Id: "chat:2", Type: "chat_message"}}, NextChatSeq: 2}, nil
		})
		output := &sseTestWriter{failAt: 2}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil)
		chatSeq := uint64(1)
		hub.HandleConnection(output, req, 7, &chatSeq, uint64Ptr(2))
		if strings.Contains(output.String(), constants.ChatSyncDoneFrameType) {
			t.Fatal("补发帧写出失败后不应继续输出完成帧")
		}
	})

	t.Run("完成帧写出失败", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		hub.ConfigureRealtime(nil, func(context.Context, int64, uint64, uint64) (SSEReplayResult, error) {
			return SSEReplayResult{NextChatSeq: 2}, nil
		})
		output := &sseTestWriter{failAt: 2}
		req := httptest.NewRequest(http.MethodGet, "/sse", nil)
		chatSeq := uint64(1)
		hub.HandleConnection(output, req, 7, &chatSeq, uint64Ptr(2))
		if output.writes != 2 {
			t.Fatalf("完成帧写出失败应止于第 2 次写出，实际 %d", output.writes)
		}
	})
}

// TestSSEHubHandleConnectionEventLoopBranches 覆盖通知发送、空消息跳过、写出失败与关闭信号分支
func TestSSEHubHandleConnectionEventLoopBranches(t *testing.T) {
	t.Run("发送通知并跳过空消息", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		ready := make(chan struct{}, 1)
		sent := make(chan struct{}, 1)
		output := &sseTestWriter{}
		output.onWrite = func(writes int, _ string) {
			switch writes {
			case 1:
				ready <- struct{}{}
			case 2:
				sent <- struct{}{}
			}
		}
		done := make(chan struct{})
		req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
		go func() {
			defer close(done)
			hub.HandleConnection(output, req, 7)
		}()
		<-ready
		client := waitSSEClient(t, hub, 7)
		client.SendCh <- nil
		client.SendCh <- &types.ChatSSEMessage{Type: "message"}
		<-sent
		cancel()
		<-done
		if !strings.Contains(output.String(), `"type":"message"`) {
			t.Fatalf("应写出通知帧: %s", output.String())
		}
	})

	t.Run("通知写出失败", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		ready := make(chan struct{}, 1)
		output := &sseTestWriter{failAt: 2}
		output.onWrite = func(writes int, _ string) {
			if writes == 1 {
				ready <- struct{}{}
			}
		}
		done := make(chan struct{})
		req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
		go func() {
			defer close(done)
			hub.HandleConnection(output, req, 7)
		}()
		<-ready
		waitSSEClient(t, hub, 7).SendCh <- &types.ChatSSEMessage{Type: "message"}
		<-done
	})

	t.Run("收到服务关闭信号", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		ready := make(chan struct{}, 1)
		output := &sseTestWriter{}
		output.onWrite = func(writes int, _ string) {
			if writes == 1 {
				ready <- struct{}{}
			}
		}
		done := make(chan struct{})
		req := httptest.NewRequest(http.MethodGet, "/sse", nil)
		go func() {
			defer close(done)
			hub.HandleConnection(output, req, 7)
		}()
		<-ready
		waitSSEClient(t, hub, 7).CloseCh <- true
		<-done
		if len(hub.clients) != 0 {
			t.Fatal("关闭后应注销客户端")
		}
	})

	t.Run("客户端断开上下文取消", func(t *testing.T) {
		hub := NewSSEHub(commontestkit.NewTestLogger(t))
		ctx, cancel := context.WithCancel(context.Background())
		ready := make(chan struct{}, 1)
		output := &sseTestWriter{}
		output.onWrite = func(writes int, _ string) {
			if writes == 1 {
				ready <- struct{}{}
			}
		}
		done := make(chan struct{})
		req := httptest.NewRequest(http.MethodGet, "/sse", nil).WithContext(ctx)
		go func() {
			defer close(done)
			hub.HandleConnection(output, req, 7)
		}()
		<-ready
		cancel()
		<-done
	})
}

// TestCloseSSEAuditBranches 覆盖审计关闭入队的空值与默认关闭原因分支
func TestCloseSSEAuditBranches(t *testing.T) {
	closeSSEAudit(context.Background(), nil, true, "conn", nil, time.Now())
	reason := ""
	closeSSEAudit(context.Background(), nil, true, "conn", &reason, time.Now())
	if reason != "" {
		t.Fatalf("缺少 writer 时不应修改关闭原因: %q", reason)
	}

	store := &auditStoreFake{}
	writer := NewAuditWriterWithStore(store, commontestkit.NewTestLogger(t), "unit-test:8082")
	closeReason := "   "
	closeSSEAudit(context.Background(), writer, true, "conn-1", &closeReason, time.Now())
	writer.Close()
	if closeReason != constants.CloseReasonClientDisconnect {
		t.Fatalf("空白关闭原因应回填默认值: %q", closeReason)
	}
	if len(store.events) != 1 || store.events[0].CloseReason != constants.CloseReasonClientDisconnect {
		t.Fatalf("审计关闭记录不正确: %+v", store.events)
	}
}

// uint64Ptr 返回指向指定无符号整数的指针，简化补发游标参数构造
func uint64Ptr(value uint64) *uint64 {
	return &value
}
