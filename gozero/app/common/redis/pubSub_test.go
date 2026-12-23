package redis

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"testing"
	"time"

	commontestkit "app/common/testkit"

	goredis "github.com/redis/go-redis/v9"
)

// 未初始化的消息总线发布时必须返回错误，避免调用方误以为广播成功
func TestPubSubPublishRejectsUninitializedInstance(t *testing.T) {
	if err := (*PubSub)(nil).Publish(context.Background(), []byte("x")); err == nil {
		t.Fatal("nil 消息总线应返回未初始化错误")
	}
	if err := NewPubSub(nil, nil, "").Publish(context.Background(), []byte("x")); err == nil {
		t.Fatal("缺少客户端或频道时应返回未初始化错误")
	}
}

// 订阅入口对非法入参必须静默忽略，不产生协程
func TestPubSubStartIgnoresInvalidInputs(t *testing.T) {
	var nilPubSub *PubSub
	nilPubSub.Start(context.Background(), func([]byte) {})
	NewPubSub(nil, nil, "channel").Start(context.Background(), nil)
}

// Close 必须幂等，重复调用不应 panic
func TestPubSubCloseIsIdempotent(t *testing.T) {
	pubSub := NewPubSub(goredis.NewClient(&goredis.Options{Addr: "127.0.0.1:1"}), nil, "channel")
	pubSub.Close()
	pubSub.Close()
	if !pubSub.isClosed() {
		t.Fatal("Close 后应标记为已关闭")
	}
}

// respSubscribeFrame 构造订阅确认帧
func respSubscribeFrame(channel string) []byte {
	return []byte(fmt.Sprintf("*3\r\n$9\r\nsubscribe\r\n$%d\r\n%s\r\n:1\r\n", len(channel), channel))
}

// respMessageFrame 构造订阅消息推送帧
func respMessageFrame(channel, payload string) []byte {
	return []byte(fmt.Sprintf("*3\r\n$7\r\nmessage\r\n$%d\r\n%s\r\n$%d\r\n%s\r\n", len(channel), channel, len(payload), payload))
}

// TestPubSubPublishSuccessAndError 覆盖真实协议发布成功、错误透传与命令参数
func TestPubSubPublishSuccessAndError(t *testing.T) {
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		if strings.ToLower(args[0]) == "publish" {
			return commontestkit.RESPInt(2)
		}
		return commontestkit.RESPError("ERR unsupported")
	})
	client := commontestkit.NewRESPClient(t, server.Addr)
	pubSub := NewPubSub(client, commontestkit.NewTestLogger(t), "channel")
	if err := pubSub.Publish(context.Background(), []byte("hello")); err != nil {
		t.Fatalf("发布消息失败: %v", err)
	}
	var publishCommand []string
	for _, command := range server.Commands() {
		if strings.ToLower(command[0]) == "publish" {
			publishCommand = command
		}
	}
	if len(publishCommand) != 3 || publishCommand[1] != "channel" || publishCommand[2] != "hello" {
		t.Fatalf("发布命令参数不正确: %v", server.Commands())
	}

	errorServer := commontestkit.NewRESPServer(t, func([]string) []byte {
		return commontestkit.RESPError("ERR publish failed")
	})
	errorClient := commontestkit.NewRESPClient(t, errorServer.Addr)
	if err := NewPubSub(errorClient, nil, "channel").Publish(context.Background(), []byte("x")); err == nil {
		t.Fatal("发布失败应返回错误")
	}
}

// TestPubSubRunReceivesMessageAndStopsOnClose 覆盖订阅成功、消息分发与关闭后停止重试分支
func TestPubSubRunReceivesMessageAndStopsOnClose(t *testing.T) {
	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		if strings.ToLower(args[0]) == "subscribe" {
			response := respSubscribeFrame("channel")
			return append(response, respMessageFrame("channel", "hello")...)
		}
		return commontestkit.RESPError("ERR unsupported")
	})
	client := commontestkit.NewRESPClient(t, server.Addr)
	logger := commontestkit.NewTestLogger(t)
	pubSub := NewPubSub(client, logger, "channel")
	received := make(chan string, 1)
	pubSub.Start(context.Background(), func(payload []byte) {
		received <- string(payload)
	})
	select {
	case payload := <-received:
		if payload != "hello" {
			t.Fatalf("收到的消息不正确: %q", payload)
		}
	case <-time.After(time.Second):
		t.Fatal("未收到订阅消息")
	}
	pubSub.Close()
}

