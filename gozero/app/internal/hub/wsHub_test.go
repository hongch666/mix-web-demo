package hub

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"app/common/constants"
	"app/common/exceptions"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/types"

	"github.com/gorilla/websocket"
)

// 验证该测试场景的预期行为

func TestHandleReadReceiptUsesConnectedUserWithoutLocalAck(t *testing.T) {
	var receiverID int64
	var senderID int64
	var lastMessageID uint64
	client := &Client{
		UserID: 7,
		Send:   make(chan []byte, 1),
		MarkRead: func(_ context.Context, receiver, sender int64, messageID uint64) error {
			receiverID = receiver
			senderID = sender
			lastMessageID = messageID
			return nil
		},
	}

	err := client.handleReadReceipt(&types.ChatWsMessage{
		Type:      constants.READ_RECEIPT_MESSAGE,
		SenderId:  42,
		MessageId: 123,
	})
	if err != nil {
		t.Fatalf("处理已读回执失败: %v", err)
	}
	if receiverID != 7 || senderID != 42 || lastMessageID != 123 {
		t.Fatalf("已读范围错误: receiver=%d sender=%d message=%d", receiverID, senderID, lastMessageID)
	}

	if len(client.Send) != 0 {
		t.Fatal("已读确认由实时事件广播，连接处理器不应单独回包")
	}
}

// 验证该测试场景的预期行为

func TestHandleReadReceiptRejectsMissingMessageID(t *testing.T) {
	called := false
	client := &Client{
		UserID: 7,
		Send:   make(chan []byte, 1),
		MarkRead: func(context.Context, int64, int64, uint64) error {
			called = true
			return nil
		},
	}

	err := client.handleReadReceipt(&types.ChatWsMessage{
		Type:     constants.READ_RECEIPT_MESSAGE,
		SenderId: 42,
	})
	if err == nil {
		t.Fatal("缺少 message_id 的已读回执应被拒绝")
	}
	if called {
		t.Fatal("无效已读回执不应访问数据库")
	}
}

// 验证该测试场景的预期行为

func TestHandleReadReceiptDoesNotAcknowledgeFailedPersistence(t *testing.T) {
	client := &Client{
		UserID: 7,
		Send:   make(chan []byte, 1),
		MarkRead: func(context.Context, int64, int64, uint64) error {
			return errors.New("database failed")
		},
	}

	err := client.handleReadReceipt(&types.ChatWsMessage{
		Type:      constants.READ_RECEIPT_MESSAGE,
		SenderId:  42,
		MessageId: 123,
	})
	if err == nil || err.Error() != "database failed" {
		t.Fatalf("期望保留持久化错误，实际为 %v", err)
	}
	if len(client.Send) != 0 {
		t.Fatal("持久化失败后不应发送已读确认")
	}
}

func TestHandleWebSocketConnectionUsesInjectedReadMarker(t *testing.T) {
	hub := NewWSHub(nil)
	type readCall struct {
		receiver int64
		sender   int64
		message  uint64
		ctxErr   error
	}
	called := make(chan readCall, 1)
	hub.ConfigureReadMarker(func(ctx context.Context, receiver, sender int64, message uint64) error {
		called <- readCall{receiver, sender, message, ctx.Err()}
		return nil
	})
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
		if err != nil {
			return
		}
		hub.HandleWebSocketConnection(context.Background(), conn, 7)
	}))
	defer server.Close()

	conn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
	if err != nil {
		t.Fatalf("连接测试 WebSocket 失败: %v", err)
	}
	defer conn.Close()
	_ = conn.SetReadDeadline(time.Now().Add(2 * time.Second))
	if err := conn.WriteJSON(types.ChatWsMessage{
		Type: constants.READ_RECEIPT_MESSAGE, SenderId: 42, MessageId: 123,
	}); err != nil {
		t.Fatalf("发送已读回执失败: %v", err)
	}
	select {
	case call := <-called:
		if call.receiver != 7 || call.sender != 42 || call.message != 123 {
			t.Fatalf("已读回调参数错误: %+v", call)
		}
		if call.ctxErr != nil {
			t.Fatalf("WS 请求返回后连接操作不应使用已取消的请求 context: %v", call.ctxErr)
		}
	case <-time.After(time.Second):
		t.Fatal("连接未调用装配的已读操作")
	}
	_ = conn.SetReadDeadline(time.Now().Add(20 * time.Millisecond))
	var ack types.ChatWsMessage
	if err := conn.ReadJSON(&ack); err == nil {
		t.Fatalf("连接不应单独发送已读确认帧: %+v", ack)
	}
}

// 验证该测试场景的预期行为

func TestWSHubKeepsOtherConnectionsWhenOneConnectionLeaves(t *testing.T) {
	resetChatQueueForTest(t)
	hub := &WSHub{}
	first := &Client{ConnectionID: "first", Send: make(chan []byte, 1)}
	second := &Client{ConnectionID: "second", Send: make(chan []byte, 1)}
	hub.JoinQueue(7, first)
	hub.JoinQueue(7, second)

	hub.LeaveQueueIfMatch(context.Background(), 7, first.ConnectionID, first)

	clients := hub.GetUserClients(7)
	if len(clients) != 1 || clients[0] != second {
		t.Fatalf("移除单个连接后剩余连接错误: %+v", clients)
	}
	if !hub.IsUserInQueue(7) {
		t.Fatal("用户仍有连接时应保持在线")
	}
}

// 验证该测试场景的预期行为

func TestWSHubOldConnectionCannotRemoveReplacement(t *testing.T) {
	resetChatQueueForTest(t)
	hub := &WSHub{}
	oldClient := &Client{ConnectionID: "same", Send: make(chan []byte, 1)}
	newClient := &Client{ConnectionID: "same", Send: make(chan []byte, 1)}
	hub.JoinQueue(7, oldClient)
	hub.JoinQueue(7, newClient)

	hub.LeaveQueueIfMatch(context.Background(), 7, oldClient.ConnectionID, oldClient)

	client, ok := hub.GetUserFromQueue(7)
	if !ok || client != newClient {
		t.Fatal("旧连接退出不应移除同标识的新连接")
	}
}

