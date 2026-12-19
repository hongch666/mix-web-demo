package com.hcsy.spring.config;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.DirectExchange;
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
    Binding articleNotifyDeadLetterBinding(Queue articleNotifyDeadLetterQueue,
        DirectExchange articleNotifyDeadLetterExchange) {
        return BindingBuilder.bind(articleNotifyDeadLetterQueue)
            .to(articleNotifyDeadLetterExchange)
            .with(RabbitQueues.ARTICLE_NOTIFY_DLQ_ROUTING_KEY);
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
