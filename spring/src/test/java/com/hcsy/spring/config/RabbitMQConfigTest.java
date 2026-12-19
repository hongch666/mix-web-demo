package com.hcsy.spring.config;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.Queue;

import com.hcsy.spring.common.constants.RabbitQueues;

class RabbitMQConfigTest {

    private final RabbitMQConfig config = new RabbitMQConfig();

    /**
     * 校验所有 Spring 发送方使用的队列和文章通知死信拓扑都会由配置自动声明
     */
    @Test
    @DisplayName("发送方自动声明全部持久队列及文章通知死信拓扑")
    void declaresAllPublisherQueuesAndArticleNotifyDeadLetterTopology() {
        assertThat(config.apiLogQueue().getName()).isEqualTo(RabbitQueues.API_LOG);
        assertThat(config.apiLogQueue().isDurable()).isTrue();
        assertThat(config.logQueue().getName()).isEqualTo(RabbitQueues.ARTICLE_LOG);
        assertThat(config.taskRunRecordQueue().getName()).isEqualTo(RabbitQueues.TASK_RUN_RECORD);

        Queue notifyQueue = config.articleNotifyQueue();
        assertThat(notifyQueue.getName()).isEqualTo(RabbitQueues.ARTICLE_NOTIFY);
        assertThat(notifyQueue.isDurable()).isTrue();
        assertThat(notifyQueue.getArguments())
            .containsEntry("x-dead-letter-exchange", RabbitQueues.ARTICLE_NOTIFY_DLX)
            .containsEntry("x-dead-letter-routing-key", RabbitQueues.ARTICLE_NOTIFY_DLQ_ROUTING_KEY);

        Queue deadLetterQueue = config.articleNotifyDeadLetterQueue();
        DirectExchange deadLetterExchange = config.articleNotifyDeadLetterExchange();
        Binding binding = config.articleNotifyDeadLetterBinding(deadLetterQueue, deadLetterExchange);
        assertThat(deadLetterQueue.getName()).isEqualTo(RabbitQueues.ARTICLE_NOTIFY_DLQ);
        assertThat(deadLetterQueue.isDurable()).isTrue();
        assertThat(deadLetterExchange.getName()).isEqualTo(RabbitQueues.ARTICLE_NOTIFY_DLX);
        assertThat(deadLetterExchange.isDurable()).isTrue();
        assertThat(binding.getDestination()).isEqualTo(RabbitQueues.ARTICLE_NOTIFY_DLQ);
        assertThat(binding.getExchange()).isEqualTo(RabbitQueues.ARTICLE_NOTIFY_DLX);
        assertThat(binding.getRoutingKey()).isEqualTo(RabbitQueues.ARTICLE_NOTIFY_DLQ_ROUTING_KEY);
    }

    /**
     * 校验同步任务队列和共享死信拓扑由发送方配置自动声明
     */
    @Test
    @DisplayName("发送方自动声明四个同步队列及共享死信拓扑")
    void declaresSyncQueuesAndSharedDeadLetterTopology() {
        assertSyncQueue(config.esSyncQueue(), RabbitQueues.ES_SYNC, RabbitQueues.ES_SYNC_DLQ_ROUTING_KEY);
        assertSyncQueue(config.vectorSyncQueue(), RabbitQueues.VECTOR_SYNC, RabbitQueues.VECTOR_SYNC_DLQ_ROUTING_KEY);
        assertSyncQueue(config.neo4jSyncQueue(), RabbitQueues.NEO4J_SYNC, RabbitQueues.NEO4J_SYNC_DLQ_ROUTING_KEY);
        assertSyncQueue(config.warehouseSyncQueue(), RabbitQueues.WAREHOUSE_SYNC,
            RabbitQueues.WAREHOUSE_SYNC_DLQ_ROUTING_KEY);

        DirectExchange exchange = config.syncDeadLetterExchange();
        assertThat(exchange.getName()).isEqualTo(RabbitQueues.SYNC_DLX);
        assertThat(exchange.isDurable()).isTrue();
        assertThat(exchange.getType()).isEqualTo("direct");

        assertSyncDeadLetterQueue(config.esSyncDeadLetterQueue(), RabbitQueues.ES_SYNC_DLQ,
            RabbitQueues.ES_SYNC_DLQ_ROUTING_KEY);
        assertSyncDeadLetterQueue(config.vectorSyncDeadLetterQueue(), RabbitQueues.VECTOR_SYNC_DLQ,
            RabbitQueues.VECTOR_SYNC_DLQ_ROUTING_KEY);
        assertSyncDeadLetterQueue(config.neo4jSyncDeadLetterQueue(), RabbitQueues.NEO4J_SYNC_DLQ,
            RabbitQueues.NEO4J_SYNC_DLQ_ROUTING_KEY);
        assertSyncDeadLetterQueue(config.warehouseSyncDeadLetterQueue(), RabbitQueues.WAREHOUSE_SYNC_DLQ,
            RabbitQueues.WAREHOUSE_SYNC_DLQ_ROUTING_KEY);

        assertSyncBinding(config.esSyncDeadLetterBinding(config.esSyncDeadLetterQueue(), exchange),
            RabbitQueues.ES_SYNC_DLQ, RabbitQueues.ES_SYNC_DLQ_ROUTING_KEY);
        assertSyncBinding(config.vectorSyncDeadLetterBinding(config.vectorSyncDeadLetterQueue(), exchange),
            RabbitQueues.VECTOR_SYNC_DLQ, RabbitQueues.VECTOR_SYNC_DLQ_ROUTING_KEY);
        assertSyncBinding(config.neo4jSyncDeadLetterBinding(config.neo4jSyncDeadLetterQueue(), exchange),
            RabbitQueues.NEO4J_SYNC_DLQ, RabbitQueues.NEO4J_SYNC_DLQ_ROUTING_KEY);
        assertSyncBinding(config.warehouseSyncDeadLetterBinding(config.warehouseSyncDeadLetterQueue(), exchange),
            RabbitQueues.WAREHOUSE_SYNC_DLQ, RabbitQueues.WAREHOUSE_SYNC_DLQ_ROUTING_KEY);
    }

    /**
     * 校验同步主队列为持久队列并携带共享死信交换机与路由键参数
     */
    private void assertSyncQueue(Queue queue, String name, String routingKey) {
        assertThat(queue.getName()).isEqualTo(name);
        assertThat(queue.isDurable()).isTrue();
        assertThat(queue.getArguments())
            .containsEntry("x-dead-letter-exchange", RabbitQueues.SYNC_DLX)
            .containsEntry("x-dead-letter-routing-key", routingKey);
    }

    /**
     * 校验同步死信队列名称与持久化属性
     */
    private void assertSyncDeadLetterQueue(Queue queue, String name, String routingKey) {
        assertThat(queue.getName()).isEqualTo(name);
        assertThat(queue.isDurable()).isTrue();
        assertThat(queue.getArguments()).doesNotContainKey("x-dead-letter-exchange");
        assertThat(routingKey).isNotBlank();
    }

    /**
     * 校验同步死信队列绑定到共享死信交换机与路由键
     */
    private void assertSyncBinding(Binding binding, String queue, String routingKey) {
        assertThat(binding.getDestination()).isEqualTo(queue);
        assertThat(binding.getExchange()).isEqualTo(RabbitQueues.SYNC_DLX);
        assertThat(binding.getRoutingKey()).isEqualTo(routingKey);
    }
}