// 验证该测试场景的预期行为

func TestSSEHubTargetsAllConnectionsForUserOnly(t *testing.T) {
	hub := newSSEHubForTest()
	first := make(chan any, 1)
	second := make(chan any, 1)
	other := make(chan any, 1)
	hub.RegisterClient(context.Background(), 7, "first", first, make(chan bool))
	hub.RegisterClient(context.Background(), 7, "second", second, make(chan bool))
	hub.RegisterClient(context.Background(), 8, "other", other, make(chan bool))
	notification := &types.ChatSSEMessage{
		Type:    "message",
		Message: &types.ChatMessageItem{Id: 99},
	}

	hub.SendNotificationToUser(context.Background(), 7, notification)

	if len(first) != 1 || len(second) != 1 {
		t.Fatal("目标用户的所有 SSE 连接都应收到通知")
	}
	if len(other) != 0 {
		t.Fatal("其他用户不应收到通知")
	}
}

func resetChatQueueForTest(t *testing.T) {
	t.Helper()
}

func newSSEHubForTest() *SSEHubManager {
	return &SSEHubManager{clients: make(map[int64]map[string]*SSEClient)}
}

// wsTestContextKey 测试上下文键类型，避免使用内置类型作为键
type wsTestContextKey struct{}

// readWSFrame 从发送通道读取一帧并解码，超时则测试失败
func readWSFrame(t *testing.T, send <-chan []byte) types.ChatWsMessage {
	t.Helper()
	select {
	case payload, ok := <-send:
		if !ok {
			t.Fatal("发送通道已关闭")
		}
		var frame types.ChatWsMessage
		if err := json.Unmarshal(payload, &frame); err != nil {
			t.Fatalf("解码 WS 帧失败: %v", err)
		}
		return frame
	case <-time.After(time.Second):
		t.Fatal("等待 WS 帧超时")
	}
	return types.ChatWsMessage{}
}

// newWebSocketPair 创建一对互联的 WebSocket 连接，返回服务端连接与客户端连接
func newWebSocketPair(t *testing.T) (*websocket.Conn, *websocket.Conn) {
	t.Helper()
	serverConnCh := make(chan *websocket.Conn, 1)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
		if err != nil {
			return
		}
		serverConnCh <- conn
	}))
	t.Cleanup(server.Close)
	clientConn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
	if err != nil {
		t.Fatalf("连接测试 WebSocket 失败: %v", err)
	}
	serverConn := <-serverConnCh
	t.Cleanup(func() {
		_ = serverConn.Close()
		_ = clientConn.Close()
	})
	return serverConn, clientConn
}

// waitUntil 在限定时间内轮询条件，超时则测试失败
func waitUntil(t *testing.T, timeout time.Duration, condition func() bool) {
	t.Helper()
	deadline := time.Now().Add(timeout)
	for time.Now().Before(deadline) {
		if condition() {
			return
		}
		time.Sleep(time.Millisecond)
	}
	t.Fatal("等待条件超时")
}

// TestWSHubQueueOperationsAndNilGuards 覆盖队列读写、连接上限、空队列与空指针保护分支
func TestWSHubQueueOperationsAndNilGuards(t *testing.T) {
	emptyHub := &WSHub{}
	emptyHub.LeaveQueue(1)
	emptyHub.LeaveQueueIfMatch(context.Background(), 1, "c", &Client{})
	if emptyHub.IsUserInQueue(1) {
		t.Fatal("空队列不应存在用户")
	}
	if !emptyHub.CanAcceptConnection(1) {
		t.Fatal("空队列应允许连接")
	}
	if client, ok := emptyHub.GetUserFromQueue(1); ok || client != nil {
		t.Fatal("空队列不应返回用户连接")
	}
	if clients := emptyHub.GetUserClients(1); clients != nil {
		t.Fatal("空队列不应返回连接列表")
	}
	if users := emptyHub.GetAllUsersInQueue(); users != nil {
		t.Fatal("空队列不应返回用户列表")
	}
	if emptyHub.SendMessageToQueue(context.Background(), 1, []byte("x")) {
		t.Fatal("空队列发送应返回 false")
	}

	var nilHub *WSHub
	if !nilHub.CanAcceptConnection(1) {
		t.Fatal("nil Hub 应允许连接")
	}

	hub := NewWSHub(nil)
	if hub.JoinQueue(1, nil) {
		t.Fatal("nil 客户端不应入队")
	}
	client := &Client{}
	if !hub.JoinQueue(7, client) {
		t.Fatal("连接标识为空的客户端应自动生成标识并入队")
	}
	if client.ConnectionID == "" || client.hub != hub {
		t.Fatal("入队应回填连接标识与 Hub 引用")
	}
	if !hub.JoinQueue(7, &Client{ConnectionID: client.ConnectionID}) {
		t.Fatal("相同连接标识应允许替换")
	}
	for index := 0; index < constants.RealtimeMaxConnectionsPerUser; index++ {
		if !hub.JoinQueue(8, &Client{ConnectionID: NewConnectionID("ws")}) {
			t.Fatalf("第 %d 个连接应入队成功", index)
		}
	}
	if hub.JoinQueue(8, &Client{ConnectionID: "overflow"}) {
		t.Fatal("超过连接上限的新连接应被拒绝")
	}
	if !hub.CanAcceptConnection(7) || hub.CanAcceptConnection(8) {
		t.Fatal("连接上限判断不正确")
	}
	if !hub.IsUserInQueue(7) || hub.IsUserInQueue(99) {
		t.Fatal("在线用户判断不正确")
	}
	if found, ok := hub.GetUserFromQueue(7); !ok || found == nil {
		t.Fatal("应获取到在线用户连接")
	}
	if clients := hub.GetUserClients(7); len(clients) != 1 {
		t.Fatalf("应返回用户连接副本，实际 %d", len(clients))
	}
	if users := hub.GetAllUsersInQueue(); len(users) != 2 {
		t.Fatalf("应返回全部在线用户，实际 %v", users)
	}
}

