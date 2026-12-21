package mq

import (
	"context"
	"fmt"
	"strings"
	"time"

	"app/common/constants"
	commonmq "app/common/mq"
	"app/common/utils"
	"app/internal/config"
	"app/internal/logic/notification"
	"app/internal/svc"
)

// StartNotificationConsumer 启动文章发布通知消费者，连接失败时按固定间隔重试直至服务关闭
func StartNotificationConsumer(sc *svc.ServiceContext) {
	if sc == nil || sc.InfrastructureContext == nil || sc.ModelContext == nil || sc.Context == nil ||
		sc.SpringClient == nil || sc.UserNotificationsModel == nil {
		return
	}
	mqConfig := sc.Config.MQ
	if mqConfig.Host == "" || mqConfig.Port == 0 {
		return
	}
	service := notification.NewNotificationService(
		sc.UserNotificationsModel, sc.SpringClient, sc.RealtimeBus, sc.RealtimeDispatcher, sc.Logger,
	)
	utils.SafeGo(sc.Logger, constants.NOTIFICATION_EVENT_CONSUMER_NAME, func() {
		for {
			if sc.Context.Err() != nil {
				return
			}
			consumer, err := commonmq.NewConsumer(
				buildConsumerRabbitMQURL(mqConfig),
				constants.NOTIFICATION_EVENT_QUEUE,
			)
			if err != nil {
				if sc.Logger != nil {
					sc.Logger.Errorf(constants.RABBITMQ_CONSUMER_RETRY_WARNING, err)
				}
				if !waitConsumerRetry(sc.Context) {
					return
				}
				continue
			}
			if sc.Context.Err() != nil {
				consumer.Close()
				return
			}
			sc.SetNotificationConsumer(consumer)
			runErr := consumer.Run(sc.Context, func(ctx context.Context, body []byte) (bool, error) {
				permanent, err := service.ProcessOutboxEvent(ctx, body)
				if err != nil && sc.Logger != nil {
					sc.Logger.Errorf(constants.NOTIFICATION_EVENT_PROCESS_FAIL, err)
				}
				return permanent, err
			})
			consumer.Close()
			if sc.Context.Err() != nil {
				return
			}
			if runErr != nil && sc.Logger != nil {
				sc.Logger.Errorf(constants.NOTIFICATION_EVENT_CONSUMER_STOPPED, runErr)
			}
			if !waitConsumerRetry(sc.Context) {
				return
			}
		}
	})
}

// waitConsumerRetry 等待下一次消费者启动重试，服务关闭时返回 false
func waitConsumerRetry(ctx context.Context) bool {
	timer := time.NewTimer(constants.RabbitMQConsumerRetryInterval)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-timer.C:
		return true
	}
}

// buildConsumerRabbitMQURL 按 MQ 配置拼接消费者 AMQP 连接地址
func buildConsumerRabbitMQURL(mqConfig config.MQConfig) string {
	vhost := mqConfig.Vhost
	if vhost == "" {
		vhost = "/"
	}
	return fmt.Sprintf("amqp://%s:%s@%s:%d/%s",
		mqConfig.Username, mqConfig.Password, mqConfig.Host, mqConfig.Port, strings.TrimPrefix(vhost, "/"))
}
