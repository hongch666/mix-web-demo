package com.hcsy.spring.config;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.Queue;

import com.hcsy.spring.common.constants.RabbitQueues;

class RabbitMQConfigTest {

    private final RabbitMQConfig config = new RabbitMQConfig();

    /**
     * 校验 Spring 发送方使用的全部持久队列都会由配置自动声明
     */
    @Test
    @DisplayName("发送方自动声明全部持久队列")
    void declaresAllPublisherQueues() {
        assertDurableQueue(config.apiLogQueue(), RabbitQueues.API_LOG);
        assertDurableQueue(config.logQueue(), RabbitQueues.ARTICLE_LOG);
        assertDurableQueue(config.taskRunRecordQueue(), RabbitQueues.TASK_RUN_RECORD);
        assertDurableQueue(config.notificationEventQueue(), RabbitQueues.NOTIFICATION_EVENT);
        assertDurableQueue(config.esSyncQueue(), RabbitQueues.ES_SYNC);
        assertDurableQueue(config.vectorSyncQueue(), RabbitQueues.VECTOR_SYNC);
        assertDurableQueue(config.neo4jSyncQueue(), RabbitQueues.NEO4J_SYNC);
        assertDurableQueue(config.warehouseSyncQueue(), RabbitQueues.WAREHOUSE_SYNC);
    }

    /**
     * 校验队列为持久队列且不带死信参数
     */
    private void assertDurableQueue(Queue queue, String name) {
        assertThat(queue.getName()).isEqualTo(name);
        assertThat(queue.isDurable()).isTrue();
        assertThat(queue.getArguments()).doesNotContainKey("x-dead-letter-exchange");
        assertThat(queue.getArguments()).doesNotContainKey("x-dead-letter-routing-key");
    }
}
