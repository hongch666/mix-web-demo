package com.hcsy.spring.config;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.rabbit.connection.AbstractConnectionFactory;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import com.hcsy.spring.common.constants.RabbitQueues;

import reactor.rabbitmq.RabbitFlux;
import reactor.rabbitmq.Sender;
import reactor.rabbitmq.SenderOptions;

/**
 * 装配 RabbitMQ 持久化队列与基于 Reactor RabbitMQ 的响应式消息发送器
 */
@Configuration
public class RabbitMQConfig {

    /**
     * 声明持久化的 API 日志队列
     */
    @Bean
    Queue apiLogQueue() {
        return QueueBuilder.durable(RabbitQueues.API_LOG).build();
    }

    /**
     * 声明持久化的文章日志队列
     */
    @Bean
    Queue logQueue() {
        return QueueBuilder.durable(RabbitQueues.ARTICLE_LOG).build();
    }

    /**
     * 声明持久化的任务执行记录队列
     */
    @Bean
    Queue taskRunRecordQueue() {
        return QueueBuilder.durable(RabbitQueues.TASK_RUN_RECORD).build();
    }

    /**
     * 声明文章通知持久队列，并将不可处理事件路由至死信交换机
     */
    @Bean
    Queue articleNotifyQueue() {
        return QueueBuilder.durable(RabbitQueues.ARTICLE_NOTIFY)
            .withArgument("x-dead-letter-exchange", RabbitQueues.ARTICLE_NOTIFY_DLX)
            .withArgument("x-dead-letter-routing-key", RabbitQueues.ARTICLE_NOTIFY_DLQ_ROUTING_KEY)
            .build();
    }

    /**
     * 声明文章通知死信交换机
     */
    @Bean
    DirectExchange articleNotifyDeadLetterExchange() {
        return new DirectExchange(RabbitQueues.ARTICLE_NOTIFY_DLX, true, false);
    }

    /**
     * 声明文章通知死信队列
     */
    @Bean
    Queue articleNotifyDeadLetterQueue() {
        return QueueBuilder.durable(RabbitQueues.ARTICLE_NOTIFY_DLQ).build();
    }

    /**
     * 将文章通知死信交换机绑定到死信队列
     */
    @Bean
    Binding articleNotifyDeadLetterBinding(
        @Qualifier("articleNotifyDeadLetterQueue") Queue articleNotifyDeadLetterQueue,
        @Qualifier("articleNotifyDeadLetterExchange") DirectExchange articleNotifyDeadLetterExchange) {
        return BindingBuilder.bind(articleNotifyDeadLetterQueue)
            .to(articleNotifyDeadLetterExchange)
            .with(RabbitQueues.ARTICLE_NOTIFY_DLQ_ROUTING_KEY);
    }

