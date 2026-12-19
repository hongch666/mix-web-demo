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

    // ===== 同步任务队列 =====

    /** ES 增量同步队列，由 GoZero 消费精确同步文章 */
    public static final String ES_SYNC = "es-sync-queue";

    /** 向量库增量同步队列，由 FastAPI 消费精确同步文章向量 */
    public static final String VECTOR_SYNC = "vector-sync-queue";

    /** Neo4j 图谱增量同步队列，由 FastAPI 消费精确同步图谱 */
    public static final String NEO4J_SYNC = "neo4j-sync-queue";

    /** ClickHouse 数仓增量同步队列，由 FastAPI 消费局部刷新数仓 */
    public static final String WAREHOUSE_SYNC = "warehouse-sync-queue";

    /** 同步任务共享死信交换机 */
    public static final String SYNC_DLX = "sync-dlx";

    /** ES 同步死信队列 */
    public static final String ES_SYNC_DLQ = "es-sync-dead-letter-queue";

    /** 向量同步死信队列 */
    public static final String VECTOR_SYNC_DLQ = "vector-sync-dead-letter-queue";

    /** 图谱同步死信队列 */
    public static final String NEO4J_SYNC_DLQ = "neo4j-sync-dead-letter-queue";

    /** 数仓同步死信队列 */
    public static final String WAREHOUSE_SYNC_DLQ = "warehouse-sync-dead-letter-queue";

    /** ES 同步死信路由键 */
    public static final String ES_SYNC_DLQ_ROUTING_KEY = "es-sync-dead-letter";

    /** 向量同步死信路由键 */
    public static final String VECTOR_SYNC_DLQ_ROUTING_KEY = "vector-sync-dead-letter";

    /** 图谱同步死信路由键 */
    public static final String NEO4J_SYNC_DLQ_ROUTING_KEY = "neo4j-sync-dead-letter";

    /** 数仓同步死信路由键 */
    public static final String WAREHOUSE_SYNC_DLQ_ROUTING_KEY = "warehouse-sync-dead-letter";

    private RabbitQueues() {
    }
}
