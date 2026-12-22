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
    public static final String NOTIFICATION_EVENT = "notification-event-queue";

    // ===== 同步任务队列 =====

    /** ES 增量同步队列，由 GoZero 消费精确同步文章 */
    public static final String ES_SYNC = "es-sync-queue";

    /** 向量库增量同步队列，由 FastAPI 消费精确同步文章向量 */
    public static final String VECTOR_SYNC = "vector-sync-queue";

    /** Neo4j 图谱增量同步队列，由 FastAPI 消费精确同步图谱 */
    public static final String NEO4J_SYNC = "neo4j-sync-queue";

    /** ClickHouse 数仓增量同步队列，由 FastAPI 消费局部刷新数仓 */
    public static final String WAREHOUSE_SYNC = "warehouse-sync-queue";

    /** 禁止实例化 RabbitMQ 队列常量类 */
    private RabbitQueues() {
    }
}
