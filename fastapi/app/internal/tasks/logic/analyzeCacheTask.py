import asyncio
import traceback
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import Logger, manual_task_lock, task_lock_context
from app.core.constants import Defaults, Messages, RedisKeys
from app.core.db import get_redis_client


async def update_analyze_caches_manually_async(
    analyze_service: Any,
    db_factory: Callable[[], AsyncSession],
    max_wait_seconds: Optional[float] = None,
) -> None:
    """使用请求注入的分析服务执行手动缓存更新，进程串行加有限等待分布式锁"""
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_ANALYZE_CACHE
    async with manual_task_lock(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
        max_wait_seconds=max_wait_seconds,
    ):
        await _update_analyze_caches_async(analyze_service, db_factory)


async def clear_analyze_caches_manually_async(
    analyze_service: Any,
    max_wait_seconds: Optional[float] = None,
) -> None:
    """手动清除分析缓存，进程串行加有限等待分布式锁"""
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_ANALYZE_CACHE
    async with manual_task_lock(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
        max_wait_seconds=max_wait_seconds,
    ):
        await analyze_service.clear_analyze_caches()


async def _update_analyze_caches_async(
    analyze_service: Optional[Any] = None,
    db_factory: Optional[Callable[[], AsyncSession]] = None,
) -> None:
    """并发刷新 5 路独立分析缓存，每路使用独占会话并隔离单路异常"""

    if analyze_service is None:
        Logger.warning(Messages.UPDATE_ANALYZE_CACHES_ANALYZE_SERVICE_NONE_MESSAGE)
        return

    async def refresh(
        label: str,
        start_message: str,
        success_message: str,
        call: Callable[[Optional[AsyncSession]], Awaitable[Any]],
        needs_db: bool,
    ) -> None:
        """执行单路缓存刷新并在结束时关闭该路独占的数据库会话"""
        db: Optional[AsyncSession] = None
        try:
            Logger.info(start_message)
            if needs_db and db_factory:
                db = db_factory()
            await call(db)
            Logger.info(success_message)
        except Exception as e:
            Logger.error(Messages.ANALYZE_CACHE_UPDATE_FAILED(label, e))
            Logger.debug(traceback.format_exc())
        finally:
            if db is not None:
                with suppress(Exception):
                    await db.close()

    try:
        Logger.info(Messages.UPDATE_ANALYZE_CACHES_START_MESSAGE)
        await asyncio.gather(
            refresh(
                Messages.ANALYZE_CACHE_LABEL_TOP10,
                Messages.UPDATE_ANALYZE_CACHES_TOP10_START_MESSAGE,
                Messages.UPDATE_ANALYZE_CACHES_TOP10_SUCCESS_MESSAGE,
                analyze_service.get_top10_articles_service,
                True,
            ),
            refresh(
                Messages.ANALYZE_CACHE_LABEL_WORDCLOUD,
                Messages.UPDATE_ANALYZE_CACHES_WORDCLOUD_START_MESSAGE,
                Messages.UPDATE_ANALYZE_CACHES_WORDCLOUD_SUCCESS_MESSAGE,
                lambda _db: analyze_service.get_wordcloud_service_sf(),
                False,
            ),
            refresh(
                Messages.ANALYZE_CACHE_LABEL_STATISTICS,
                Messages.UPDATE_ANALYZE_CACHES_STATISTICS_START_MESSAGE,
                Messages.UPDATE_ANALYZE_CACHES_STATISTICS_SUCCESS_MESSAGE,
                analyze_service.get_article_statistics_service,
                True,
            ),
            refresh(
                Messages.ANALYZE_CACHE_LABEL_CATEGORY_STATISTICS,
                Messages.UPDATE_ANALYZE_CACHES_CATEGORY_STATISTICS_START_MESSAGE,
                Messages.UPDATE_ANALYZE_CACHES_CATEGORY_STATISTICS_SUCCESS_MESSAGE,
                analyze_service.get_category_article_count_service,
                True,
            ),
            refresh(
                Messages.ANALYZE_CACHE_LABEL_MONTHLY_STATISTICS,
                Messages.UPDATE_ANALYZE_CACHES_MONTHLY_STATISTICS_START_MESSAGE,
                Messages.UPDATE_ANALYZE_CACHES_MONTHLY_STATISTICS_SUCCESS_MESSAGE,
                analyze_service.get_monthly_publish_count_service,
                True,
            ),
            return_exceptions=True,
        )
        Logger.info(Messages.UPDATE_ANALYZE_CACHES_COMPLETE_MESSAGE)

    except Exception as e:
        Logger.error(Messages.ANALYZE_CACHE_TASK_FAILED(e))
        Logger.debug(traceback.format_exc())


async def update_analyze_caches_async(
    analyze_service: Optional[Any] = None,
    db_factory: Optional[Callable[[], AsyncSession]] = None,
) -> None:
    """更新分析接口缓存，使用 Redis 分布式锁保证多实例部署时只有一个实例执行"""
    lock_key: str = RedisKeys.LOCK_TASK_ANALYZE_CACHE
    lock_expire: int = RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE

    # 统一按先本地后 Redis 顺序非阻塞抢锁，抢不到立即跳过
    redis_client = get_redis_client()
    async with task_lock_context(
        redis_client,
        lock_key,
        lock_expire,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
        scheduled=True,
    ) as acquired:
        if not acquired:
            return
        await _update_analyze_caches_async(analyze_service, db_factory)
