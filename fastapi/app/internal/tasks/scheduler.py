import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Optional

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import Logger, spawn_tracked_background_task
from app.core.constants import Messages
from app.core.telemetry.metrics import task_duration, task_last_success, task_runs
from app.internal.clients import NestjsClient, SpringClient

from .logic.analyzeCacheTask import update_analyze_caches_async
from .logic.neo4jSyncTask import sync_mysql_to_neo4j_async
from .logic.vectorSyncTask import (
    VectorSyncDependencies,
    build_vector_sync_dependencies,
    export_article_vectors_to_postgres_async,
)
from .logic.warehouseSyncTask import sync_warehouse_async
from .taskRecord import run_recorded_task


async def _run_measured_task(
    task_name: str, task_func: Callable[[], Awaitable[Any]]
) -> Any:
    """执行定时任务并记录运行次数与耗时到 Prometheus 指标

    定时任务没有请求入口，这里手动开启一段根 span，
    让任务内所有日志都能关联到同一次执行的 trace_id
    """
    started_at: float = asyncio.get_running_loop().time()
    result: str = "success"
    tracer: trace.Tracer = trace.get_tracer(__name__)
    with tracer.start_as_current_span(f"job:{task_name}") as span:
        span.set_attribute("job.name", task_name)
        try:
            # 业务体放进独立受跟踪任务并屏蔽外层取消，调度器停机取消 job 包装层时不会杀掉在途业务，交由停机 drain 收尾
            tracked_job = spawn_tracked_background_task(
                run_recorded_task(task_name, "scheduled", task_func)
            )
            value = await asyncio.shield(tracked_job)
            task_last_success.labels(task_name).set_to_current_time()
            return value
        except asyncio.CancelledError:
            result = "cancelled"
            raise
        except Exception as error:
            result = "failure"
            span.record_exception(error)
            span.set_status(Status(StatusCode.ERROR, str(error)))
            raise
        finally:
            task_runs.labels(task_name, result).inc()
            task_duration.labels(task_name).observe(
                asyncio.get_running_loop().time() - started_at
            )


def resolve_task_enabled(task_config: Optional[dict[str, Any]] = None) -> bool:
    """
    解析定时任务开关

    task_config 为 application.yaml 中 task 段的解析结果，
    配置段缺失或未声明 enabled 时默认启用，与本地调度器既有行为保持一致
    """
    if not isinstance(task_config, dict):
        return True
    enabled: Any = task_config.get("enabled")
    if enabled is None:
        return True
    if isinstance(enabled, bool):
        return enabled
    return str(enabled).strip().lower() in {"true", "1", "yes", "on"}


def start_scheduler(
    article_mapper: Optional[Any] = None,
    user_mapper: Optional[Any] = None,
    db_factory: Optional[Callable[[], AsyncSession]] = None,
    mysql_db_factory: Optional[Callable[[], AsyncSession]] = None,
    analyze_service: Optional[Any] = None,
    nestjs_client: Optional[NestjsClient] = None,
    spring_client: Optional[SpringClient] = None,
    vector_dependencies: Optional[VectorSyncDependencies] = None,
) -> AsyncIOScheduler:
    """
    启动调度器，可把依赖注入进来（用于测试或容器式管理）
    例如：
      start_scheduler(
          article_mapper=get_article_mapper(),
          db_factory=lambda: AsyncSessionLocal()
      )
    向量同步依赖必须显式传入，未传入时才由组合根构建（会真实连接 pgvector）
    """
    scheduler: AsyncIOScheduler = AsyncIOScheduler(
        job_defaults={"coalesce": True, "max_instances": 1}
    )

    # 任务1：同步文章向量到 PostgreSQL（使用LangChain）- 增量同步模式
    sync_vector_job_func = partial(
        export_article_vectors_to_postgres_async,
        article_mapper=article_mapper,
        mysql_db_factory=mysql_db_factory,
        dependencies=vector_dependencies or build_vector_sync_dependencies(),
        enable_incremental_sync=True,  # 启用增量同步
    )
    # 每24小时执行一次
    scheduler.add_job(
        partial(_run_measured_task, "vector-sync", sync_vector_job_func),
        "interval",
        hours=24,
        id="sync_vectors",
    )

    # 任务2：更新分析接口缓存
    analyze_cache_job_func = partial(
        update_analyze_caches_async,
        analyze_service=analyze_service,
        db_factory=db_factory,
    )
    # 每10分钟执行一次，启动时立即执行一次
    scheduler.add_job(
        partial(_run_measured_task, "analyze-cache-refresh", analyze_cache_job_func),
        "interval",
        minutes=10,
        id="update_analyze_caches",
        next_run_time=datetime.now(),  # 立即执行
    )

    # 任务3：同步 MySQL 到 Neo4j 知识图谱
    neo4j_sync_job_func = partial(sync_mysql_to_neo4j_async, force_full=False)
    # 每24小时执行一次
    scheduler.add_job(
        partial(_run_measured_task, "neo4j-sync", neo4j_sync_job_func),
        "interval",
        hours=24,
        id="sync_neo4j",
    )

    # 任务4：Neo4j 知识图谱全量同步（兜底清理 MySQL 已删除数据），增量同步为避免用增量快照误删全图，不执行清理；已删除记录需靠全量同步清理
    neo4j_full_sync_job_func = partial(sync_mysql_to_neo4j_async, force_full=True)
    # 每7天执行一次
    scheduler.add_job(
        partial(_run_measured_task, "neo4j-full-sync", neo4j_full_sync_job_func),
        "interval",
        days=7,
        id="sync_neo4j_full",
    )

    # 任务5：增量同步 MySQL/MongoDB 到 ClickHouse 并刷新数仓
    warehouse_sync_job_func = partial(
        sync_warehouse_async,
        spring_client=spring_client,
        nestjs_client=nestjs_client,
    )
    # 每10分钟执行一次
    scheduler.add_job(
        partial(_run_measured_task, "warehouse-sync", warehouse_sync_job_func),
        "interval",
        minutes=10,
        id="sync_clickhouse_warehouse",
        start_date=datetime.now() + timedelta(minutes=1),
    )

    scheduler.start()
    Logger.info(Messages.SCHEDULER_STARTED)
    Logger.info(Messages.SCHEDULER_VECTOR_SYNC_MESSAGE)
    Logger.info(Messages.SCHEDULER_ANALYZE_CACHE_UPDATE_MESSAGE)
    Logger.info(Messages.SCHEDULER_NEO4J_SYNC_MESSAGE)
    Logger.info(Messages.SCHEDULER_WAREHOUSE_SYNC_MESSAGE)
    return scheduler
