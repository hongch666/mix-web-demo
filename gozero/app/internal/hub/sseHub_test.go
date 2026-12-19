package hub

import (
	"context"
	"strings"
	"testing"

	"app/common/constants"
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
