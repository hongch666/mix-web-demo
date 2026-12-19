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