// TestWSHubLeaveQueueBranches 覆盖离开队列的日志回落、关闭原因写入与空队列表
func TestWSHubLeaveQueueBranches(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	hub := NewWSHub(logger)
	client := &Client{
		ConnectionID: "c1", Done: make(chan struct{}), Send: make(chan []byte, 1),
		ZeroLogger: logger, CloseReason: constants.CloseReasonClientDisconnect,
	}
	hub.JoinQueue(7, client)
	hub.LeaveQueue(7)
	if hub.IsUserInQueue(7) {
		t.Fatal("离开队列后用户应下线")
	}
	if client.getCloseReason() != constants.CloseReasonServerLeave {
		t.Fatalf("离开队列应写入服务端离开原因: %s", client.getCloseReason())
	}
	select {
	case <-client.Done:
	default:
		t.Fatal("离开队列应关闭客户端")
	}
	hub.LeaveQueue(99)

	noLoggerHub := NewWSHub(nil)
	noLoggerHub.JoinQueue(7, &Client{ConnectionID: "c2"})
	noLoggerHub.LeaveQueue(7)

	nilQueueHub := &WSHub{}
	nilQueueHub.LeaveQueue(7)
}

// TestWSHubLeaveQueueIfMatchBranches 覆盖连接匹配、非匹配与日志回落分支
func TestWSHubLeaveQueueIfMatchBranches(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	hub := &WSHub{queue: NewChatQueue(), ZeroLogger: logger}
	hub.LeaveQueueIfMatch(context.Background(), 7, "", &Client{})
	hub.LeaveQueueIfMatch(context.Background(), 7, "c", nil)
	hub.LeaveQueueIfMatch(context.Background(), 99, "c", &Client{})

	client := &Client{ConnectionID: "c1", Done: make(chan struct{}), Send: make(chan []byte, 1)}
	hub.queue.clients[7] = map[string]*Client{"c1": client}
	other := &Client{ConnectionID: "c1", Done: make(chan struct{}), Send: make(chan []byte, 1)}
	hub.LeaveQueueIfMatch(context.Background(), 7, "c1", other)
	if hub.queue.clients[7]["c1"] != client {
		t.Fatal("非当前连接不应被移除")
	}
	hub.LeaveQueueIfMatch(context.Background(), 7, "c1", client)
	if len(hub.queue.clients) != 0 {
		t.Fatal("匹配连接应被移除并清理空用户")
	}

	hub.queue.clients[8] = map[string]*Client{"c2": {ConnectionID: "c2", Done: make(chan struct{}), Send: make(chan []byte, 1), ZeroLogger: logger}}
	hub.LeaveQueueIfMatch(context.Background(), 8, "c2", hub.queue.clients[8]["c2"])
	if len(hub.queue.clients) != 0 {
		t.Fatal("带连接日志的连接应被移除")
	}
}

// TestWSHubCloseAllUsesReasonAndClosesClients 覆盖自定义与默认关闭原因分支
func TestWSHubCloseAllUsesReasonAndClosesClients(t *testing.T) {
	hub := NewWSHub(commontestkit.NewTestLogger(t))
	first := &Client{ConnectionID: "c1", Done: make(chan struct{}), Send: make(chan []byte, 1), CloseReason: constants.CloseReasonClientDisconnect}
	second := &Client{ConnectionID: "c2", Done: make(chan struct{}), Send: make(chan []byte, 1), CloseReason: constants.CloseReasonClientDisconnect}
	hub.JoinQueue(7, first)
	hub.JoinQueue(8, second)

	hub.CloseAll("custom_reason")
	if first.getCloseReason() != "custom_reason" || second.getCloseReason() != "custom_reason" {
		t.Fatalf("关闭原因未写入: %s %s", first.getCloseReason(), second.getCloseReason())
	}
	if len(hub.GetAllUsersInQueue()) != 0 {
		t.Fatal("关闭后队列应为空")
	}

	third := &Client{ConnectionID: "c3", Done: make(chan struct{}), Send: make(chan []byte, 1), CloseReason: constants.CloseReasonClientDisconnect}
	hub.JoinQueue(9, third)
	hub.CloseAll("   ")
	if third.getCloseReason() != constants.CloseReasonServerShutdown {
		t.Fatalf("空白关闭原因应回退默认值: %s", third.getCloseReason())
	}
}

// TestWSHubSendMessageToQueueBranches 覆盖无连接、连接为空、发送成功与发送失败移除分支
func TestWSHubSendMessageToQueueBranches(t *testing.T) {
	if (&WSHub{queue: NewChatQueue()}).SendMessageToQueue(context.Background(), 7, []byte("x")) {
		t.Fatal("无客户端时应返回 false")
	}

	serverConn, clientConn := newWebSocketPair(t)
	defer clientConn.Close()
	logger := commontestkit.NewTestLogger(t)
	hub := &WSHub{queue: NewChatQueue(), ZeroLogger: logger}
	skipped := &Client{ConnectionID: "no-conn", Send: make(chan []byte, 1)}
	sender := &Client{ConnectionID: "sender", Conn: serverConn, Send: make(chan []byte, 1), Done: make(chan struct{}), ZeroLogger: logger}
	hub.queue.clients[7] = map[string]*Client{"nil": nil, "skip": skipped, "sender": sender}
	if !hub.SendMessageToQueue(context.Background(), 7, []byte("hello")) {
		t.Fatal("存在可发送连接时应返回 true")
	}
	if len(sender.Send) != 1 {
		t.Fatal("消息应写入发送通道")
	}

	failedConn, failedClientConn := newWebSocketPair(t)
	defer failedClientConn.Close()
	failing := &Client{ConnectionID: "failing", Conn: failedConn, Send: make(chan []byte), Done: make(chan struct{})}
	hub.queue.clients[8] = map[string]*Client{"failing": failing}
	if hub.SendMessageToQueue(context.Background(), 8, []byte("hello")) {
		t.Fatal("发送缓冲已满时应返回 false")
	}
	if hub.IsUserInQueue(8) {
		t.Fatal("发送失败的连接应被移除")
	}

	nilLoggerHub := &WSHub{queue: NewChatQueue()}
	nilLoggerHub.queue.clients[9] = map[string]*Client{"failing": {ConnectionID: "c", Conn: failedConn, Send: make(chan []byte)}}
	if nilLoggerHub.SendMessageToQueue(context.Background(), 9, []byte("x")) {
		t.Fatal("发送失败应返回 false")
	}
}

