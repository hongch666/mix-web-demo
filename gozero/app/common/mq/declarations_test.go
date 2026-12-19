package mq

import (
	"errors"
	"strings"
	"testing"

	"app/common/constants"

	amqp "github.com/rabbitmq/amqp091-go"
)

type topologyCall struct {
	kind       string
	name       string
	kindArg    string
	durable    bool
	autoDelete bool
	internal   bool
	noWait     bool
	args       amqp.Table
	routingKey string
	exchange   string
}

type fakeTopologyChannel struct {
	calls         []topologyCall
	exchangeErrOn string
	queueErrOn    string
	bindErrOn     string
}

// ExchangeDeclare 记录交换机声明参数并按名称返回预设错误
func (c *fakeTopologyChannel) ExchangeDeclare(
	name, kind string, durable, autoDelete, internal, noWait bool, args amqp.Table,
) error {
	c.calls = append(c.calls, topologyCall{
		kind: "exchange", name: name, kindArg: kind, durable: durable,
		autoDelete: autoDelete, internal: internal, noWait: noWait, args: args,
	})
	if c.exchangeErrOn == name {
		return errors.New("exchange declare failed")
	}
	return nil
}

// QueueDeclare 记录队列声明参数并按名称返回预设错误
func (c *fakeTopologyChannel) QueueDeclare(
	name string, durable, autoDelete, exclusive, noWait bool, args amqp.Table,
) (amqp.Queue, error) {
	c.calls = append(c.calls, topologyCall{
		kind: "queue", name: name, durable: durable, autoDelete: autoDelete,
		internal: exclusive, noWait: noWait, args: args,
	})
	if c.queueErrOn == name {
		return amqp.Queue{}, errors.New("queue declare failed")
	}
	return amqp.Queue{Name: name}, nil
}

// QueueBind 记录队列绑定参数并按队列名返回预设错误
func (c *fakeTopologyChannel) QueueBind(name, key, exchange string, noWait bool, args amqp.Table) error {
	c.calls = append(c.calls, topologyCall{
		kind: "bind", name: name, routingKey: key, exchange: exchange, noWait: noWait, args: args,
	})
	if c.bindErrOn == name {
		return errors.New("queue bind failed")
	}
	return nil
}

func testTopologySpec() topologySpec {
	return topologySpec{
		exchanges: []exchangeSpec{{name: "dlx", kind: "direct", durable: true}},
		queues: []queueSpec{
			{name: "main", args: amqp.Table{"x-dead-letter-exchange": "dlx", "x-dead-letter-routing-key": "dead"}},
			{name: "dlq"},
		},
		bindings: []bindingSpec{{queue: "dlq", exchange: "dlx", routingKey: "dead"}},
	}
}

// TestDeclareTopologyOnChannelDeclaresInOrder 校验按交换机、队列、绑定顺序声明并传递持久化参数
func TestDeclareTopologyOnChannelDeclaresInOrder(t *testing.T) {
	channel := &fakeTopologyChannel{}
	spec := testTopologySpec()

	if err := declareTopologyOnChannel(channel, spec); err != nil {
		t.Fatalf("声明拓扑失败: %v", err)
	}
	if len(channel.calls) != 4 {
		t.Fatalf("声明调用数 = %d，期望 4", len(channel.calls))
	}
	if channel.calls[0].kind != "exchange" || channel.calls[0].name != "dlx" || channel.calls[0].kindArg != "direct" ||
		!channel.calls[0].durable || channel.calls[0].autoDelete || channel.calls[0].internal || channel.calls[0].noWait {
		t.Fatalf("交换机声明不正确: %+v", channel.calls[0])
	}
	if channel.calls[1].kind != "queue" || channel.calls[1].name != "main" || !channel.calls[1].durable ||
		channel.calls[1].autoDelete || channel.calls[1].noWait ||
		channel.calls[1].args["x-dead-letter-exchange"] != "dlx" ||
		channel.calls[1].args["x-dead-letter-routing-key"] != "dead" {
		t.Fatalf("主队列声明不正确: %+v", channel.calls[1])
	}
	if channel.calls[2].kind != "queue" || channel.calls[2].name != "dlq" || !channel.calls[2].durable ||
		channel.calls[2].args != nil {
		t.Fatalf("死信队列声明不正确: %+v", channel.calls[2])
	}
	if channel.calls[3].kind != "bind" || channel.calls[3].name != "dlq" ||
		channel.calls[3].routingKey != "dead" || channel.calls[3].exchange != "dlx" ||
		channel.calls[3].args != nil || channel.calls[3].noWait {
		t.Fatalf("队列绑定参数不正确: %+v", channel.calls[3])
	}
}

