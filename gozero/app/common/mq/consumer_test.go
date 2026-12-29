package mq

import (
	"context"
	"errors"
	"strings"
	"testing"

	"app/common/constants"

	rabbitmq "github.com/wagslane/go-rabbitmq"
)

// TestDecideConsumerAction 校验消费回调前后的上下文与结果到 AMQP 动作的映射
func TestDecideConsumerAction(t *testing.T) {
	baseDelivery := func(redelivered bool) rabbitmq.Delivery {
		delivery := rabbitmq.Delivery{}
		delivery.Body = []byte("payload")
		delivery.Redelivered = redelivered
		return delivery
	}

	t.Run("上下文已取消时不调用回调", func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		called := false
		action := decideConsumerAction(ctx, baseDelivery(false), func(context.Context, []byte) (bool, error) {
			called = true
			return false, nil
		})
		if action != rabbitmq.NackRequeue || called {
			t.Fatalf("取消上下文应直接重投且不处理消息: action=%v called=%v", action, called)
		}
	})

	t.Run("回调成功确认消息", func(t *testing.T) {
		var gotBody string
		action := decideConsumerAction(context.Background(), baseDelivery(false), func(_ context.Context, body []byte) (bool, error) {
			gotBody = string(body)
			return false, nil
		})
		if action != rabbitmq.Ack || gotBody != "payload" {
			t.Fatalf("成功回调应 Ack 并传入消息体: action=%v body=%q", action, gotBody)
		}
	})

	t.Run("普通失败按重投处理", func(t *testing.T) {
		action := decideConsumerAction(context.Background(), baseDelivery(false), func(context.Context, []byte) (bool, error) {
			return false, errors.New("处理失败")
		})
		if action != rabbitmq.NackRequeue {
			t.Fatalf("首次处理失败应重投: %v", action)
		}
	})

	t.Run("永久错误要求丢弃与重投临时错误分离", func(t *testing.T) {
		cases := []struct {
			name        string
			discard     bool
			redelivered bool
			want        rabbitmq.Action
		}{
			{name: "回调要求丢弃", discard: true, want: rabbitmq.NackDiscard},
			{name: "重投消息明确要求丢弃仍丢弃", discard: true, redelivered: true, want: rabbitmq.NackDiscard},
			{name: "重投消息临时错误继续重投", discard: false, redelivered: true, want: rabbitmq.NackRequeue},
		}
		for _, test := range cases {
			action := decideConsumerAction(context.Background(), baseDelivery(test.redelivered), func(context.Context, []byte) (bool, error) {
				return test.discard, errors.New("处理失败")
			})
			if action != test.want {
				t.Fatalf("%s 动作不符: got=%v want=%v", test.name, action, test.want)
			}
		}
	})

	t.Run("回调期间服务关闭按重投退出", func(t *testing.T) {
		ctx, cancel := context.WithCancel(context.Background())
		action := decideConsumerAction(ctx, baseDelivery(false), func(context.Context, []byte) (bool, error) {
			cancel()
			return false, nil
		})
		if action != rabbitmq.NackRequeue {
			t.Fatalf("回调期间上下文取消应重投: %v", action)
		}
	})
}

// TestConsumerRunRejectsInvalidConfiguration 校验未初始化消费者或回调为空时返回明确错误
func TestConsumerRunRejectsInvalidConfiguration(t *testing.T) {
	handler := func(context.Context, []byte) (bool, error) { return false, nil }
	cases := []struct {
		name     string
		consumer *Consumer
		handler  func(context.Context, []byte) (bool, error)
	}{
		{name: "nil 消费者", consumer: nil, handler: handler},
		{name: "底层消费者未初始化", consumer: &Consumer{}, handler: handler},
		{name: "回调为空", consumer: &Consumer{}, handler: nil},
	}
	for _, test := range cases {
		t.Run(test.name, func(t *testing.T) {
			err := test.consumer.Run(context.Background(), test.handler)
			if err == nil || !strings.Contains(err.Error(), constants.MQ_CONSUMER_NOT_INITIALIZED_ERROR) {
				t.Fatalf("未初始化消费者应返回错误: %v", err)
			}
		})
	}
}

// TestConsumerCloseIsNilSafe 校验空消费者关闭不 panic
func TestConsumerCloseIsNilSafe(t *testing.T) {
	var consumer *Consumer
	consumer.Close()
	(&Consumer{}).Close()
}