// TestClientShutdownSafeSendAndReasonBranches 覆盖关闭审计、幂等关闭、安全发送与关闭原因分支
func TestClientShutdownSafeSendAndReasonBranches(t *testing.T) {
	var nilClient *Client
	nilClient.Shutdown(context.Background())

	store := &auditStoreFake{}
	writer := NewAuditWriterWithStore(store, commontestkit.NewTestLogger(t), "unit-test:8082")
	canceled := false
	client := &Client{
		ConnectionID: "c1", Audit: writer, AuditOpen: true, ConnectedAt: time.Now(),
		CloseReason: constants.CloseReasonServerShutdown,
		Done:        make(chan struct{}), Send: make(chan []byte, 1),
		cancel: func() { canceled = true },
	}
	client.Shutdown(context.Background())
	client.Shutdown(context.Background())
	writer.Close()
	if !canceled {
		t.Fatal("关闭应调用取消函数")
	}
	if len(store.events) != 1 || store.events[0].CloseReason != constants.CloseReasonServerShutdown {
		t.Fatalf("关闭审计记录不正确: %+v", store.events)
	}

	empty := &Client{}
	if empty.getCloseReason() != constants.CloseReasonClientDisconnect {
		t.Fatalf("空关闭原因应返回默认值: %s", empty.getCloseReason())
	}
	empty.setCloseReason("custom")
	if empty.CloseReason != "custom" {
		t.Fatalf("空关闭原因应被写入: %s", empty.CloseReason)
	}
	empty.setCloseReason("other")
	if empty.CloseReason != "custom" {
		t.Fatalf("已有明确关闭原因不应被覆盖: %s", empty.CloseReason)
	}
	reset := &Client{CloseReason: constants.CloseReasonClientDisconnect}
	reset.setCloseReason("network_error")
	if reset.CloseReason != "network_error" {
		t.Fatalf("客户端断开原因应可被覆盖: %s", reset.CloseReason)
	}

	background := &Client{}
	if background.context() == nil {
		t.Fatal("缺少 Context 时应回退 Background")
	}
	customCtx := context.WithValue(context.Background(), wsTestContextKey{}, "v")
	withCtx := &Client{Context: customCtx}
	if withCtx.context() != customCtx {
		t.Fatal("应返回连接自身 Context")
	}

	sender := &Client{Send: make(chan []byte, 1)}
	if !sender.SafeSend([]byte("ok")) {
		t.Fatal("缓冲可用时应发送成功")
	}
	blocked := &Client{Send: make(chan []byte)}
	if blocked.SafeSend([]byte("blocked")) {
		t.Fatal("无缓冲且无接收方时应发送失败")
	}
	closed := &Client{Send: make(chan []byte)}
	close(closed.Send)
	if closed.SafeSend([]byte("closed")) {
		t.Fatal("通道已关闭时应安全返回失败")
	}
}

// TestClientSendNackAndFrameBranches 覆盖失败帧与发送队列满时的出队分支
func TestClientSendNackAndFrameBranches(t *testing.T) {
	sender := &Client{Send: make(chan []byte, 4), SendRequests: make(chan *types.ChatWsMessage, 2)}
	sender.sendNack(nil, constants.HttpBadRequest, "bad")
	frame := readWSFrame(t, sender.Send)
	if frame.Type != constants.ChatSendNackFrameType || frame.Code != constants.HttpBadRequest || frame.ClientMsgId != "" {
		t.Fatalf("空请求失败帧不正确: %+v", frame)
	}
	sender.sendNack(&types.ChatWsMessage{ClientMsgId: "client-1"}, constants.HttpTooManyRequests, "full")
	frame = readWSFrame(t, sender.Send)
	if frame.ClientMsgId != "client-1" || frame.Code != constants.HttpTooManyRequests {
		t.Fatalf("失败帧未回填客户端消息 ID: %+v", frame)
	}

	if err := sender.sendFrame(context.Background(), types.ChatWsMessage{Type: "ack", MessageId: 9}); err != nil {
		t.Fatalf("发送帧失败: %v", err)
	}
	frame = readWSFrame(t, sender.Send)
	if frame.Type != "ack" || frame.MessageId != 9 {
		t.Fatalf("发送帧内容不正确: %+v", frame)
	}

	hub := &WSHub{queue: NewChatQueue()}
	failing := &Client{UserID: 7, ConnectionID: "failing", Send: make(chan []byte)}
	hub.queue.clients[7] = map[string]*Client{"failing": failing}
	failing.hub = hub
	if err := failing.sendFrame(context.Background(), types.ChatWsMessage{Type: "ack"}); err == nil {
		t.Fatal("发送队列满时应返回错误")
	}
	if hub.IsUserInQueue(7) {
		t.Fatal("发送队列满的连接应被移除")
	}
	noHub := &Client{Send: make(chan []byte)}
	if err := noHub.sendFrame(context.Background(), types.ChatWsMessage{Type: "ack"}); err == nil {
		t.Fatal("无 Hub 且发送队列满时应返回错误")
	}
}

