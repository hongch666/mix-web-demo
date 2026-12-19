package com.hcsy.spring.common.constants;

/**
 * RabbitMQ 队列名常量
 * 发送方与声明方共用同一份定义，避免队列名在各处硬编码后漂移
 */
public final class RabbitQueues {

    // ===== 队列名称 =====

    /** 接口日志队列，由 NestJS 消费后落 MongoDB */
    public static final String API_LOG = "api-log-queue";

    /** 文章日志队列，由 NestJS 消费后落 MongoDB 并供数仓同步 */
    public static final String ARTICLE_LOG = "article-log-queue";

    /** 任务执行记录队列，各服务投递后由 NestJS 消费落 MySQL */
    public static final String TASK_RUN_RECORD = "task-record-queue";

    /** 文章发布通知队列，由 GoZero 消费并按关注关系生成用户通知 */
    public static final String ARTICLE_NOTIFY = "article-notify-queue";

    /** 文章通知死信交换机，保存无法处理的发布事件 */
    public static final String ARTICLE_NOTIFY_DLX = "article-notify-dlx";

    /** 文章通知死信队列，供运维排查并重放失败事件 */
    public static final String ARTICLE_NOTIFY_DLQ = "article-notify-dead-letter-queue";

    /** 文章通知死信路由键 */
    public static final String ARTICLE_NOTIFY_DLQ_ROUTING_KEY = "article-notify-dead-letter";

    private RabbitQueues() {
    }
}
