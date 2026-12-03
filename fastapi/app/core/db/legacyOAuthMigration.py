from app.core.base import Logger
from app.core.constants import Messages, RedisKeys, WarehouseScripts

from .clickhouse import execute_clickhouse_query, execute_clickhouse_sql
from .redis import get_redis_client


async def migrate_legacy_ods_user() -> None:
    """检查旧版用户 ODS，在调度器启动前完成迁移"""
    if not await _has_legacy_github_columns():
        return

    redis = get_redis_client()
    key = RedisKeys.LOCK_TASK_WAREHOUSE
    lock = await redis.try_lock(key, RedisKeys.LOCK_TASK_WAREHOUSE_EXPIRE)
    if lock is None:
        if await _has_legacy_github_columns():
            raise RuntimeError(Messages.WAREHOUSE_OAUTH_MIGRATION_LOCK_FAILED)
        return

    try:
        if not await _has_legacy_github_columns():
            return

        # 最后删除旧列。此前失败重启后仍能识别旧表并重新清理
        await execute_clickhouse_sql(WarehouseScripts.TRUNCATE_LEGACY_OAUTH_ODS_USER)
        await execute_clickhouse_sql(
            WarehouseScripts.RESET_LEGACY_OAUTH_ODS_USER_WATERMARK
        )
        await execute_clickhouse_sql(
            WarehouseScripts.DROP_LEGACY_OAUTH_ODS_USER_COLUMNS
        )
        Logger.info(Messages.WAREHOUSE_OAUTH_MIGRATION_COMPLETE)
    finally:
        await redis.unlock(key, lock)


async def _has_legacy_github_columns() -> bool:
    """检查用户 ODS 是否还有任意一列旧 GitHub 字段"""
    rows = await execute_clickhouse_query(
        WarehouseScripts.COUNT_LEGACY_OAUTH_ODS_USER_COLUMNS
    )
    return bool(rows and rows[0][0])
