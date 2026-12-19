package mq

import (
	"strings"
	"testing"

	"app/common/constants"
)

// TestNewConsumerRejectsInvalidConfig 校验消费者任一队列参数缺失时在建立连接前直接报错
func TestNewConsumerRejectsInvalidConfig(t *testing.T) {
	cases := []struct {
		name            string
		url             string
		queue           string
		deadLetterExch  string
		deadLetterQueue string
		deadLetterRoute string
	}{
		{name: "缺少连接地址", url: "", queue: constants.ARTICLE_NOTIFY_QUEUE},
		{name: "缺少主队列", url: "amqp://127.0.0.1:5672/", queue: ""},
		{name: "缺少死信交换机", url: "amqp://127.0.0.1:5672/", queue: constants.ARTICLE_NOTIFY_QUEUE, deadLetterQueue: constants.ARTICLE_NOTIFY_DLQ, deadLetterRoute: constants.ARTICLE_NOTIFY_DLQ_ROUTING_KEY},
		{name: "缺少死信队列", url: "amqp://127.0.0.1:5672/", queue: constants.ARTICLE_NOTIFY_QUEUE, deadLetterExch: constants.ARTICLE_NOTIFY_DLX, deadLetterRoute: constants.ARTICLE_NOTIFY_DLQ_ROUTING_KEY},
		{name: "缺少死信路由键", url: "amqp://127.0.0.1:5672/", queue: constants.ARTICLE_NOTIFY_QUEUE, deadLetterExch: constants.ARTICLE_NOTIFY_DLX, deadLetterQueue: constants.ARTICLE_NOTIFY_DLQ},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			consumer, err := NewConsumer(tc.url, tc.queue, tc.deadLetterExch, tc.deadLetterQueue, tc.deadLetterRoute)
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
	if _, ok := names[constants.ARTICLE_NOTIFY_QUEUE]; ok {
		t.Fatal("文章通知队列由 Spring 发送方声明，GoZero 发送方不应以无死信参数重新声明")
	}
}

// TestArticleNotifyTopologyIncludesMainDeadLetterQueueAndBinding 校验文章通知监听声明模型完整且与发送方参数一致
func TestArticleNotifyTopologyIncludesMainDeadLetterQueueAndBinding(t *testing.T) {
	spec := articleNotifyTopology()
	if len(spec.exchanges) != 1 || spec.exchanges[0].name != constants.ARTICLE_NOTIFY_DLX || spec.exchanges[0].kind != "direct" || !spec.exchanges[0].durable {
		t.Fatalf("死信交换机声明不正确: %+v", spec.exchanges)
	}
	if len(spec.queues) != 2 {
		t.Fatalf("应声明主队列与死信队列，实际 %d 个", len(spec.queues))
	}
	mainQueue := spec.queues[0]
	if mainQueue.name != constants.ARTICLE_NOTIFY_QUEUE ||
		mainQueue.args["x-dead-letter-exchange"] != constants.ARTICLE_NOTIFY_DLX ||
		mainQueue.args["x-dead-letter-routing-key"] != constants.ARTICLE_NOTIFY_DLQ_ROUTING_KEY {
		t.Fatalf("主队列声明参数不正确: %+v", mainQueue)
	}
	if spec.queues[1].name != constants.ARTICLE_NOTIFY_DLQ || spec.queues[1].args != nil {
		t.Fatalf("死信队列声明不正确: %+v", spec.queues[1])
	}
	if len(spec.bindings) != 1 ||
		spec.bindings[0].queue != constants.ARTICLE_NOTIFY_DLQ ||
		spec.bindings[0].exchange != constants.ARTICLE_NOTIFY_DLX ||
		spec.bindings[0].routingKey != constants.ARTICLE_NOTIFY_DLQ_ROUTING_KEY {
		t.Fatalf("死信队列绑定不正确: %+v", spec.bindings)
	}
}

// TestESSyncTopologyIncludesSharedDeadLetterQueueAndBinding 校验 ES 同步监听声明模型与 Spring 发送方参数一致
func TestESSyncTopologyIncludesSharedDeadLetterQueueAndBinding(t *testing.T) {
	spec := esSyncTopology()
	if len(spec.exchanges) != 1 || spec.exchanges[0].name != constants.SYNC_DLX ||
		spec.exchanges[0].kind != "direct" || !spec.exchanges[0].durable {
		t.Fatalf("同步死信交换机声明不正确: %+v", spec.exchanges)
	}
	if len(spec.queues) != 2 {
		t.Fatalf("应声明主队列与死信队列，实际 %d 个", len(spec.queues))
	}
	mainQueue := spec.queues[0]
	if mainQueue.name != constants.ES_SYNC_QUEUE ||
		mainQueue.args["x-dead-letter-exchange"] != constants.SYNC_DLX ||
		mainQueue.args["x-dead-letter-routing-key"] != constants.ES_SYNC_DLQ_ROUTING_KEY {
		t.Fatalf("ES 同步主队列参数不正确: %+v", mainQueue)
	}
	if spec.queues[1].name != constants.ES_SYNC_DLQ || spec.queues[1].args != nil {
		t.Fatalf("ES 同步死信队列声明不正确: %+v", spec.queues[1])
	}
	if len(spec.bindings) != 1 ||
		spec.bindings[0].queue != constants.ES_SYNC_DLQ ||
		spec.bindings[0].exchange != constants.SYNC_DLX ||
		spec.bindings[0].routingKey != constants.ES_SYNC_DLQ_ROUTING_KEY {
		t.Fatalf("ES 同步死信绑定不正确: %+v", spec.bindings)
	}
}
