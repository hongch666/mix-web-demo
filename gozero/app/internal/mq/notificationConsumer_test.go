package mq

import (
	"context"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/client/springClient"
	"app/internal/config"
	"app/internal/svc"
	"app/model/userNotifications"
)

// TestStartNotificationConsumerIgnoresNilContext 校验上下文缺失时安全跳过消费启动
func TestStartNotificationConsumerIgnoresNilContext(t *testing.T) {
	StartNotificationConsumer(nil)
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

// waitForLogContains 轮询临时日志目录直到出现指定内容，避免依赖固定等待时长
func waitForLogContains(t *testing.T, dir, substr string) {
	t.Helper()
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		found := false
		_ = filepath.WalkDir(dir, func(path string, entry fs.DirEntry, err error) error {
			if err != nil || entry.IsDir() || found {
				return nil
			}
			data, readErr := os.ReadFile(path)
			if readErr == nil && strings.Contains(string(data), substr) {
				found = true
			}
			return nil
		})
		if found {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatalf("日志目录 %s 未出现内容: %s", dir, substr)
}

// TestStartNotificationConsumerGuards 覆盖各类依赖缺失与 MQ 配置缺失时的安全跳过分支
func TestStartNotificationConsumerGuards(t *testing.T) {
	StartNotificationConsumer(nil)
	StartNotificationConsumer(&svc.ServiceContext{})
	StartNotificationConsumer(&svc.ServiceContext{InfrastructureContext: &svc.InfrastructureContext{}})
	StartNotificationConsumer(&svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		ModelContext:          &svc.ModelContext{},
		RuntimeContext:        &svc.RuntimeContext{},
	})
	StartNotificationConsumer(&svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		ModelContext:          &svc.ModelContext{},
		RuntimeContext:        &svc.RuntimeContext{Context: context.Background()},
		ClientContext:         &svc.ClientContext{},
	})
	StartNotificationConsumer(&svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		ModelContext:          &svc.ModelContext{},
		RuntimeContext:        &svc.RuntimeContext{Context: context.Background()},
		HubContext:            &svc.HubContext{},
		ClientContext:         &svc.ClientContext{SpringClient: &springClient.SpringClient{}},
	})

	full := func(cfg config.MQConfig, ctx context.Context) *svc.ServiceContext {
		logger := commontestkit.NewTestLogger(t)
		return &svc.ServiceContext{
			InfrastructureContext: &svc.InfrastructureContext{},
			ModelContext:          &svc.ModelContext{UserNotificationsModel: userNotifications.NewUserNotificationsModel(nil)},
			RuntimeContext:        &svc.RuntimeContext{Context: ctx, Config: config.Config{MQ: cfg}},
			HubContext:            &svc.HubContext{},
			ClientContext:         &svc.ClientContext{SpringClient: &springClient.SpringClient{}},
			LoggerContext:         &svc.LoggerContext{Logger: logger},
		}
	}
	StartNotificationConsumer(full(config.MQConfig{Host: "127.0.0.1", Port: 0}, context.Background()))
	StartNotificationConsumer(full(config.MQConfig{Host: "", Port: 5672}, context.Background()))
}

// TestStartNotificationConsumerRetriesAfterConnectFailure 覆盖消费连接失败记录日志并在上下文取消后退出分支
func TestStartNotificationConsumerRetriesAfterConnectFailure(t *testing.T) {
	logDir := t.TempDir()
	logger, err := utils.NewZeroLogger(logDir)
	if err != nil {
		t.Fatalf("创建日志实例失败: %v", err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	sc := &svc.ServiceContext{
		InfrastructureContext: &svc.InfrastructureContext{},
		ModelContext:          &svc.ModelContext{UserNotificationsModel: userNotifications.NewUserNotificationsModel(nil)},
		RuntimeContext: &svc.RuntimeContext{
			Context: ctx,
			Config: config.Config{MQ: config.MQConfig{
				Username: "user", Password: "pass", Host: "bad\nhost", Port: 5672,
			}},
		},
		HubContext:    &svc.HubContext{},
		ClientContext: &svc.ClientContext{SpringClient: &springClient.SpringClient{}},
		LoggerContext: &svc.LoggerContext{Logger: logger},
	}
	StartNotificationConsumer(sc)
	waitForLogContains(t, logDir, "通知消费者初始化失败")
	cancel()
	if err := logger.Close(); err != nil {
		t.Fatalf("关闭日志实例失败: %v", err)
	}
}