// TestDeclareTopologyOnChannelWrapsFailuresAndStops 校验交换机、队列、绑定失败时包装错误并中止后续声明
func TestDeclareTopologyOnChannelWrapsFailuresAndStops(t *testing.T) {
	t.Run("交换机声明失败", func(t *testing.T) {
		channel := &fakeTopologyChannel{exchangeErrOn: "dlx"}
		err := declareTopologyOnChannel(channel, testTopologySpec())
		if err == nil || !strings.Contains(err.Error(), "dlx") || !strings.Contains(err.Error(), "exchange declare failed") {
			t.Fatalf("交换机声明错误未包装: %v", err)
		}
		if len(channel.calls) != 1 {
			t.Fatalf("交换机失败后不应继续声明: %d", len(channel.calls))
		}
	})

	t.Run("队列声明失败", func(t *testing.T) {
		channel := &fakeTopologyChannel{queueErrOn: "main"}
		err := declareTopologyOnChannel(channel, testTopologySpec())
		if err == nil || !strings.Contains(err.Error(), "main") || !strings.Contains(err.Error(), "queue declare failed") {
			t.Fatalf("队列声明错误未包装: %v", err)
		}
		if len(channel.calls) != 2 {
			t.Fatalf("队列失败后不应继续声明: %d", len(channel.calls))
		}
	})

	t.Run("绑定失败", func(t *testing.T) {
		channel := &fakeTopologyChannel{bindErrOn: "dlq"}
		err := declareTopologyOnChannel(channel, testTopologySpec())
		if err == nil || !strings.Contains(err.Error(), "dlq") || !strings.Contains(err.Error(), "dlx") ||
			!strings.Contains(err.Error(), "queue bind failed") {
			t.Fatalf("绑定错误未包装队列与交换机信息: %v", err)
		}
		if len(channel.calls) != 4 {
			t.Fatalf("绑定失败前应完成交换机与队列声明: %d", len(channel.calls))
		}
	})
}

// TestPublisherTopologyExactQueues 校验发送方拓扑只声明 GoZero 实际投递的三条持久队列
func TestPublisherTopologyExactQueues(t *testing.T) {
	spec := publisherTopology()
	if len(spec.exchanges) != 0 || len(spec.bindings) != 0 {
		t.Fatalf("发送方队列拓扑不应包含交换机或绑定: %+v", spec)
	}
	expected := []string{
		constants.API_LOG_QUEUE,
		constants.ARTICLE_LOG_QUEUE,
		constants.TASK_RUN_RECORD_QUEUE,
	}
	if len(spec.queues) != len(expected) {
		t.Fatalf("发送方队列数 = %d，期望 %d", len(spec.queues), len(expected))
	}
	for index, name := range expected {
		if spec.queues[index].name != name || spec.queues[index].args != nil {
			t.Fatalf("第 %d 个发送方队列声明不正确: %+v", index, spec.queues[index])
		}
	}
}

// TestDeclareTopologyWrapsEmptyURLConnectFailure 校验声明拓扑连接地址非法时返回包装后的连接错误
func TestDeclareTopologyWrapsEmptyURLConnectFailure(t *testing.T) {
	err := declareTopology("", topologySpec{})
	if err == nil || !strings.Contains(err.Error(), "连接 RabbitMQ 声明队列/交换机失败") {
		t.Fatalf("空地址应返回连接声明错误: %v", err)
	}
}