    /**
     * 声明 ES 增量同步持久队列，并将不可处理事件路由至同步死信交换机
     */
    @Bean
    Queue esSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.ES_SYNC)
            .withArgument("x-dead-letter-exchange", RabbitQueues.SYNC_DLX)
            .withArgument("x-dead-letter-routing-key", RabbitQueues.ES_SYNC_DLQ_ROUTING_KEY)
            .build();
    }

    /**
     * 声明向量库增量同步持久队列，并将不可处理事件路由至同步死信交换机
     */
    @Bean
    Queue vectorSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.VECTOR_SYNC)
            .withArgument("x-dead-letter-exchange", RabbitQueues.SYNC_DLX)
            .withArgument("x-dead-letter-routing-key", RabbitQueues.VECTOR_SYNC_DLQ_ROUTING_KEY)
            .build();
    }

    /**
     * 声明 Neo4j 图谱增量同步持久队列，并将不可处理事件路由至同步死信交换机
     */
    @Bean
    Queue neo4jSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.NEO4J_SYNC)
            .withArgument("x-dead-letter-exchange", RabbitQueues.SYNC_DLX)
            .withArgument("x-dead-letter-routing-key", RabbitQueues.NEO4J_SYNC_DLQ_ROUTING_KEY)
            .build();
    }

    /**
     * 声明 ClickHouse 数仓增量同步持久队列，并将不可处理事件路由至同步死信交换机
     */
    @Bean
    Queue warehouseSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.WAREHOUSE_SYNC)
            .withArgument("x-dead-letter-exchange", RabbitQueues.SYNC_DLX)
            .withArgument("x-dead-letter-routing-key", RabbitQueues.WAREHOUSE_SYNC_DLQ_ROUTING_KEY)
            .build();
    }

    /**
     * 声明同步任务共享死信交换机
     */
    @Bean
    DirectExchange syncDeadLetterExchange() {
        return new DirectExchange(RabbitQueues.SYNC_DLX, true, false);
    }

    /**
     * 声明 ES 同步死信队列
     */
    @Bean
    Queue esSyncDeadLetterQueue() {
        return QueueBuilder.durable(RabbitQueues.ES_SYNC_DLQ).build();
    }

    /**
     * 声明向量同步死信队列
     */
    @Bean
    Queue vectorSyncDeadLetterQueue() {
        return QueueBuilder.durable(RabbitQueues.VECTOR_SYNC_DLQ).build();
    }

    /**
     * 声明图谱同步死信队列
     */
    @Bean
    Queue neo4jSyncDeadLetterQueue() {
        return QueueBuilder.durable(RabbitQueues.NEO4J_SYNC_DLQ).build();
    }

    /**
     * 声明数仓同步死信队列
     */
    @Bean
    Queue warehouseSyncDeadLetterQueue() {
        return QueueBuilder.durable(RabbitQueues.WAREHOUSE_SYNC_DLQ).build();
    }

    /**
     * 将 ES 同步死信队列绑定到同步死信交换机
     */
    @Bean
    Binding esSyncDeadLetterBinding(@Qualifier("esSyncDeadLetterQueue") Queue queue,
        @Qualifier("syncDeadLetterExchange") DirectExchange exchange) {
        return BindingBuilder.bind(queue).to(exchange).with(RabbitQueues.ES_SYNC_DLQ_ROUTING_KEY);
    }

    /**
     * 将向量同步死信队列绑定到同步死信交换机
     */
    @Bean
    Binding vectorSyncDeadLetterBinding(@Qualifier("vectorSyncDeadLetterQueue") Queue queue,
        @Qualifier("syncDeadLetterExchange") DirectExchange exchange) {
        return BindingBuilder.bind(queue).to(exchange).with(RabbitQueues.VECTOR_SYNC_DLQ_ROUTING_KEY);
    }

    /**
     * 将图谱同步死信队列绑定到同步死信交换机
     */
    @Bean
    Binding neo4jSyncDeadLetterBinding(@Qualifier("neo4jSyncDeadLetterQueue") Queue queue,
        @Qualifier("syncDeadLetterExchange") DirectExchange exchange) {
        return BindingBuilder.bind(queue).to(exchange).with(RabbitQueues.NEO4J_SYNC_DLQ_ROUTING_KEY);
    }

    /**
     * 将数仓同步死信队列绑定到同步死信交换机
     */
    @Bean
    Binding warehouseSyncDeadLetterBinding(@Qualifier("warehouseSyncDeadLetterQueue") Queue queue,
        @Qualifier("syncDeadLetterExchange") DirectExchange exchange) {
        return BindingBuilder.bind(queue).to(exchange).with(RabbitQueues.WAREHOUSE_SYNC_DLQ_ROUTING_KEY);
    }

    /**
     * 装配基于 Reactor RabbitMQ 并复用现有连接工厂的响应式消息发送器
     */
    @Bean(destroyMethod = "close")
    Sender rabbitSender(AbstractConnectionFactory connectionFactory) {
        SenderOptions senderOptions = new SenderOptions()
            .connectionFactory(connectionFactory.getRabbitConnectionFactory());
        return RabbitFlux.createSender(senderOptions);
    }
}