// TestClientHandleSendRequestBranches 覆盖发送请求校验、入队与队列满拒绝分支
func TestClientHandleSendRequestBranches(t *testing.T) {
	invalidCases := []struct {
		name    string
		message *types.ChatWsMessage
	}{
		{name: "空消息", message: nil},
		{name: "接收者为空", message: &types.ChatWsMessage{Content: "hi", ClientMsgId: "c1"}},
		{name: "内容空白", message: &types.ChatWsMessage{ReceiverId: 2, Content: "  ", ClientMsgId: "c1"}},
		{name: "缺少幂等键", message: &types.ChatWsMessage{ReceiverId: 2, Content: "hi"}},
		{name: "幂等键过长", message: &types.ChatWsMessage{ReceiverId: 2, Content: "hi", ClientMsgId: strings.Repeat("a", constants.ClientMessageIDMaxLength+1)}},
		{name: "内容过长", message: &types.ChatWsMessage{ReceiverId: 2, Content: strings.Repeat("字", constants.WebSocketMessageMaxRunes+1), ClientMsgId: "c1"}},
	}
	for _, c := range invalidCases {
		t.Run(c.name, func(t *testing.T) {
			client := &Client{Send: make(chan []byte, 1), SendRequests: make(chan *types.ChatWsMessage, 1)}
			client.handleSendRequest(c.message)
			frame := readWSFrame(t, client.Send)
			if frame.Type != constants.ChatSendNackFrameType || frame.Code != constants.HttpBadRequest {
				t.Fatalf("非法请求应返回 400 失败帧: %+v", frame)
			}
			if len(client.SendRequests) != 0 {
				t.Fatal("非法请求不应入队")
			}
		})
	}

	client := &Client{Send: make(chan []byte, 1), SendRequests: make(chan *types.ChatWsMessage, 1)}
	valid := &types.ChatWsMessage{ReceiverId: 2, Content: " hi ", ClientMsgId: "c1"}
	client.handleSendRequest(valid)
	if len(client.SendRequests) != 1 || len(client.Send) != 0 {
		t.Fatal("合法请求应入队且不发送失败帧")
	}

	full := &Client{Send: make(chan []byte, 1), SendRequests: make(chan *types.ChatWsMessage)}
	full.handleSendRequest(valid)
	frame := readWSFrame(t, full.Send)
	if frame.Code != constants.HttpTooManyRequests || frame.ClientMsgId != "c1" {
		t.Fatalf("发送队列满应返回 429 失败帧: %+v", frame)
	}
}

// TestClientHandleSyncBranches 覆盖补发服务缺失、查询失败、推送成功与推送失败分支
func TestClientHandleSyncBranches(t *testing.T) {
	client := &Client{}
	if err := client.handleSync(context.Background(), 0, 0); err == nil {
		t.Fatal("缺少补发服务应返回错误")
	}
	client.SyncMessages = func(context.Context, int64, uint64, uint64) ([]types.ChatWsMessage, error) {
		return nil, errors.New("sync failed")
	}
	if err := client.handleSync(context.Background(), 0, 0); err == nil {
		t.Fatal("补发服务失败应返回错误")
	}

	client.SyncMessages = func(context.Context, int64, uint64, uint64) ([]types.ChatWsMessage, error) {
		return []types.ChatWsMessage{{Type: "replayed", Content: "history"}}, nil
	}
	client.Send = make(chan []byte, 1)
	if err := client.handleSync(context.Background(), 0, 0); err != nil {
		t.Fatalf("补发推送失败: %v", err)
	}
	frame := readWSFrame(t, client.Send)
	if frame.Type != "replayed" || frame.Content != "history" {
		t.Fatalf("补发帧内容不正确: %+v", frame)
	}

	full := &Client{
		Send: make(chan []byte),
		SyncMessages: func(context.Context, int64, uint64, uint64) ([]types.ChatWsMessage, error) {
			return []types.ChatWsMessage{{Type: "replayed"}}, nil
		},
	}
	if err := full.handleSync(context.Background(), 0, 0); err == nil {
		t.Fatal("发送队列满时补发应返回错误")
	}
}

// TestClientSendWorkerProcessesRequests 覆盖发送工作器的空请求、服务缺失、业务错误与成功确认分支
func TestClientSendWorkerProcessesRequests(t *testing.T) {
	client := &Client{
		Context:      context.Background(),
		UserID:       7,
		Send:         make(chan []byte, 8),
		SendRequests: make(chan *types.ChatWsMessage, 8),
		Done:         make(chan struct{}),
	}
	go client.SendWorker()

	client.SendRequests <- nil
	frame := readWSFrame(t, client.Send)
	if frame.Code != constants.HttpInternalServerError {
		t.Fatalf("空请求应返回 500 失败帧: %+v", frame)
	}

	client.SendRequests <- &types.ChatWsMessage{ClientMsgId: "c1", ReceiverId: 2, Content: "hi"}
	frame = readWSFrame(t, client.Send)
	if frame.Code != constants.HttpInternalServerError || frame.ClientMsgId != "c1" {
		t.Fatalf("缺少发送服务应返回 500 失败帧: %+v", frame)
	}

	client.SendMessage = func(context.Context, int64, int64, string, string) (uint64, uint64, string, error) {
		return 0, 0, "", exceptions.NewBusinessErrorSame(constants.HttpBadRequest, "bad")
	}
	client.SendRequests <- &types.ChatWsMessage{ClientMsgId: "c2", ReceiverId: 2, Content: "hi"}
	frame = readWSFrame(t, client.Send)
	if frame.Code != constants.HttpBadRequest || frame.Msg == "" {
		t.Fatalf("业务错误应透传业务码: %+v", frame)
	}

	client.SendMessage = func(context.Context, int64, int64, string, string) (uint64, uint64, string, error) {
		return 0, 0, "", errors.New("plain failed")
	}
	client.SendRequests <- &types.ChatWsMessage{ClientMsgId: "c3", ReceiverId: 2, Content: "hi"}
	frame = readWSFrame(t, client.Send)
	if frame.Code != constants.HttpInternalServerError || frame.Msg != "plain failed" {
		t.Fatalf("普通错误应返回 500: %+v", frame)
	}

	client.SendMessage = func(context.Context, int64, int64, string, string) (uint64, uint64, string, error) {
		return 11, 22, "2026-12-23 10:00:00", nil
	}
	client.SendRequests <- &types.ChatWsMessage{ClientMsgId: "c4", ReceiverId: 2, Content: " hi "}
	frame = readWSFrame(t, client.Send)
	if frame.Type != constants.ChatSendAckFrameType || frame.ClientMsgId != "c4" ||
		frame.MessageId != 11 || frame.ReceiverSeq != 22 || frame.Timestamp != "2026-12-23 10:00:00" {
		t.Fatalf("发送成功帧不正确: %+v", frame)
	}
	close(client.Done)
}