// TestPubSubRunHandlesSubscribeErrorBranches 覆盖订阅失败后上下文取消与重试等待取消分支
func TestPubSubRunHandlesSubscribeErrorBranches(t *testing.T) {
	t.Run("订阅失败且上下文已取消", func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		server := commontestkit.NewRESPServer(t, func([]string) []byte {
			cancel()
			return commontestkit.RESPError("ERR subscribe failed")
		})
		client := commontestkit.NewRESPClient(t, server.Addr)
		NewPubSub(client, nil, "channel").Start(ctx, func([]byte) {})
		deadline := time.Now().Add(time.Second)
		for len(server.Commands()) == 0 && time.Now().Before(deadline) {
			time.Sleep(time.Millisecond)
		}
		if len(server.Commands()) == 0 {
			t.Fatal("应发起订阅命令")
		}
	})

	t.Run("订阅失败后记录错误并等待重试", func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		defer cancel()
		attempted := make(chan struct{}, 1)
		server := commontestkit.NewRESPServer(t, func([]string) []byte {
			select {
			case attempted <- struct{}{}:
			default:
			}
			return commontestkit.RESPError("ERR subscribe failed")
		})
		client := commontestkit.NewRESPClient(t, server.Addr)
		NewPubSub(client, commontestkit.NewTestLogger(t), "channel").Start(ctx, func([]byte) {})
		select {
		case <-attempted:
		case <-time.After(time.Second):
			t.Fatal("未发起订阅")
		}
		cancel()
	})
}

// TestPubSubCloseAndHelperBranches 覆盖关闭幂等、已关闭时丢弃新订阅与订阅清理匹配分支
func TestPubSubCloseAndHelperBranches(t *testing.T) {
	var nilPubSub *PubSub
	nilPubSub.Close()

	server := commontestkit.NewRESPServer(t, func(args []string) []byte {
		if strings.ToLower(args[0]) == "subscribe" {
			return respSubscribeFrame("channel")
		}
		return commontestkit.RESPError("ERR unsupported")
	})
	client := commontestkit.NewRESPClient(t, server.Addr)
	ctx := context.Background()
	first := client.Subscribe(ctx, "channel")
	if _, err := first.Receive(ctx); err != nil {
		t.Fatalf("首个订阅确认失败: %v", err)
	}
	second := client.Subscribe(ctx, "channel")
	if _, err := second.Receive(ctx); err != nil {
		t.Fatalf("第二个订阅确认失败: %v", err)
	}

	pubSub := NewPubSub(client, nil, "channel")
	pubSub.setPubSub(first)
	if pubSub.pubsub != first {
		t.Fatal("未关闭时 setPubSub 应保存订阅引用")
	}
	pubSub.closeCurrentPubSub(second)
	if pubSub.pubsub != first {
		t.Fatal("关闭非当前订阅不应清空当前引用")
	}
	pubSub.closeCurrentPubSub(first)
	if pubSub.pubsub != nil {
		t.Fatal("关闭当前订阅后应清空引用")
	}

	pubSub.Close()
	rejected := client.Subscribe(ctx, "channel")
	if _, err := rejected.Receive(ctx); err != nil {
		t.Fatalf("关闭前建立订阅失败: %v", err)
	}
	pubSub.setPubSub(rejected)
	pubSub.logError(errors.New("ignored error"))
	logged := NewPubSub(client, commontestkit.NewTestLogger(t), "channel")
	logged.logError(errors.New("logged error"))

	canceledCtx, cancel := context.WithCancel(context.Background())
	cancel()
	if waitForRetry(canceledCtx) {
		t.Fatal("上下文取消时不应继续重试")
	}

	NewPubSub(client, nil, "channel").Start(canceledCtx, func([]byte) {})
}
