class RabbitQueues:
    """RabbitMQ 队列名常量，生产方与消费方必须保持一致"""

    # ===== 日志队列 =====

    API_LOG: str = "api-log-queue"
    """API 请求日志队列，各服务投递后由 NestJS 消费落 MongoDB 并同步数仓"""

    # ===== 任务记录队列 =====

    TASK_RUN_RECORD: str = "task-record-queue"
    """任务执行记录队列，各服务投递后由 NestJS 消费落 MySQL"""

    # ===== 同步任务队列 =====

    VECTOR_SYNC: str = "vector-sync-queue"
    """向量增量同步队列，Spring 发布事件后由 FastAPI 消费精确同步文章向量"""

    NEO4J_SYNC: str = "neo4j-sync-queue"
    """Neo4j 图谱增量同步队列，Spring 发布事件后由 FastAPI 消费精确同步图谱"""

    WAREHOUSE_SYNC: str = "warehouse-sync-queue"
    """ClickHouse 数仓增量同步队列，Spring 发布事件后由 FastAPI 消费局部刷新数仓"""

    SYNC_DLX: str = "sync-dlx"
    """同步任务共享死信交换机"""

    VECTOR_SYNC_DLQ: str = "vector-sync-dead-letter-queue"
    """向量同步死信队列"""

    NEO4J_SYNC_DLQ: str = "neo4j-sync-dead-letter-queue"
    """图谱同步死信队列"""

    WAREHOUSE_SYNC_DLQ: str = "warehouse-sync-dead-letter-queue"
    """数仓同步死信队列"""

    VECTOR_SYNC_DLQ_ROUTING_KEY: str = "vector-sync-dead-letter"
    """向量同步死信路由键"""

    NEO4J_SYNC_DLQ_ROUTING_KEY: str = "neo4j-sync-dead-letter"
    """图谱同步死信路由键"""

    WAREHOUSE_SYNC_DLQ_ROUTING_KEY: str = "warehouse-sync-dead-letter"
    """数仓同步死信路由键"""
