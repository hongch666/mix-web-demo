package mq

import (
	"fmt"

	"app/common/constants"

	amqp "github.com/rabbitmq/amqp091-go"
)

// topologySpec 描述一次幂等声明所需的队列集合
type topologySpec struct {
	queues []queueSpec
}

// queueSpec 描述需声明的持久队列及其参数
type queueSpec struct {
	name string
	args amqp.Table
}

// openTopologyChannel 建立一次性 AMQP 连接与信道用于幂等声明队列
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
	QueueDeclare(name string, durable, autoDelete, exclusive, noWait bool, args amqp.Table) (amqp.Queue, error)
}

// declareTopology 按统一模型幂等声明持久队列，发送方与消费方共用同一入口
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

// declareTopologyOnChannel 在指定信道上按队列顺序幂等声明，任一失败立即中止并包装错误
func declareTopologyOnChannel(channel topologyChannel, spec topologySpec) error {
	for _, queue := range spec.queues {
		if _, err := channel.QueueDeclare(queue.name, true, false, false, false, queue.args); err != nil {
			return fmt.Errorf(constants.MQ_QUEUE_DECLARE_FAILED, queue.name, err)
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

// durableQueueTopology 返回单个持久队列的声明模型，消费者监听队列时复用
func durableQueueTopology(name string) topologySpec {
	return topologySpec{queues: []queueSpec{{name: name}}}
}
