from collections.abc import Callable
from functools import lru_cache
from typing import Optional

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Defaults
from app.core.middleware import get_current_user_id
from app.internal.clients import NestjsClient, SpringClient
from app.internal.services.analyze import AnalyzeService
from app.internal.tasks import (
    build_vector_sync_dependencies,
    clear_analyze_caches_manually_async,
    initialize_article_content_hash_cache_async,
    run_recorded_task,
    sync_article_vectors_manually_async,
    sync_neo4j_manually_async,
    sync_warehouse_manually_async,
    update_analyze_caches_manually_async,
)


class TaskService:
    """定时任务手动触发服务，负责把任务逻辑投递到 FastAPI 后台任务执行"""

    def __init__(
        self,
        analyze_service: AnalyzeService,
        db_factory: Callable[[], AsyncSession],
        spring_client: SpringClient,
        nestjs_client: NestjsClient,
    ) -> None:
        """注入分析服务、MySQL 会话工厂与 Spring/NestJS 客户端"""
        self._analyze_service: AnalyzeService = analyze_service
        self._db_factory: Callable[[], AsyncSession] = db_factory
        self._spring_client: SpringClient = spring_client
        self._nestjs_client: NestjsClient = nestjs_client

    def trigger_update_analyze_caches(self, background_tasks: BackgroundTasks) -> None:
        """手动触发更新分析接口缓存任务，投递到后台执行"""
        background_tasks.add_task(
            run_recorded_task,
            "analyze-cache-refresh",
            "manual",
            update_analyze_caches_manually_async,
            self._analyze_service,
            self._db_factory,
            operator_id=self._current_operator_id(),
            max_wait_seconds=Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS,
        )

    def trigger_vector_sync(self, background_tasks: BackgroundTasks) -> None:
        """手动触发向量数据库兜底对账任务，投递到后台执行"""
        background_tasks.add_task(
            run_recorded_task,
            "vector-sync",
            "manual",
            sync_article_vectors_manually_async,
            build_vector_sync_dependencies(),
            operator_id=self._current_operator_id(),
            max_wait_seconds=Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS,
        )

    def trigger_init_hash_cache(self, background_tasks: BackgroundTasks) -> None:
        """手动触发初始化文章内容 hash 缓存任务，投递到后台执行"""
        background_tasks.add_task(
            run_recorded_task,
            "article-hash-init",
            "manual",
            initialize_article_content_hash_cache_async,
            operator_id=self._current_operator_id(),
            dependencies=build_vector_sync_dependencies(),
            max_wait_seconds=Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS,
        )

    def trigger_clear_analyze_caches(self, background_tasks: BackgroundTasks) -> None:
        """手动触发清除分析相关缓存任务，投递到后台执行"""
        background_tasks.add_task(
            run_recorded_task,
            "analyze-cache-clear",
            "manual",
            clear_analyze_caches_manually_async,
            self._analyze_service,
            operator_id=self._current_operator_id(),
            max_wait_seconds=Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS,
        )

    def trigger_neo4j_sync(
        self,
        background_tasks: BackgroundTasks,
        full_sync: bool,
    ) -> None:
        """手动触发同步 MySQL 到 Neo4j 知识图谱兜底任务，投递到后台执行"""
        background_tasks.add_task(
            run_recorded_task,
            "neo4j-full-sync" if full_sync else "neo4j-sync",
            "manual",
            sync_neo4j_manually_async,
            full_sync,
            operator_id=self._current_operator_id(),
            detail={"force_full": full_sync},
            max_wait_seconds=Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS,
        )

    def trigger_warehouse_sync(self, background_tasks: BackgroundTasks) -> None:
        """手动触发 ClickHouse 数仓全表兜底同步任务，投递到后台执行"""
        background_tasks.add_task(
            run_recorded_task,
            "warehouse-sync",
            "manual",
            sync_warehouse_manually_async,
            spring_client=self._spring_client,
            nestjs_client=self._nestjs_client,
            operator_id=self._current_operator_id(),
            max_wait_seconds=Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS,
        )

    def _current_operator_id(self) -> Optional[int]:
        """读取当前请求用户 ID 作为手动任务操作人，非正数或缺失时返回 None"""
        user_id: Optional[int] = get_current_user_id()
        return user_id if user_id is not None and user_id > 0 else None


@lru_cache
def get_task_service(
    analyze_service: AnalyzeService,
    db_factory: Callable[[], AsyncSession],
    spring_client: SpringClient,
    nestjs_client: NestjsClient,
) -> TaskService:
    """获取 TaskService 单例"""
    return TaskService(analyze_service, db_factory, spring_client, nestjs_client)
