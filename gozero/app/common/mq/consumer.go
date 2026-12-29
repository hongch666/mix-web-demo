package mq

import (
	"context"
	"errors"
	"sync"

	"app/common/constants"

	rabbitmq "github.com/wagslane/go-rabbitmq"
)

// Consumer 封装持久队列消费与连接生命周期
type Consumer struct {
	conn     *rabbitmq.Conn
	consumer *rabbitmq.Consumer
	close    sync.Once
}

// NewConsumer 创建持久队列消费者并配置有界预取，同时幂等声明主队列
func NewConsumer(url, queue string) (*Consumer, error) {
	if url == "" || queue == "" {
		return nil, errors.New(constants.MQ_CONSUMER_CONFIG_INVALID_ERROR)
	}
	if err := declareTopology(url, durableQueueTopology(queue)); err != nil {
		return nil, err
	}
	conn, err := rabbitmq.NewConn(url)
	if err != nil {
		return nil, err
	}
	consumer, err := rabbitmq.NewConsumer(
		conn,
		queue,
		rabbitmq.WithConsumerOptionsQueueNoDeclare,
		rabbitmq.WithConsumerOptionsConcurrency(1),
		rabbitmq.WithConsumerOptionsQOSPrefetch(1),
	)
	if err != nil {
		_ = conn.Close()
		return nil, err
	}
	return &Consumer{conn: conn, consumer: consumer}, nil
}

// Run 持续消费队列，业务成功后确认，失败后按回调 discard 标记丢弃或重投
func (c *Consumer) Run(ctx context.Context, handler func(context.Context, []byte) (bool, error)) error {
	if c == nil || c.consumer == nil || handler == nil {
		return errors.New(constants.MQ_CONSUMER_NOT_INITIALIZED_ERROR)
	}
	return c.consumer.Run(func(delivery rabbitmq.Delivery) rabbitmq.Action {
		return decideConsumerAction(ctx, delivery, handler)
	})
}

// decideConsumerAction 根据上下文状态与回调结果决定消息确认、拒绝丢弃或拒绝重投，重投消息不因 Redelivered 标记直接丢弃
func decideConsumerAction(
	ctx context.Context,
	delivery rabbitmq.Delivery,
	handler func(context.Context, []byte) (bool, error),
) rabbitmq.Action {
	if ctx.Err() != nil {
		return rabbitmq.NackRequeue
	}
	discard, err := handler(ctx, delivery.Body)
	if ctx.Err() != nil {
		return rabbitmq.NackRequeue
	}
	if err == nil {
		return rabbitmq.Ack
	}
	if discard {
		return rabbitmq.NackDiscard
	}
	return rabbitmq.NackRequeue
}

// Close 停止消息消费并释放独立 AMQP 连接
func (c *Consumer) Close() {
	if c == nil {
		return
	}
	c.close.Do(func() {
		if c.consumer != nil {
			c.consumer.Close()
		}
		if c.conn != nil {
			_ = c.conn.Close()
		}
	})
}
