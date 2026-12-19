package mq

import (
	"testing"

	"app/internal/config"
)

// TestStartArticleNotifyConsumerIgnoresNilContext 校验上下文缺失时安全跳过消费启动
func TestStartArticleNotifyConsumerIgnoresNilContext(t *testing.T) {
	StartArticleNotifyConsumer(nil)
}

// TestBuildConsumerRabbitMQURL 校验 MQ 连接地址拼接对默认 vhost 与自定义 vhost 的处理
func TestBuildConsumerRabbitMQURL(t *testing.T) {
	cases := []struct {
		name string
		cfg  config.MQConfig
		want string
	}{
		{
			name: "默认 vhost",
			cfg:  config.MQConfig{Username: "user", Password: "pass", Host: "127.0.0.1", Port: 5672, Vhost: ""},
			want: "amqp://user:pass@127.0.0.1:5672/",
		},
		{
			name: "自定义 vhost",
			cfg:  config.MQConfig{Username: "user", Password: "pass", Host: "rabbit", Port: 5673, Vhost: "/demo"},
			want: "amqp://user:pass@rabbit:5673/demo",
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if got := buildConsumerRabbitMQURL(tc.cfg); got != tc.want {
				t.Fatalf("MQ 连接地址不正确: 期望 %s，实际 %s", tc.want, got)
			}
		})
	}
}
