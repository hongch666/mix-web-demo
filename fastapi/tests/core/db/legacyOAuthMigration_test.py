from unittest.mock import AsyncMock

import pytest

from app.core.constants import RedisKeys, WarehouseScripts
from app.core.db import legacyOAuthMigration as migration


@pytest.mark.anyio
@pytest.mark.parametrize("legacy", [False, True])
async def test_migration_only_rebuilds_legacy_user_ods(
    monkeypatch: pytest.MonkeyPatch, legacy: bool
) -> None:
    query = AsyncMock(return_value=[(3 if legacy else 0,)])
    execute = AsyncMock()
    redis = AsyncMock()
    redis.try_lock.return_value = "lock"
    monkeypatch.setattr(migration, "execute_clickhouse_query", query)
    monkeypatch.setattr(migration, "execute_clickhouse_sql", execute)
    monkeypatch.setattr(migration, "get_redis_client", lambda: redis)

    await migration.migrate_legacy_ods_user()

    if legacy:
        assert [call.args[0] for call in execute.await_args_list] == [
            WarehouseScripts.TRUNCATE_LEGACY_OAUTH_ODS_USER,
            WarehouseScripts.RESET_LEGACY_OAUTH_ODS_USER_WATERMARK,
            WarehouseScripts.DROP_LEGACY_OAUTH_ODS_USER_COLUMNS,
        ]
        redis.unlock.assert_awaited_once_with(RedisKeys.LOCK_TASK_WAREHOUSE, "lock")
    else:
        execute.assert_not_awaited()
        redis.try_lock.assert_not_awaited()


@pytest.mark.anyio
async def test_watermark_failure_keeps_legacy_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    execute = AsyncMock(side_effect=[None, RuntimeError("同步水位更新失败")])
    redis = AsyncMock()
    redis.try_lock.return_value = "lock"
    monkeypatch.setattr(
        migration, "execute_clickhouse_query", AsyncMock(return_value=[(3,)])
    )
    monkeypatch.setattr(migration, "execute_clickhouse_sql", execute)
    monkeypatch.setattr(migration, "get_redis_client", lambda: redis)

    with pytest.raises(RuntimeError, match="同步水位更新失败"):
        await migration.migrate_legacy_ods_user()

    assert execute.await_count == 2
    redis.unlock.assert_awaited_once_with(RedisKeys.LOCK_TASK_WAREHOUSE, "lock")
