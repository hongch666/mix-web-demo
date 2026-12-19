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
	durable    bool
	autoDelete bool
	noWait     bool
	args       amqp.Table
}

type fakeTopologyChannel struct {
	calls      []topologyCall
	queueErrOn string
}

// QueueDeclare 记录队列声明参数并按名称返回预设错误
func (c *fakeTopologyChannel) QueueDeclare(
	name string, durable, autoDelete, exclusive, noWait bool, args amqp.Table,
) (amqp.Queue, error) {
	c.calls = append(c.calls, topologyCall{
		kind: "queue", name: name, durable: durable,
		autoDelete: autoDelete, noWait: noWait, args: args,
	})
	if c.queueErrOn == name {
		return amqp.Queue{}, errors.New("queue declare failed")
	}
	return amqp.Queue{Name: name}, nil
}

func testTopologySpec() topologySpec {
	return topologySpec{
		queues: []queueSpec{
			{name: "main"},
			{name: "second"},
		},
	}
}

// TestDeclareTopologyOnChannelDeclaresInOrder 校验按队列顺序声明并传递持久化参数
func TestDeclareTopologyOnChannelDeclaresInOrder(t *testing.T) {
	channel := &fakeTopologyChannel{}

	if err := declareTopologyOnChannel(channel, testTopologySpec()); err != nil {
		t.Fatalf("声明拓扑失败: %v", err)
	}
	if len(channel.calls) != 2 {
		t.Fatalf("声明调用数 = %d，期望 2", len(channel.calls))
	}
	for index, name := range []string{"main", "second"} {
		call := channel.calls[index]
		if call.kind != "queue" || call.name != name || !call.durable ||
			call.autoDelete || call.noWait || call.args != nil {
			t.Fatalf("第 %d 个队列声明不正确: %+v", index, call)
		}
	}
}

// TestDeclareTopologyOnChannelWrapsFailuresAndStops 校验队列声明失败时包装错误并中止后续声明
func TestDeclareTopologyOnChannelWrapsFailuresAndStops(t *testing.T) {
	channel := &fakeTopologyChannel{queueErrOn: "main"}
	err := declareTopologyOnChannel(channel, testTopologySpec())
	if err == nil || !strings.Contains(err.Error(), "main") || !strings.Contains(err.Error(), "queue declare failed") {
		t.Fatalf("队列声明错误未包装: %v", err)
	}
	if len(channel.calls) != 1 {
		t.Fatalf("队列失败后不应继续声明: %d", len(channel.calls))
	}
}

// TestPublisherTopologyExactQueues 校验发送方拓扑只声明 GoZero 实际投递的三条持久队列
func TestPublisherTopologyExactQueues(t *testing.T) {
	spec := publisherTopology()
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
