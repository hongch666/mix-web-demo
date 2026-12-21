package mq

import (
	"strings"
	"testing"

	"app/common/constants"
)

// TestNewConsumerRejectsInvalidConfig 校验消费者连接地址或主队列缺失时在建立连接前直接报错
func TestNewConsumerRejectsInvalidConfig(t *testing.T) {
	cases := []struct {
		name  string
		url   string
		queue string
	}{
		{name: "缺少连接地址", url: "", queue: constants.NOTIFICATION_EVENT_QUEUE},
		{name: "缺少主队列", url: "amqp://127.0.0.1:5672/", queue: ""},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			consumer, err := NewConsumer(tc.url, tc.queue)
			if err == nil || consumer != nil || !strings.Contains(err.Error(), constants.MQ_CONSUMER_CONFIG_INVALID_ERROR) {
				t.Fatalf("参数缺失应返回配置错误: consumer=%v err=%v", consumer, err)
			}
		})
	}
}

// TestPublisherQueueNamesCoverGoZeroProducedQueues 校验发送方自动声明覆盖 GoZero 实际投递的全部持久队列
func TestPublisherQueueNamesCoverGoZeroProducedQueues(t *testing.T) {
	names := make(map[string]struct{})
	for _, queue := range publisherTopology().queues {
		names[queue.name] = struct{}{}
	}
	for _, expected := range []string{
		constants.API_LOG_QUEUE,
		constants.ARTICLE_LOG_QUEUE,
		constants.TASK_RUN_RECORD_QUEUE,
	} {
		if _, ok := names[expected]; !ok {
			t.Fatalf("发送方声明队列缺少 %s", expected)
		}
	}
	for _, consumed := range []string{
		constants.NOTIFICATION_EVENT_QUEUE,
		constants.ES_SYNC_QUEUE,
	} {
		if _, ok := names[consumed]; ok {
			t.Fatalf("消费队列 %s 不应加入 GoZero 发送方声明", consumed)
		}
	}
}

// TestDurableQueueTopologyDeclaresSingleQueue 校验监听方只声明自身消费的持久主队列
func TestDurableQueueTopologyDeclaresSingleQueue(t *testing.T) {
	spec := durableQueueTopology(constants.ES_SYNC_QUEUE)
	if len(spec.queues) != 1 {
		t.Fatalf("应只声明 1 个主队列，实际 %d 个", len(spec.queues))
	}
	if spec.queues[0].name != constants.ES_SYNC_QUEUE || spec.queues[0].args != nil {
		t.Fatalf("主队列声明不正确: %+v", spec.queues[0])
	}
}
