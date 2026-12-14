import traceback
from collections.abc import Callable
from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import Logger, distributed_lock_waiting, task_serial_locks
from app.core.constants import Defaults, Messages, RedisKeys
from app.core.db import get_redis_client


async def update_analyze_caches_manually_async(
    analyze_service: Any, db_factory: Callable[[], AsyncSession]
) -> None:
    """使用请求注入的分析服务执行手动缓存更新，使用 Redis 分布式锁等待前一个任务完成"""
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_ANALYZE_CACHE
    async with distributed_lock_waiting(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
    ):
        await _update_analyze_caches_async(analyze_service, db_factory)


async def clear_analyze_caches_manually_async(analyze_service: Any) -> None:
    """手动清除分析缓存，使用 Redis 分布式锁等待前一个分析缓存任务完成"""
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_ANALYZE_CACHE
    async with distributed_lock_waiting(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
    ):
        await analyze_service.clear_analyze_caches()


async def _update_analyze_caches_async(
    analyze_service: Optional[Any] = None,
    db_factory: Optional[Callable[[], AsyncSession]] = None,
) -> None:
    """
    更新分析接口的所有缓存

    调用的 service 函数包括:
    1. get_top10_articles_service - 前10篇文章
    2. get_wordcloud_service - 词云图
    3. get_article_statistics_service - 文章统计信息
    4. get_category_article_count_service - 按分类统计文章数量
    5. get_monthly_publish_count_service - 月度文章发布统计

    Args:
        analyze_service: AnalyzeService 实例
        db_factory: 获取数据库连接的工厂函数
    """
    if analyze_service is None:
        Logger.warning(Messages.UPDATE_ANALYZE_CACHES_ANALYZE_SERVICE_NONE_MESSAGE)
        return

    db: Optional[AsyncSession] = None
    try:
        # 获取数据库连接
        if db_factory:
            db = db_factory()

        Logger.info(Messages.UPDATE_ANALYZE_CACHES_START_MESSAGE)

        # 1. 更新前10篇文章缓存
        try:
            Logger.info(Messages.UPDATE_ANALYZE_CACHES_TOP10_START_MESSAGE)
            await analyze_service.get_top10_articles_service(db)
            Logger.info(Messages.UPDATE_ANALYZE_CACHES_TOP10_SUCCESS_MESSAGE)
        except Exception as e:
            Logger.error(
                Messages.ANALYZE_CACHE_UPDATE_FAILED(
                    Messages.ANALYZE_CACHE_LABEL_TOP10, e
                )
            )
            Logger.debug(traceback.format_exc())

        # 2. 更新词云图缓存
        try:
            Logger.info(Messages.UPDATE_ANALYZE_CACHES_WORDCLOUD_START_MESSAGE)
            await analyze_service.get_wordcloud_service()
            Logger.info(Messages.UPDATE_ANALYZE_CACHES_WORDCLOUD_SUCCESS_MESSAGE)
        except Exception as e:
            Logger.error(
                Messages.ANALYZE_CACHE_UPDATE_FAILED(
                    Messages.ANALYZE_CACHE_LABEL_WORDCLOUD, e
                )
            )
            Logger.debug(traceback.format_exc())

        # 3. 更新文章统计信息缓存
        try:
            Logger.info(Messages.UPDATE_ANALYZE_CACHES_STATISTICS_START_MESSAGE)
            await analyze_service.get_article_statistics_service(db)
            Logger.info(Messages.UPDATE_ANALYZE_CACHES_STATISTICS_SUCCESS_MESSAGE)
        except Exception as e:
            Logger.error(
                Messages.ANALYZE_CACHE_UPDATE_FAILED(
                    Messages.ANALYZE_CACHE_LABEL_STATISTICS, e
                )
            )
            Logger.debug(traceback.format_exc())

        # 4. 更新按分类统计文章数量缓存
        try:
            Logger.info(
                Messages.UPDATE_ANALYZE_CACHES_CATEGORY_STATISTICS_START_MESSAGE
            )
            await analyze_service.get_category_article_count_service(db)
            Logger.info(
                Messages.UPDATE_ANALYZE_CACHES_CATEGORY_STATISTICS_SUCCESS_MESSAGE
            )
        except Exception as e:
            Logger.error(
                Messages.ANALYZE_CACHE_UPDATE_FAILED(
                    Messages.ANALYZE_CACHE_LABEL_CATEGORY_STATISTICS, e
                )
            )
            Logger.debug(traceback.format_exc())

        # 5. 更新月度文章发布统计缓存
        try:
            Logger.info(Messages.UPDATE_ANALYZE_CACHES_MONTHLY_STATISTICS_START_MESSAGE)
            await analyze_service.get_monthly_publish_count_service(db)
            Logger.info(
                Messages.UPDATE_ANALYZE_CACHES_MONTHLY_STATISTICS_SUCCESS_MESSAGE
            )
        except Exception as e:
            Logger.error(
                Messages.ANALYZE_CACHE_UPDATE_FAILED(
                    Messages.ANALYZE_CACHE_LABEL_MONTHLY_STATISTICS, e
                )
            )
            Logger.debug(traceback.format_exc())

        Logger.info(Messages.UPDATE_ANALYZE_CACHES_COMPLETE_MESSAGE)

    except Exception as e:
        Logger.error(Messages.ANALYZE_CACHE_TASK_FAILED(e))
        Logger.debug(traceback.format_exc())
    finally:
        # 关闭数据库连接
        if db:
            try:
                await db.close()
            except Exception as close_e:
                Logger.debug(Messages.DATABASE_CONNECTION_CLOSE_FAILED(close_e))


async def update_analyze_caches_async(
    analyze_service: Optional[Any] = None,
    db_factory: Optional[Callable[[], AsyncSession]] = None,
) -> None:
    """更新分析接口缓存，使用 Redis 分布式锁保证多实例部署时只有一个实例执行"""
    lock_key: str = RedisKeys.LOCK_TASK_ANALYZE_CACHE
    lock_expire: int = RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE

    # 尝试获取分布式锁
    redis_client = get_redis_client()
    lock_value: Optional[str] = await redis_client.try_lock(lock_key, lock_expire)
    if lock_value is None:
        Logger.info(Messages.REDIS_LOCK_ACQUIRE_FAIL_MESSAGE(lock_key))
        return
    Logger.info(Messages.REDIS_LOCK_ACQUIRE_SUCCESS_MESSAGE(lock_key))

    try:
        async with task_serial_locks.locked(lock_key):
            await _update_analyze_caches_async(analyze_service, db_factory)
    finally:
        released: bool = await redis_client.unlock(lock_key, lock_value)
        if released:
            Logger.info(Messages.REDIS_LOCK_RELEASE_SUCCESS_MESSAGE(lock_key))
        else:
            Logger.info(Messages.REDIS_LOCK_RELEASE_FAIL_MESSAGE(lock_key))