// TestClientHandleReadReceiptValidationBranches 覆盖已读回执参数非法与缺少回调分支
func TestClientHandleReadReceiptValidationBranches(t *testing.T) {
	client := &Client{Send: make(chan []byte, 1)}
	if err := client.handleReadReceipt(nil); err == nil {
		t.Fatal("空回执应返回错误")
	}
	if err := client.handleReadReceipt(&types.ChatWsMessage{SenderId: 0, MessageId: 1}); err == nil {
		t.Fatal("发送者为空应返回错误")
	}
	if err := client.handleReadReceipt(&types.ChatWsMessage{SenderId: 1, MessageId: 1}); err == nil {
		t.Fatal("缺少已读回调应返回错误")
	}
}

// TestClientReadPumpHandlesFramesAndExitBranches 直接驱动读循环覆盖心跳应答、已读、发送、补发与断开分支
func TestClientReadPumpHandlesFramesAndExitBranches(t *testing.T) {
	serverConn, clientConn := newWebSocketPair(t)
	receiptCh := make(chan uint64, 1)
	client := &Client{
		Context:      context.Background(),
		UserID:       7,
		ConnectionID: "c1",
		Conn:         serverConn,
		Send:         make(chan []byte, 4),
		SendRequests: make(chan *types.ChatWsMessage, 4),
		MarkRead: func(_ context.Context, _ int64, _ int64, messageID uint64) error {
			receiptCh <- messageID
			return nil
		},
		SyncMessages: func(context.Context, int64, uint64, uint64) ([]types.ChatWsMessage, error) {
			return []types.ChatWsMessage{{Type: "replayed"}}, nil
		},
	}
	done := make(chan struct{})
	go func() {
		defer close(done)
		client.ReadPump()
	}()

	if err := clientConn.WriteMessage(websocket.TextMessage, []byte("not-json")); err != nil {
		t.Fatalf("写入非法消息失败: %v", err)
	}
	if err := clientConn.WriteJSON(types.ChatWsMessage{Type: constants.HEARTBEAT_MESSAGE}); err != nil {
		t.Fatalf("写入心跳失败: %v", err)
	}
	pong := readWSFrame(t, client.Send)
	if pong.Type != constants.HEARTBEAT_RESPONSE {
		t.Fatalf("心跳应答不正确: %+v", pong)
	}
	if err := clientConn.WriteJSON(types.ChatWsMessage{Type: constants.READ_RECEIPT_MESSAGE, SenderId: 2, MessageId: 88}); err != nil {
		t.Fatalf("写入已读回执失败: %v", err)
	}
	select {
	case messageID := <-receiptCh:
		if messageID != 88 {
			t.Fatalf("已读消息 ID 不正确: %d", messageID)
		}
	case <-time.After(time.Second):
		t.Fatal("未触发已读回调")
	}
	if err := clientConn.WriteJSON(types.ChatWsMessage{Type: constants.ChatSendFrameType, ReceiverId: 2, Content: "hi", ClientMsgId: "c1"}); err != nil {
		t.Fatalf("写入发送帧失败: %v", err)
	}
	select {
	case request := <-client.SendRequests:
		if request == nil || request.ClientMsgId != "c1" {
			t.Fatalf("发送请求内容不正确: %+v", request)
		}
	case <-time.After(time.Second):
		t.Fatal("未收到发送请求")
	}
	_ = clientConn.Close()
	select {
	case <-done:
	case <-time.After(time.Second):
		t.Fatal("连接断开后读循环应退出")
	}
}

// TestClientWritePumpWritesAndHandlesErrors 覆盖写循环写出成功、通道关闭与写出失败分支
func TestClientWritePumpWritesAndHandlesErrors(t *testing.T) {
	t.Run("写出消息后连接关闭退出", func(t *testing.T) {
		serverConn, clientConn := newWebSocketPair(t)
		client := &Client{Context: context.Background(), Conn: serverConn, Send: make(chan []byte, 1), Done: make(chan struct{})}
		done := make(chan struct{})
		go func() {
			defer close(done)
			client.WritePump()
		}()
		client.Send <- []byte("payload")
		_, payload, err := clientConn.ReadMessage()
		if err != nil || string(payload) != "payload" {
			t.Fatalf("读取写出消息失败: payload=%s err=%v", payload, err)
		}
		_ = clientConn.Close()
		_ = serverConn.Close()
		client.Send <- []byte("after-close")
		select {
		case <-done:
		case <-time.After(time.Second):
			t.Fatal("连接关闭后写循环应退出")
		}
		if client.getCloseReason() != constants.CloseReasonServerWriteError {
			t.Fatalf("写出失败应记录服务端写错误原因: %s", client.getCloseReason())
		}
	})

	t.Run("对端关闭后写出失败退出", func(t *testing.T) {
		serverConn, clientConn := newWebSocketPair(t)
		client := &Client{Context: context.Background(), Conn: serverConn, Send: make(chan []byte, 1), Done: make(chan struct{})}
		_ = clientConn.Close()
		_ = serverConn.Close()
		client.Send <- []byte("after-close")
		done := make(chan struct{})
		go func() {
			defer close(done)
			client.WritePump()
		}()
		select {
		case <-done:
		case <-time.After(time.Second):
			t.Fatal("写出失败后写循环应退出")
		}
	})
}

