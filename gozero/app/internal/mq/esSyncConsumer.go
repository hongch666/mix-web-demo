package mq

import (
	"context"
	"encoding/json"
	"errors"

	"app/common/constants"
	commonmq "app/common/mq"
	"app/common/utils"
	"app/internal/svc"
	"app/internal/task/logic"
)

// syncArticleESChangesFunc ES 同步业务实现，抽为变量便于单元测试注入替身
var syncArticleESChangesFunc = logic.SyncArticleESChanges

// StartESSyncConsumer 启动 ES 增量同步消费者，连接失败时按固定间隔重试直至服务关闭
func StartESSyncConsumer(sc *svc.ServiceContext) {
	if sc == nil || sc.InfrastructureContext == nil || sc.Context == nil || sc.Config.MQ.Host == "" || sc.Config.MQ.Port == 0 {
		return
	}
	mqConfig := sc.Config.MQ
	utils.SafeGo(sc.Logger, constants.ES_SYNC_CONSUMER_NAME, func() {
		for {
			if sc.Context.Err() != nil {
				return
			}
			consumer, err := commonmq.NewConsumer(
				buildConsumerRabbitMQURL(mqConfig),
				constants.ES_SYNC_QUEUE,
				constants.SYNC_DLX,
				constants.ES_SYNC_DLQ,
				constants.ES_SYNC_DLQ_ROUTING_KEY,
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
			sc.SetESSyncConsumer(consumer)
			runErr := consumer.Run(sc.Context, func(ctx context.Context, body []byte) (bool, error) {
				discard, handleErr := handleESSyncMessage(ctx, sc, body)
				if handleErr != nil && sc.Logger != nil {
					if discard {
						sc.Logger.Errorf(constants.ES_SYNC_MESSAGE_PARSE_FAIL, handleErr)
					} else {
						sc.Logger.Errorf(constants.ES_SYNC_EVENT_PROCESS_FAIL, handleErr)
					}
				}
				return discard, handleErr
			})
			consumer.Close()
			if sc.Context.Err() != nil {
				return
			}
			if runErr != nil && sc.Logger != nil {
				sc.Logger.Errorf(constants.ES_SYNC_CONSUMER_STOPPED, runErr)
			}
			if !waitConsumerRetry(sc.Context) {
				return
			}
		}
	})
}

// parseESSyncEvent 反序列化 ES 同步事件消息
func parseESSyncEvent(body []byte) (*commonmq.SyncEventMessage, error) {
	var event commonmq.SyncEventMessage
	if err := json.Unmarshal(body, &event); err != nil {
		return nil, err
	}
	return &event, nil
}

// validateESSyncEvent 校验 ES 同步事件契约字段与目标一致性
func validateESSyncEvent(event *commonmq.SyncEventMessage) error {
	if event == nil ||
		event.SchemaVersion != constants.SYNC_EVENT_SCHEMA_VERSION ||
		event.EventID == "" ||
		event.Target != constants.SYNC_TARGET_ES ||
		event.Resource != constants.SYNC_RESOURCE_ARTICLES ||
		!isValidESChangeType(event.ChangeType) ||
		len(event.IDs) == 0 ||
		event.OccurredAt == "" {
		return errors.New(constants.ES_SYNC_EVENT_INVALID_ERROR)
	}
	for _, id := range event.IDs {
		if id <= 0 {
			return errors.New(constants.ES_SYNC_EVENT_INVALID_ERROR)
		}
	}
	return nil
}

// isValidESChangeType 判断 ES 精确同步支持的变更类型
func isValidESChangeType(changeType string) bool {
	return changeType == constants.SYNC_CHANGE_TYPE_INSERT ||
		changeType == constants.SYNC_CHANGE_TYPE_UPDATE ||
		changeType == constants.SYNC_CHANGE_TYPE_DELETE
}

// handleESSyncMessage 解析并校验事件后调用 ES 精确同步，非法消息返回丢弃标记
func handleESSyncMessage(ctx context.Context, sc *svc.ServiceContext, body []byte) (bool, error) {
	event, err := parseESSyncEvent(body)
	if err != nil {
		return true, err
	}
	if err := validateESSyncEvent(event); err != nil {
		return true, err
	}
	if err := syncArticleESChangesFunc(ctx, sc, event.ChangeType, event.IDs); err != nil {
		return false, err
	}
	return false, nil
}
