package com.hcsy.spring.config;

import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.rabbit.connection.AbstractConnectionFactory;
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
     * 声明文章发布通知持久队列
     */
    @Bean
    Queue notificationEventQueue() {
        return QueueBuilder.durable(RabbitQueues.NOTIFICATION_EVENT).build();
    }

    /**
     * 声明 ES 增量同步持久队列
     */
    @Bean
    Queue esSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.ES_SYNC).build();
    }

    /**
     * 声明向量库增量同步持久队列
     */
    @Bean
    Queue vectorSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.VECTOR_SYNC).build();
    }

    /**
     * 声明 Neo4j 图谱增量同步持久队列
     */
    @Bean
    Queue neo4jSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.NEO4J_SYNC).build();
    }

    /**
     * 声明 ClickHouse 数仓增量同步持久队列
     */
    @Bean
    Queue warehouseSyncQueue() {
        return QueueBuilder.durable(RabbitQueues.WAREHOUSE_SYNC).build();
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