// TestHandleWebSocketConnectionBranches 覆盖连接初始化、补发、消息发送与队列拒绝分支
func TestHandleWebSocketConnectionBranches(t *testing.T) {
	t.Run("初始化失败时清理连接", func(t *testing.T) {
		hub := NewWSHub(commontestkit.NewTestLogger(t))
		hub.ConfigureInitialState(func(context.Context, int64) (types.ChatWsMessage, error) {
			return types.ChatWsMessage{}, errors.New("init failed")
		})
		handlerDone := make(chan struct{})
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			defer close(handlerDone)
			conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
			if err != nil {
				return
			}
			hub.HandleWebSocketConnection(context.Background(), conn, 7)
		}))
		defer server.Close()
		conn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
		if err != nil {
			t.Fatalf("连接测试 WebSocket 失败: %v", err)
		}
		defer conn.Close()
		select {
		case <-handlerDone:
		case <-time.After(time.Second):
			t.Fatal("初始化失败的连接处理未在预期时间内结束")
		}
	})

	t.Run("首帧与补发帧写出成功", func(t *testing.T) {
		dir := t.TempDir()
		logger, loggerErr := utils.NewZeroLogger(dir)
		if loggerErr != nil {
			t.Fatalf("创建测试日志器失败: %v", loggerErr)
		}
		t.Cleanup(func() { _ = logger.Close() })
		hub := NewWSHub(logger)
		hub.ConfigureInitialState(func(context.Context, int64) (types.ChatWsMessage, error) {
			return types.ChatWsMessage{UnreadCounts: map[int64]int64{2: 3}}, nil
		})
		hub.ConfigureSynchronizer(func(context.Context, int64, uint64, uint64) ([]types.ChatWsMessage, error) {
			return []types.ChatWsMessage{{Type: "replayed", Content: "history", Replayed: true}}, nil
		})
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
			if err != nil {
				return
			}
			hub.HandleWebSocketConnection(context.Background(), conn, 7, WebSocketConnectionOptions{
				LastMessageSeq: uint64Ptr(1), LastNotificationSeq: uint64Ptr(2),
			})
		}))
		defer server.Close()
		conn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
		if err != nil {
			t.Fatalf("连接测试 WebSocket 失败: %v", err)
		}
		defer conn.Close()
		_ = conn.SetReadDeadline(time.Now().Add(2 * time.Second))
		var initial types.ChatWsMessage
		if err := conn.ReadJSON(&initial); err != nil {
			t.Fatalf("读取首帧失败: %v", err)
		}
		if initial.Type != constants.RealtimeConnectedFrameType || initial.UnreadCounts[2] != 3 {
			t.Fatalf("首帧内容不正确: %+v", initial)
		}
		var replayed types.ChatWsMessage
		if err := conn.ReadJSON(&replayed); err != nil {
			t.Fatalf("读取补发帧失败: %v", err)
		}
		if replayed.Type != "replayed" || !replayed.Replayed {
			t.Fatalf("补发帧内容不正确: %+v", replayed)
		}
		_ = conn.Close()
		waitUntil(t, time.Second, func() bool {
			files, _ := filepath.Glob(filepath.Join(dir, "*.log"))
			if len(files) == 0 {
				return false
			}
			data, readErr := os.ReadFile(files[0])
			return readErr == nil && strings.Contains(string(data), constants.USER_LEFT_QUEUE_MESSAGE)
		})
	})

	t.Run("超过连接上限拒绝新连接", func(t *testing.T) {
		hub := NewWSHub(commontestkit.NewTestLogger(t))
		for index := 0; index < constants.RealtimeMaxConnectionsPerUser; index++ {
			hub.JoinQueue(7, &Client{ConnectionID: NewConnectionID("ws"), Done: make(chan struct{}), Send: make(chan []byte, 1)})
		}
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
			if err != nil {
				return
			}
			hub.HandleWebSocketConnection(context.Background(), conn, 7)
		}))
		defer server.Close()
		conn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
		if err != nil {
			t.Fatalf("连接测试 WebSocket 失败: %v", err)
		}
		defer conn.Close()
		_ = conn.SetReadDeadline(time.Now().Add(2 * time.Second))
		if _, _, err := conn.ReadMessage(); err == nil {
			t.Fatal("超过连接上限时连接应被关闭")
		}
	})
}

// TestWSHubApplyAuditOnConnectAndClose 校验连接审计在建立与关闭时写入存储
func TestWSHubApplyAuditOnConnectAndClose(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	store := &auditStoreFake{}
	writer := NewAuditWriterWithStore(store, logger, "unit-test:8082")
	hub := NewWSHub(logger)
	hub.ConfigureAudit(writer)
	hub.ConfigureInitialState(func(context.Context, int64) (types.ChatWsMessage, error) {
		return types.ChatWsMessage{}, nil
	})
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		conn, err := (&websocket.Upgrader{}).Upgrade(w, r, nil)
		if err != nil {
			return
		}
		hub.HandleWebSocketConnection(context.Background(), conn, 7, WebSocketConnectionOptions{
			RemoteAddr: "127.0.0.1:1234", UserAgent: "agent",
		})
	}))
	defer server.Close()
	conn, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(server.URL, "http"), nil)
	if err != nil {
		t.Fatalf("连接测试 WebSocket 失败: %v", err)
	}
	_ = conn.SetReadDeadline(time.Now().Add(2 * time.Second))
	var frame types.ChatWsMessage
	if err := conn.ReadJSON(&frame); err != nil {
		t.Fatalf("读取首帧失败: %v", err)
	}
	_ = conn.Close()
	waitUntil(t, time.Second, func() bool { return !hub.IsUserInQueue(7) })
	writer.Close()
	if len(store.events) < 2 {
		t.Fatalf("连接建立与关闭应写入审计记录，实际 %d 条", len(store.events))
	}
}

