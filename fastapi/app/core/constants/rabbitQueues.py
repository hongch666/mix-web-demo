class RabbitQueues:
    """RabbitMQ 队列名常量，生产方与消费方必须保持一致"""

    # ===== 日志队列 =====

    API_LOG: str = "api-log-queue"
    """API 请求日志队列，各服务投递后由 NestJS 消费落 MongoDB 并同步数仓"""

    # ===== 任务记录队列 =====

    TASK_RUN_RECORD: str = "task-record-queue"
    """任务执行记录队列，各服务投递后由 NestJS 消费落 MySQL"""
