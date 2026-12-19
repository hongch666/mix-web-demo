package mq

import (
	"fmt"

	"app/common/constants"

	amqp "github.com/rabbitmq/amqp091-go"
)

// topologySpec 描述一次幂等声明所需的交换机、队列与绑定集合
type topologySpec struct {
	exchanges []exchangeSpec
	queues    []queueSpec
	bindings  []bindingSpec
}

// exchangeSpec 描述需声明的持久交换机
type exchangeSpec struct {
	name    string
	kind    string
	durable bool
}

// queueSpec 描述需声明的持久队列及其参数
type queueSpec struct {
	name string
	args amqp.Table
}

// bindingSpec 描述队列到交换机的路由绑定
type bindingSpec struct {
	queue      string
	exchange   string
	routingKey string
}

// openTopologyChannel 建立一次性 AMQP 连接与信道用于幂等声明队列、交换机和绑定
func openTopologyChannel(url string) (*amqp.Connection, *amqp.Channel, error) {
	conn, err := amqp.Dial(url)
	if err != nil {
		return nil, nil, fmt.Errorf(constants.MQ_TOPOLOGY_CONNECT_FAILED, err)
	}
	channel, err := conn.Channel()
	if err != nil {
		_ = conn.Close()
		return nil, nil, fmt.Errorf(constants.MQ_TOPOLOGY_CHANNEL_FAILED, err)
	}
	return conn, channel, nil
}

// topologyChannel 抽象拓扑声明所需的 AMQP 信道方法，便于单测验证声明顺序与错误处理
type topologyChannel interface {
	ExchangeDeclare(name, kind string, durable, autoDelete, internal, noWait bool, args amqp.Table) error
	QueueDeclare(name string, durable, autoDelete, exclusive, noWait bool, args amqp.Table) (amqp.Queue, error)
	QueueBind(name, key, exchange string, noWait bool, args amqp.Table) error
}

// declareTopology 按统一模型幂等声明交换机、持久队列与绑定，发送方与消费方共用同一入口
func declareTopology(url string, spec topologySpec) error {
	conn, channel, err := openTopologyChannel(url)
	if err != nil {
		return err
	}
	defer func() {
		_ = channel.Close()
		_ = conn.Close()
	}()
	return declareTopologyOnChannel(channel, spec)
}

// declareTopologyOnChannel 在指定信道上按交换机、队列、绑定顺序幂等声明，任一失败立即中止并包装错误
func declareTopologyOnChannel(channel topologyChannel, spec topologySpec) error {
	for _, exchange := range spec.exchanges {
		if err := channel.ExchangeDeclare(exchange.name, exchange.kind, exchange.durable, false, false, false, nil); err != nil {
			return fmt.Errorf(constants.MQ_EXCHANGE_DECLARE_FAILED, exchange.name, err)
		}
	}
	for _, queue := range spec.queues {
		if _, err := channel.QueueDeclare(queue.name, true, false, false, false, queue.args); err != nil {
			return fmt.Errorf(constants.MQ_QUEUE_DECLARE_FAILED, queue.name, err)
		}
	}
	for _, binding := range spec.bindings {
		if err := channel.QueueBind(binding.queue, binding.routingKey, binding.exchange, false, nil); err != nil {
			return fmt.Errorf(constants.MQ_QUEUE_BIND_FAILED, binding.queue, binding.exchange, err)
		}
	}
	return nil
}

// publisherQueueNames 返回 GoZero 作为生产方投递的持久队列，声明参数与其他服务接收方保持一致
func publisherQueueNames() []string {
	return []string{
		constants.API_LOG_QUEUE,
		constants.ARTICLE_LOG_QUEUE,
		constants.TASK_RUN_RECORD_QUEUE,
	}
}

// publisherTopology 返回 GoZero 生产方队列声明模型
func publisherTopology() topologySpec {
	names := publisherQueueNames()
	queues := make([]queueSpec, 0, len(names))
	for _, name := range names {
		queues = append(queues, queueSpec{name: name})
	}
	return topologySpec{queues: queues}
}

// deadLetterQueueTopology 返回带死信交换机、死信队列与绑定的持久队列声明模型，参数与发送方保持一致
func deadLetterQueueTopology(
	queue string,
	deadLetterExchange string,
	deadLetterQueue string,
	deadLetterRoutingKey string,
) topologySpec {
	return topologySpec{
		exchanges: []exchangeSpec{
			{name: deadLetterExchange, kind: "direct", durable: true},
		},
		queues: []queueSpec{
			{
				name: queue,
				args: amqp.Table{
					"x-dead-letter-exchange":    deadLetterExchange,
					"x-dead-letter-routing-key": deadLetterRoutingKey,
				},
			},
			{name: deadLetterQueue},
		},
		bindings: []bindingSpec{
			{queue: deadLetterQueue, exchange: deadLetterExchange, routingKey: deadLetterRoutingKey},
		},
	}
}

// articleNotifyTopology 返回文章通知监听方的队列、死信交换机、死信队列与绑定声明模型
func articleNotifyTopology() topologySpec {
	return deadLetterQueueTopology(
		constants.ARTICLE_NOTIFY_QUEUE,
		constants.ARTICLE_NOTIFY_DLX,
		constants.ARTICLE_NOTIFY_DLQ,
		constants.ARTICLE_NOTIFY_DLQ_ROUTING_KEY,
	)
}

// esSyncTopology 返回 ES 同步监听方的队列、共享死信交换机、死信队列与绑定声明模型
func esSyncTopology() topologySpec {
	return deadLetterQueueTopology(
		constants.ES_SYNC_QUEUE,
		constants.SYNC_DLX,
		constants.ES_SYNC_DLQ,
		constants.ES_SYNC_DLQ_ROUTING_KEY,
	)
}