// TestClientDispatchAsyncTaskLimitsConcurrency 校验单连接异步任务受并发上限约束，超出时丢弃而不堆积协程
func TestClientDispatchAsyncTaskLimitsConcurrency(t *testing.T) {
	client := &Client{ZeroLogger: commontestkit.NewTestLogger(t)}
	started := make(chan struct{}, constants.WebSocketAsyncTaskLimit+2)
	release := make(chan struct{})
	var active, maxActive atomic.Int32

	for i := 0; i < constants.WebSocketAsyncTaskLimit+3; i++ {
		client.dispatchAsyncTask("websocket_test", func() {
			current := active.Add(1)
			for {
				peak := maxActive.Load()
				if current <= peak || maxActive.CompareAndSwap(peak, current) {
					break
				}
			}
			started <- struct{}{}
			<-release
			active.Add(-1)
		})
	}

	for i := 0; i < constants.WebSocketAsyncTaskLimit; i++ {
		select {
		case <-started:
		case <-time.After(time.Second):
			close(release)
			t.Fatalf("异步任务启动数不足，期望 %d", constants.WebSocketAsyncTaskLimit)
		}
	}
	select {
	case <-started:
		close(release)
		t.Fatal("超出单连接并发上限的任务应被丢弃")
	default:
	}

	close(release)
	waitUntil(t, time.Second, func() bool { return active.Load() == 0 })
	if maxActive.Load() > constants.WebSocketAsyncTaskLimit {
		t.Fatalf("并发峰值 %d 超过单连接上限 %d", maxActive.Load(), constants.WebSocketAsyncTaskLimit)
	}
}

// TestClientSyncSlotsIsolatedFromReadReceipts 校验补发占满独立同步槽位时不影响已读回执，且 panic 后槽位正常释放
func TestClientSyncSlotsIsolatedFromReadReceipts(t *testing.T) {
	client := &Client{ZeroLogger: commontestkit.NewTestLogger(t)}
	releaseSync := make(chan struct{})
	startedSync := make(chan struct{}, constants.WebSocketSyncTaskLimit)
	for i := 0; i < constants.WebSocketSyncTaskLimit; i++ {
		client.dispatchSyncTask("websocket_sync", func() {
			startedSync <- struct{}{}
			<-releaseSync
		})
	}
	for i := 0; i < constants.WebSocketSyncTaskLimit; i++ {
		select {
		case <-startedSync:
		case <-time.After(time.Second):
			t.Fatal("同步槽位任务未启动")
		}
	}

	overflowDropped := make(chan struct{})
	client.dispatchSyncTask("websocket_sync_overflow", func() { close(overflowDropped) })

	readReceiptDone := make(chan struct{})
	client.dispatchAsyncTask("websocket_read_receipt", func() { close(readReceiptDone) })
	select {
	case <-readReceiptDone:
	case <-time.After(time.Second):
		close(releaseSync)
		t.Fatal("补发占满同步槽位时已读回执也被阻塞")
	}
	select {
	case <-overflowDropped:
		close(releaseSync)
		t.Fatal("超出独立同步槽位的补发任务应被丢弃")
	case <-time.After(30 * time.Millisecond):
	}
	close(releaseSync)

	// 验证补发槽位在任务 panic 后释放
	client.dispatchSyncTask("websocket_sync_panic", func() { panic("sync boom") })
	deadline := time.Now().Add(2 * time.Second)
	for len(client.syncSlots) > 0 && time.Now().Before(deadline) {
		time.Sleep(time.Millisecond)
	}
	if len(client.syncSlots) != 0 {
		t.Fatal("补发任务 panic 后槽位未释放")
	}
	recoveredRun := make(chan struct{})
	client.dispatchSyncTask("websocket_sync_after_panic", func() { close(recoveredRun) })
	select {
	case <-recoveredRun:
	case <-time.After(time.Second):
		t.Fatal("panic 后释放槽位的补发任务未执行")
	}
}

// TestWSHubLeaveAndShutdownOutsideQueueLock 校验审计队列满导致 Shutdown 阻塞时队列锁仍可获取
func TestWSHubLeaveAndShutdownOutsideQueueLock(t *testing.T) {
	writer := &AuditWriter{store: &auditStoreFake{}, queue: make(chan AuditEvent, 1), logger: commontestkit.NewTestLogger(t)}
	writer.queue <- AuditEvent{ConnectionID: "prefill"}
	hub := NewWSHub(commontestkit.NewTestLogger(t))
	client := &Client{
		UserID: 7, ConnectionID: "conn-1", ConnectedAt: time.Now(),
		Audit: writer, AuditOpen: true, Send: make(chan []byte, 1), Done: make(chan struct{}),
	}
	if !hub.JoinQueue(7, client) {
		t.Fatal("加入队列失败")
	}

	leaveDone := make(chan struct{})
	go func() {
		hub.LeaveQueue(7)
		close(leaveDone)
	}()

	// LeaveQueue 在 Shutdown 审计入队处阻塞约 100ms，期间应能随时获取 queue.mu
	lockAcquired := false
	deadline := time.Now().Add(50 * time.Millisecond)
	for !lockAcquired && time.Now().Before(deadline) {
		if hub.queue.mu.TryLock() {
			hub.queue.mu.Unlock()
			lockAcquired = true
		}
	}
	if !lockAcquired {
		<-leaveDone
		t.Fatal("LeaveQueue 在 Shutdown 期间一直持有 queue.mu，阻塞连接管理")
	}
	select {
	case <-leaveDone:
	case <-time.After(time.Second):
		t.Fatal("LeaveQueue 未正常完成")
	}
	if hub.IsUserInQueue(7) {
		t.Fatal("LeaveQueue 后用户不应仍在队列")
	}
}
