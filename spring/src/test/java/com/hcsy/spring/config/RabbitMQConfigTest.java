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
}
