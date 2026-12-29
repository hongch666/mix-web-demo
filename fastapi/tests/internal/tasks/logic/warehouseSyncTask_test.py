from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.base import DistributedLockTimeoutError, Logger
from app.core.constants import Defaults, RedisKeys

from app.internal.tasks.logic import warehouseSyncTask as task


class FakeRedisClient:
    def __init__(self, lock_value: str | None = "lock-value") -> None:
        self.lock_value = lock_value
        self.try_lock = AsyncMock(return_value=lock_value)
        self.unlock = AsyncMock(return_value=True)


# Spring 客户端缺失时直接返回且不获取 Redis
@pytest.mark.anyio
async def test_sync_warehouse_returns_when_spring_client_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    get_redis = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", get_redis)

    await task.sync_warehouse_async(None)

    get_redis.assert_not_called()


# 未获取到分布式锁时跳过数仓同步且不释放锁
@pytest.mark.anyio
async def test_sync_warehouse_skips_when_lock_is_not_acquired(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient(None)
    sync = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_sync_warehouse", sync)

    await task.sync_warehouse_async(AsyncMock())

    sync.assert_not_awaited()
    redis_client.unlock.assert_not_awaited()


# 同步抛错时向上抛出并仍释放分布式锁
@pytest.mark.anyio
async def test_sync_warehouse_releases_lock_after_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    sync = AsyncMock(side_effect=RuntimeError("sync failed"))
    spring_client = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_sync_warehouse", sync)

    with pytest.raises(RuntimeError, match="sync failed"):
        await task.sync_warehouse_async(spring_client)

    redis_client.unlock.assert_awaited_once_with(
        task.RedisKeys.LOCK_TASK_WAREHOUSE, "lock-value"
    )


# 多页数据全部写入成功后才推进该源的数仓水位
@pytest.mark.anyio
async def test_remote_source_advances_watermark_only_after_all_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    initial = datetime(2026, 1, 1, 0, 0, 0)
    upper = datetime(2026, 1, 2, 0, 0, 0)
    spring_client = AsyncMock()
    spring_client.sync_warehouse_data.side_effect = [
        {
            "list": [{"id": 1, "title": "first"}],
            "upper_watermark": "2026-01-02 00:00:00",
            "has_more": True,
        },
        {
            "list": [{"id": 2, "title": "second"}],
            "upper_watermark": "2026-01-02 00:00:00",
            "has_more": False,
        },
    ]
    insert_rows = AsyncMock()
    write_watermark = AsyncMock()
    monkeypatch.setattr(task, "_read_watermark", AsyncMock(return_value=initial))
    monkeypatch.setattr(task, "_insert_rows", insert_rows)
    monkeypatch.setattr(task, "_write_watermark", write_watermark)
    monkeypatch.setitem(task.REMOTE_MODELS, "ods_articles", object)

    await task._sync_remote_source(
        spring_client,
        "ods_articles",
        "articles",
        ("id", "title"),
    )

    assert spring_client.sync_warehouse_data.await_count == 2
    assert insert_rows.await_count == 2
    write_watermark.assert_awaited_once_with("ods_articles", upper)


# MySQL 快照表即使无脏分区也返回有变更标记
@pytest.mark.anyio
async def test_remote_source_reports_change_flag_for_snapshot_tables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # MySQL 源表不产生脏分区，但需要返回"有变更"以驱动快照表刷新
    spring_client = AsyncMock()
    spring_client.sync_warehouse_data.return_value = {
        "list": [{"id": 1, "name": "alice"}],
        "upper_watermark": "2026-01-02 00:00:00",
        "has_more": False,
    }
    monkeypatch.setattr(
        task,
        "_read_watermark",
        AsyncMock(return_value=datetime(2026, 1, 1, 0, 0, 0)),
    )
    monkeypatch.setattr(task, "_insert_rows", AsyncMock())
    monkeypatch.setattr(task, "_write_watermark", AsyncMock())
    monkeypatch.setitem(task.REMOTE_MODELS, "ods_user", object)

    changed, partitions = await task._sync_remote_source(
        spring_client, "ods_user", "user", ("id", "name")
    )

    assert changed is True
    assert partitions == set()


# 源表无增量数据时返回无变更且无脏分区
@pytest.mark.anyio
async def test_remote_source_reports_no_change_when_no_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spring_client = AsyncMock()
    spring_client.sync_warehouse_data.return_value = {"list": [], "has_more": False}
    monkeypatch.setattr(
        task, "_read_watermark", AsyncMock(return_value=datetime(2026, 1, 1))
    )
    monkeypatch.setattr(task, "_insert_rows", AsyncMock())
    monkeypatch.setitem(task.REMOTE_MODELS, "ods_user", object)

    changed, partitions = await task._sync_remote_source(
        spring_client, "ods_user", "user", ("id", "name")
    )

    assert changed is False
    assert partitions == set()


# 单页写入失败时抛出异常且不推进水位
@pytest.mark.anyio
async def test_remote_source_does_not_advance_watermark_when_page_insert_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spring_client = AsyncMock()
    spring_client.sync_warehouse_data.return_value = {
        "list": [{"id": 1, "title": "first"}],
        "upper_watermark": "2026-01-02 00:00:00",
        "has_more": False,
    }
    monkeypatch.setattr(
        task,
        "_read_watermark",
        AsyncMock(return_value=datetime(2026, 1, 1, 0, 0, 0)),
    )
    monkeypatch.setattr(
        task, "_insert_rows", AsyncMock(side_effect=RuntimeError("insert failed"))
    )
    write_watermark = AsyncMock()
    monkeypatch.setattr(task, "_write_watermark", write_watermark)
    monkeypatch.setitem(task.REMOTE_MODELS, "ods_articles", object)

    with pytest.raises(RuntimeError, match="insert failed"):
        await task._sync_remote_source(
            spring_client,
            "ods_articles",
            "articles",
            ("id", "title"),
        )

    write_watermark.assert_not_awaited()


# 按日志月份把脏数据聚合为 202609 与 202610 两个分区
@pytest.mark.anyio
async def test_collect_dirty_partitions_groups_by_month() -> None:
    items = [
        {"created_at": "2026-09-01 10:00:00"},
        {"created_at": "2026-09-30 23:59:59"},
        {"created_at": "2026-10-01 00:00:00"},
    ]
    partitions = task._collect_dirty_partitions("ods_article_log", items)
    assert partitions == {"202609", "202610"}


# 未登记日期字段的源表不产生脏分区
@pytest.mark.anyio
async def test_collect_dirty_partitions_ignores_unregistered_source() -> None:
    # ods_articles 不在 SOURCE_DIRTY_DATE_FIELD 中，不产生脏分区
    items = [{"update_at": "2026-09-01 10:00:00"}]
    assert task._collect_dirty_partitions("ods_articles", items) == set()


# 空值不产生脏分区，非空非法日期抛出 ValueError
@pytest.mark.anyio
async def test_collect_dirty_partitions_skips_empty_and_rejects_invalid_dates() -> None:
    """验证空日期跳过脏分区而非空非法日期抛错"""
    items = [
        {"created_at": None},
        {"created_at": ""},
        {"created_at": "   "},
    ]
    assert task._collect_dirty_partitions("ods_article_log", items) == set()
    with pytest.raises(ValueError, match="非法时间格式"):
        task._collect_dirty_partitions(
            "ods_article_log", [{"created_at": "Thu Dec 24 2026 10:00:00 GMT+0800"}]
        )


def test_parse_watermark_valid_iso_and_empty_compatibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证合法 ISO 正常解析，None 与空白字符串兼容返回纪元时间"""
    error_log = Mock()
    monkeypatch.setattr(Logger, "error", error_log)
    parsed = task._parse_watermark("2026-09-01T10:30:00Z")
    assert parsed == datetime(2026, 9, 1, 10, 30, 0)
    assert task._parse_watermark(None) == task.WarehouseScripts.EPOCH_DATETIME
    assert task._parse_watermark("") == task.WarehouseScripts.EPOCH_DATETIME
    assert task._to_datetime("") == task.WarehouseScripts.EPOCH_DATETIME
    assert task._to_datetime("   ") == task.WarehouseScripts.EPOCH_DATETIME
    error_log.assert_not_called()


def test_parse_watermark_invalid_non_empty_logs_and_raises_without_epoch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证非空非 ISO 时间记录截断后的原始值并抛 ValueError，绝不返回 1970"""
    error_log = Mock()
    monkeypatch.setattr(Logger, "error", error_log)
    raw = "Thu Dec 24 2026 10:00:00 GMT+0800 " + "x" * 200
    with pytest.raises(ValueError):
        task._parse_watermark(raw)
    with pytest.raises(ValueError):
        task._to_datetime(raw)
    assert error_log.call_count == 2
    logged = error_log.call_args_list[0].args[0]
    assert "非法时间格式" in logged
    assert len(logged) < 200


@pytest.mark.anyio
async def test_sync_remote_source_invalid_datetime_aborts_before_insert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 ODS 行存在非空非法时间时在任何 ClickHouse 写入与水位推进前失败"""
    insert_rows = AsyncMock()
    write_watermark = AsyncMock()
    monkeypatch.setattr(task, "_insert_rows", insert_rows)
    monkeypatch.setattr(task, "_write_watermark", write_watermark)
    monkeypatch.setattr(
        task, "_read_watermark", AsyncMock(return_value=datetime(2026, 1, 1))
    )
    spring_client = AsyncMock()
    spring_client.sync_warehouse_data.return_value = {
        "list": [{"id": 1, "create_time": "not-an-iso-time"}],
        "upper_watermark": "2026-01-02 00:00:00",
        "has_more": False,
    }

    with pytest.raises(ValueError, match="非法时间格式"):
        await task._sync_remote_source(
            spring_client, "ods_articles", "articles", ["id", "create_time"]
        )
    insert_rows.assert_not_awaited()
    write_watermark.assert_not_awaited()


@pytest.mark.anyio
async def test_sync_warehouse_reraises_value_error_even_when_raise_errors_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证派生层阶段遇到非法时间 ValueError 时即使默认配置也向上抛出使任务标记失败"""
    refresh_warehouse = AsyncMock()
    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(
        task, "_purge_deleted_resources", AsyncMock(return_value=(set(), set()))
    )
    monkeypatch.setattr(task, "_refresh_warehouse", refresh_warehouse)
    monkeypatch.setattr(
        task, "_sync_remote_source", AsyncMock(return_value=(False, set()))
    )

    async def boom(*args: Any, **kwargs: Any) -> None:
        """抛出非法时间 ValueError 模拟日志解析失败"""
        raise ValueError("非法时间格式: 'bad'")

    monkeypatch.setattr(task, "_sync_article_logs", boom)
    monkeypatch.setattr(task, "_sync_api_logs", AsyncMock(return_value=(False, set())))

    with pytest.raises(ValueError, match="非法时间格式"):
        await task._sync_warehouse(AsyncMock(), AsyncMock(), raise_errors=False)
    refresh_warehouse.assert_not_awaited()


# 脏分区对 6 张分区表各执行一次 DROP 与一次 INSERT
@pytest.mark.anyio
async def test_refresh_partitions_rebuilds_each_dirty_partition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append((sql, parameters))

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)

    await task._refresh_partitions({"202609"})

    # 6 张分区表，每张对 202609 分区执行一次 DROP + 一次 INSERT
    drop_calls = [c for c in executed if "DROP PARTITION" in c[0]]
    insert_calls = [c for c in executed if "INSERT" in c[0]]
    assert len(drop_calls) == 6
    assert len(insert_calls) == 6
    assert all(call[0].endswith("202609") for call in drop_calls)
    assert all(call[1] == {"partition": "202609"} for call in insert_calls)


# 分区刷新按 6 张表的依赖顺序依次执行
@pytest.mark.anyio
async def test_refresh_partitions_preserves_dependency_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table_order: list[str] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        if "DROP PARTITION" in sql:
            # 从 ALTER TABLE warehouse.<table> DROP PARTITION 中提取表名
            table_order.append(sql.split(".")[1].split(" ")[0])

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)

    await task._refresh_partitions({"202609"})

    expected = [
        "dwd_user_action",
        "dwd_api_call",
        "dws_article_day",
        "dws_user_day",
        "dws_api_day",
        "ads_user_day",
    ]
    assert table_order == expected


# 某表分区缺失导致 DROP 报错时不中断其余 6 张表的 INSERT
@pytest.mark.anyio
async def test_refresh_partitions_continues_when_partition_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 某张表没有该分区时 DROP 会报错，不应中断后续表的刷新
    inserted: list[tuple[str, dict | None]] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        if "DROP PARTITION" in sql:
            raise RuntimeError("partition not found")
        inserted.append((sql, parameters))

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)

    await task._refresh_partitions({"202609"})

    # 6 张分区表的 INSERT 仍全部执行
    assert len(inserted) == 6
    assert all(call[1] == {"partition": "202609"} for call in inserted)


# 各源均无变更且无脏分区时不触发数仓刷新
@pytest.mark.anyio
async def test_sync_warehouse_skips_refresh_when_nothing_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spring_client = AsyncMock()
    # 8 个远端源都无新增数据，既无脏分区也无快照变更
    monkeypatch.setattr(
        task, "_sync_remote_source", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(
        task, "_sync_article_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "_sync_api_logs", AsyncMock(return_value=(False, set())))
    monkeypatch.setattr(
        task, "_purge_expired_api_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(
        task, "_sync_log_deletions", AsyncMock(return_value=(set(), set()))
    )
    refresh = AsyncMock()
    monkeypatch.setattr(task, "_refresh_warehouse", refresh)

    await task._sync_warehouse(spring_client, AsyncMock())

    refresh.assert_not_awaited()


# 存在脏分区时按分区刷新且不刷新快照表
@pytest.mark.anyio
async def test_sync_warehouse_refreshes_when_dirty_partitions_exist(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spring_client = AsyncMock()
    monkeypatch.setattr(
        task,
        "_sync_remote_source",
        AsyncMock(return_value=(False, {"202609"})),
    )
    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(
        task, "_sync_article_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "_sync_api_logs", AsyncMock(return_value=(False, set())))
    monkeypatch.setattr(
        task, "_purge_expired_api_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(
        task, "_sync_log_deletions", AsyncMock(return_value=(set(), set()))
    )
    refresh = AsyncMock()
    monkeypatch.setattr(task, "_refresh_warehouse", refresh)

    await task._sync_warehouse(spring_client, AsyncMock())

    refresh.assert_awaited_once_with({"202609"}, set())


# MySQL 源有变更时即使无脏分区也按变更源表刷新快照表
@pytest.mark.anyio
async def test_sync_warehouse_refreshes_snapshots_when_mysql_source_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # MySQL 源表只影响快照表，没有脏分区也必须刷新，且只登记本次有增量的源表
    spring_client = AsyncMock()

    async def fake_remote_source(
        spring_client: object, table_name: str, resource: str, columns: tuple[str, ...]
    ) -> tuple[bool, set[str]]:
        return (table_name == "ods_user", set())

    monkeypatch.setattr(task, "_sync_remote_source", fake_remote_source)
    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(
        task, "_sync_article_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "_sync_api_logs", AsyncMock(return_value=(False, set())))
    monkeypatch.setattr(
        task, "_purge_expired_api_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(
        task, "_sync_log_deletions", AsyncMock(return_value=(set(), set()))
    )
    refresh = AsyncMock()
    monkeypatch.setattr(task, "_refresh_warehouse", refresh)

    await task._sync_warehouse(spring_client, AsyncMock())

    refresh.assert_awaited_once_with(set(), {"ods_user"})


# 源表映射到快照表的闭包只保留受影响的表
def test_resolve_affected_snapshots_filters_unrelated_tables() -> None:
    assert task._resolve_affected_snapshots({"ods_user"}) == {
        "dim_user",
        "ads_top10_articles",
        "ads_user_stats",
    }


# 变更经由分区表传导到依赖分区表结果的 ADS 快照表
def test_resolve_affected_snapshots_propagates_through_partitioned_tables() -> None:
    assert task._resolve_affected_snapshots({"ods_api_log"}) == {
        "ads_api_average_speed",
        "ads_api_called_count",
    }


# 无对应下游的源表不产生任何快照表重建
def test_resolve_affected_snapshots_ignores_unknown_source() -> None:
    assert task._resolve_affected_snapshots({"ods_unknown"}) == set()


# 仅点赞变更时只重建依赖 dwd_user_action 的 ADS 快照表
@pytest.mark.anyio
async def test_refresh_warehouse_rebuilds_only_affected_snapshots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[str] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append(sql)

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)

    await task._refresh_warehouse(set(), {"ods_likes"})

    assert [sql for sql in executed if sql.startswith("TRUNCATE")] == [
        "TRUNCATE TABLE warehouse.ads_platform_stats",
        "TRUNCATE TABLE warehouse.ads_user_view_articles",
        "TRUNCATE TABLE warehouse.ads_user_stats",
    ]


# 上游维度变更沿依赖链级联重建，未受影响的快照表不动
@pytest.mark.anyio
async def test_refresh_warehouse_cascades_through_dependency_chain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[str] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append(sql)

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)

    await task._refresh_warehouse(set(), {"ods_sub_category"})

    truncated = [sql for sql in executed if sql.startswith("TRUNCATE")]
    assert "TRUNCATE TABLE warehouse.dim_category" in truncated
    assert "TRUNCATE TABLE warehouse.dwd_article_event" in truncated
    assert "TRUNCATE TABLE warehouse.ads_category_stats" in truncated
    assert "TRUNCATE TABLE warehouse.ads_user_stats" in truncated
    assert "TRUNCATE TABLE warehouse.dim_user" not in truncated
    assert "TRUNCATE TABLE warehouse.ads_api_average_speed" not in truncated
    assert "TRUNCATE TABLE warehouse.ads_search_keywords" not in truncated


# 分区表刷新固定夹在上游与下游快照表之间
@pytest.mark.anyio
async def test_refresh_warehouse_orders_snapshots_around_partitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []
    captured: list[tuple[tuple[tuple[str, str], ...], set[str]]] = []

    async def fake_snapshot(
        steps: tuple[tuple[str, str], ...], affected: set[str]
    ) -> None:
        captured.append((steps, affected))
        order.append("snapshot")

    async def fake_partitions(dirty_partitions: set[str]) -> None:
        order.append("partitions")

    monkeypatch.setattr(task, "_refresh_snapshot_tables", fake_snapshot)
    monkeypatch.setattr(task, "_refresh_partitions", fake_partitions)

    await task._refresh_warehouse({"202609"}, {"ods_likes"})

    assert order == ["snapshot", "partitions", "snapshot"]
    assert captured[0][0] == task.WarehouseScripts.UPSTREAM_SNAPSHOT_STEPS
    assert captured[1][0] == task.WarehouseScripts.DOWNSTREAM_SNAPSHOT_STEPS
    assert (
        captured[0][1]
        == captured[1][1]
        == {
            "ads_platform_stats",
            "ads_user_view_articles",
            "ads_user_stats",
        }
    )


# 指定资源时只同步该源表，实现表粒度精确同步
@pytest.mark.anyio
async def test_sync_warehouse_filters_sources_by_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    synced: list[str] = []

    async def fake_remote_source(
        spring_client: object, table_name: str, resource: str, columns: tuple[str, ...]
    ) -> tuple[bool, set[str]]:
        synced.append(resource)
        return (False, set())

    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(task, "_sync_remote_source", fake_remote_source)

    await task._sync_warehouse(AsyncMock(), None, {"articles"})

    assert synced == ["articles"]


# 日志表只由全量同步刷新，实时事件触发时跳过
def test_should_sync_log_sources() -> None:
    assert task._should_sync_log_sources(None) is True
    assert task._should_sync_log_sources({"articles"}) is False
    assert task._should_sync_log_sources({"comments"}) is False
    assert task._should_sync_log_sources({"category"}) is False


# 数仓同步按资源名透传到同步函数
@pytest.mark.anyio
async def test_sync_warehouse_async_forwards_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    sync = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_sync_warehouse", sync)

    await task.sync_warehouse_async(AsyncMock(), None, ["comments"])

    sync.assert_awaited_once()
    assert sync.await_args.args[2] == {"comments"}


# 手动数仓同步通过 Redis 分布式锁串行执行并释放锁
@pytest.mark.anyio
async def test_sync_warehouse_manually_acquires_and_releases_redis_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    sync = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_sync_warehouse", sync)
    spring_client = AsyncMock()
    await task.sync_warehouse_manually_async(spring_client, None)

    sync.assert_awaited_once_with(spring_client, None)
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_WAREHOUSE, RedisKeys.LOCK_TASK_WAREHOUSE_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_WAREHOUSE, "lock-value"
    )


# MQ 数仓事件按资源名与事件列表精确同步，失败向上抛出供消费重试
@pytest.mark.anyio
async def test_sync_warehouse_event_forwards_resource_and_event(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    sync = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_sync_warehouse", sync)
    spring_client = AsyncMock()
    nestjs_client = AsyncMock()
    event = {"resource": "category", "change_type": "delete", "ids": [19]}

    await task.sync_warehouse_event_async(spring_client, nestjs_client, event)

    sync.assert_awaited_once_with(
        spring_client,
        nestjs_client,
        {"category"},
        [event],
        raise_errors=True,
    )
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_WAREHOUSE, RedisKeys.LOCK_TASK_WAREHOUSE_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_WAREHOUSE, "lock-value"
    )


# 数仓没有超过保留期的日志时不执行任何删除
@pytest.mark.anyio
async def test_purge_expired_api_logs_skips_when_nothing_expired(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    partitions = AsyncMock(return_value=[])
    execute = AsyncMock()
    monkeypatch.setattr(task, "_expired_api_log_partitions", partitions)
    monkeypatch.setattr(task, "execute_clickhouse_sql", execute)

    purged, dirty = await task._purge_expired_api_logs(datetime(2026, 11, 15, 2, 0, 0))

    assert purged is False
    assert dirty == set()
    execute.assert_not_awaited()


# 整月过期的分区直接 DROP，跨过截止点的边界月份按截止点精确删除
@pytest.mark.anyio
async def test_purge_expired_api_logs_drops_whole_months_and_deletes_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[tuple[str, dict | None]] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append((sql, parameters))

    monkeypatch.setattr(
        task,
        "_expired_api_log_partitions",
        AsyncMock(return_value=["202606", "202607", "202608"]),
    )
    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)

    purged, dirty = await task._purge_expired_api_logs(datetime(2026, 11, 15, 2, 0, 0))

    assert purged is True
    assert dirty == {"202606", "202607", "202608"}
    # 保留期截止点为 2026-08-15，6 月与 7 月整月过期走 DROP，8 月为边界月份走 DELETE
    drops = [sql for sql, _ in executed if "DROP PARTITION" in sql]
    assert drops == [
        "ALTER TABLE warehouse.ods_api_log DROP PARTITION 202606",
        "ALTER TABLE warehouse.ods_api_log DROP PARTITION 202607",
    ]
    deletes = [(sql, parameters) for sql, parameters in executed if "DELETE" in sql]
    assert deletes == [
        (
            task.WarehouseScripts.ODS_API_LOG_DELETE_EXPIRED,
            {"partition": "202608", "cutoff": datetime(2026, 8, 15, 2, 0, 0)},
        )
    ]


# 清理过期日志产生的分区并入脏分区，并登记 ods_api_log 变更以刷新 ADS 接口分析快照
@pytest.mark.anyio
async def test_sync_warehouse_merges_purged_partitions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        task, "_sync_remote_source", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(
        task, "_sync_article_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "_sync_api_logs", AsyncMock(return_value=(False, set())))
    monkeypatch.setattr(
        task, "_purge_expired_api_logs", AsyncMock(return_value=(True, {"202605"}))
    )
    monkeypatch.setattr(
        task, "_sync_log_deletions", AsyncMock(return_value=(set(), set()))
    )
    refresh = AsyncMock()
    monkeypatch.setattr(task, "_refresh_warehouse", refresh)

    await task._sync_warehouse(AsyncMock(), AsyncMock())

    refresh.assert_awaited_once_with({"202605"}, {"ods_api_log"})


# 按资源名精确同步的实时轮次不执行保留期清理
@pytest.mark.anyio
async def test_sync_warehouse_skips_purge_on_targeted_sync(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(
        task, "_sync_remote_source", AsyncMock(return_value=(False, set()))
    )
    purge = AsyncMock(return_value=(False, set()))
    monkeypatch.setattr(task, "_purge_expired_api_logs", purge)

    await task._sync_warehouse(AsyncMock(), AsyncMock(), {"articles"})

    purge.assert_not_awaited()


# 墓碑按日志类型与月份分组后分别从对应 ODS 表删除
@pytest.mark.anyio
async def test_apply_log_deletions_groups_by_log_type_and_month(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[tuple[str, dict | None]] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append((sql, parameters))

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)
    monkeypatch.setattr(
        task,
        "execute_clickhouse_query",
        AsyncMock(return_value=[("202609",), ("202610",)]),
    )

    changed, partitions = await task._apply_log_deletions(
        [
            {
                "logType": "api",
                "eventId": "event-1",
                "logCreatedAt": "2026-09-01 10:00:00",
            },
            {
                "logType": "api",
                "eventId": "event-2",
                "logCreatedAt": "2026-09-20 10:00:00",
            },
            {
                "logType": "article",
                "eventId": "event-3",
                "logCreatedAt": "2026-10-01 10:00:00",
            },
        ]
    )

    assert changed == {"ods_api_log", "ods_article_log"}
    assert partitions == {"202609", "202610"}
    assert executed == [
        (
            "ALTER TABLE warehouse.ods_api_log "
            f"{task.WarehouseScripts.ODS_LOG_DELETE_BY_IDS}",
            {"partition": "202609", "event_ids": ["event-1", "event-2"]},
        ),
        (
            "ALTER TABLE warehouse.ods_article_log "
            f"{task.WarehouseScripts.ODS_LOG_DELETE_BY_IDS}",
            {"partition": "202610", "event_ids": ["event-3"]},
        ),
    ]


# 未知日志类型与缺少主键的墓碑直接跳过，不产生任何删除语句
@pytest.mark.anyio
async def test_apply_log_deletions_skips_unknown_or_invalid_items(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    execute = AsyncMock()
    monkeypatch.setattr(task, "execute_clickhouse_sql", execute)
    monkeypatch.setattr(task, "execute_clickhouse_query", AsyncMock(return_value=[]))

    changed, partitions = await task._apply_log_deletions(
        [
            {"logType": "unknown", "eventId": "event-1", "logCreatedAt": "2026-09-01"},
            {"logType": "api", "eventId": "", "logCreatedAt": "2026-09-01"},
        ]
    )

    assert changed == set()
    assert partitions == set()
    execute.assert_not_awaited()


# 墓碑缺少原日志时间时退化为不限定分区删除，仍会登记源表变更
@pytest.mark.anyio
async def test_apply_log_deletions_falls_back_without_log_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[tuple[str, dict | None]] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append((sql, parameters))

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)
    monkeypatch.setattr(task, "execute_clickhouse_query", AsyncMock(return_value=[]))

    changed, partitions = await task._apply_log_deletions(
        [{"logType": "article", "eventId": "event-1"}]
    )

    assert changed == {"ods_article_log"}
    assert partitions == set()
    assert executed == [
        (
            "ALTER TABLE warehouse.ods_article_log "
            f"{task.WarehouseScripts.ODS_LOG_DELETE_BY_IDS_UNPARTITIONED}",
            {"event_ids": ["event-1"]},
        )
    ]


# 墓碑同步按游标推进水位，并把处理结果汇总为受影响的表与分区
@pytest.mark.anyio
async def test_sync_log_deletions_advances_watermark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nestjs_client = AsyncMock()
    nestjs_client.sync_log_deletions.return_value = {
        "list": [
            {
                "_id": "651f1a2b3c4d5e6f708192a3",
                "logType": "api",
                "eventId": "event-1",
                "logCreatedAt": "2026-09-01 10:00:00",
            }
        ],
        "nextCursor": None,
    }
    write_watermark = AsyncMock()
    monkeypatch.setattr(task, "_read_watermark_value", AsyncMock(return_value=""))
    monkeypatch.setattr(task, "_write_watermark_value", write_watermark)
    monkeypatch.setattr(
        task,
        "_apply_log_deletions",
        AsyncMock(return_value=({"ods_api_log"}, {"202609"})),
    )

    changed, partitions = await task._sync_log_deletions(nestjs_client)

    assert changed == {"ods_api_log"}
    assert partitions == {"202609"}
    write_watermark.assert_awaited_once_with(
        task.WarehouseScripts.LOG_DELETION_TABLE, "651f1a2b3c4d5e6f708192a3"
    )


# 没有墓碑时不写入水位，避免把空游标落成同步进度
@pytest.mark.anyio
async def test_sync_log_deletions_skips_empty_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    nestjs_client = AsyncMock()
    nestjs_client.sync_log_deletions.return_value = {"list": [], "nextCursor": None}
    write_watermark = AsyncMock()
    monkeypatch.setattr(task, "_read_watermark_value", AsyncMock(return_value=""))
    monkeypatch.setattr(task, "_write_watermark_value", write_watermark)

    changed, partitions = await task._sync_log_deletions(nestjs_client)

    assert changed == set()
    assert partitions == set()
    write_watermark.assert_not_awaited()


# 墓碑删除结果并入脏分区，并登记被删日志所在的源表以刷新派生层
@pytest.mark.anyio
async def test_sync_warehouse_merges_log_deletion_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        task, "_sync_remote_source", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "create_warehouse_tables_async", AsyncMock())
    monkeypatch.setattr(
        task, "_sync_article_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(task, "_sync_api_logs", AsyncMock(return_value=(False, set())))
    monkeypatch.setattr(
        task, "_purge_expired_api_logs", AsyncMock(return_value=(False, set()))
    )
    monkeypatch.setattr(
        task,
        "_sync_log_deletions",
        AsyncMock(return_value=({"ods_article_log"}, {"202609"})),
    )
    refresh = AsyncMock()
    monkeypatch.setattr(task, "_refresh_warehouse", refresh)

    await task._sync_warehouse(AsyncMock(), AsyncMock())

    refresh.assert_awaited_once_with({"202609"}, {"ods_article_log"})


# 分区已被保留期清理删除时跳过该墓碑，避免对不存在的分区执行删除
@pytest.mark.anyio
async def test_apply_log_deletions_skips_missing_partition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    execute = AsyncMock()
    monkeypatch.setattr(task, "execute_clickhouse_sql", execute)
    monkeypatch.setattr(
        task, "execute_clickhouse_query", AsyncMock(return_value=[("202610",)])
    )

    changed, partitions = await task._apply_log_deletions(
        [
            {
                "logType": "api",
                "eventId": "event-1",
                "logCreatedAt": "2026-09-01 10:00:00",
            }
        ]
    )

    assert changed == set()
    assert partitions == set()
    execute.assert_not_awaited()


# 删除事件必须按资源名与主键清理数仓当前态快照
@pytest.mark.anyio
async def test_purge_deleted_resources_uses_event_resource_and_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    execute = AsyncMock()
    monkeypatch.setattr(task, "execute_clickhouse_sql", execute)

    changed, partitions = await task._purge_deleted_resources(
        [
            {"resource": "articles", "change_type": "delete", "ids": [101, 102]},
            {"resource": "category", "change_type": "delete", "ids": [7]},
            {"resource": "likes", "change_type": "insert", "ids": [9]},
        ]
    )

    assert changed == {
        "ods_articles",
        "dwd_article_event",
        "ods_category",
        "ods_sub_category",
    }
    assert partitions == set()
    calls = [call.args[0] for call in execute.await_args_list]
    assert any("warehouse.ods_articles" in sql for sql in calls)
    assert any("warehouse.dwd_article_event" in sql for sql in calls)
    assert any("warehouse.ods_category" in sql for sql in calls)
    sub_calls = [
        call
        for call in execute.await_args_list
        if "warehouse.ods_sub_category" in call.args[0]
    ]
    assert sub_calls[0].args[1] == {"category_ids": (7,)}
    assert all(
        call.args[1]["ids"] in ((101, 102), (7,))
        for call in execute.await_args_list
        if "ids" in call.args[1]
    )


# 关系取消事件按触发用户与文章或被关注用户主键删除关系行，并收集受影响月份分区
@pytest.mark.anyio
async def test_purge_relation_deletes_by_trigger_user_and_business_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[tuple[str, dict | None]] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append((sql, parameters))

    async def fake_query(sql: str, parameters: dict | None = None) -> list[tuple[str]]:
        assert "formatDateTime" in sql
        return [("202612",), ("202601",)]

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)
    monkeypatch.setattr(task, "execute_clickhouse_query", fake_query)

    changed, partitions = await task._purge_deleted_resources(
        [
            {
                "resource": "likes",
                "change_type": "delete",
                "ids": [23289],
                "action": "unlike",
                "trigger_user_id": 3003,
            },
            {
                "resource": "focus",
                "change_type": "delete",
                "ids": [2577],
                "action": "unfocus",
                "trigger_user_id": 3003,
            },
        ]
    )

    assert changed == {"ods_likes", "ods_focus"}
    assert partitions == {"202612", "202601"}
    assert executed == [
        (
            "ALTER TABLE warehouse.ods_likes "
            "DELETE WHERE user_id = %(user_id)s AND article_id IN %(ids)s "
            "SETTINGS mutations_sync = 2",
            {"user_id": 3003, "ids": (23289,)},
        ),
        (
            "ALTER TABLE warehouse.ods_focus "
            "DELETE WHERE user_id = %(user_id)s AND focus_id IN %(ids)s "
            "SETTINGS mutations_sync = 2",
            {"user_id": 3003, "ids": (2577,)},
        ),
    ]


# 文章取消发布级联清理互动时按文章主键删除关联关系行，不按评论主键误删
@pytest.mark.anyio
async def test_purge_unpublish_cascade_deletes_relations_by_article_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    executed: list[tuple[str, dict | None]] = []

    async def fake_execute(sql: str, parameters: dict | None = None) -> None:
        executed.append((sql, parameters))

    async def fake_query(sql: str, parameters: dict | None = None) -> list[tuple[str]]:
        return [("202612",)]

    monkeypatch.setattr(task, "execute_clickhouse_sql", fake_execute)
    monkeypatch.setattr(task, "execute_clickhouse_query", fake_query)

    changed, partitions = await task._purge_deleted_resources(
        [
            {
                "resource": "comments",
                "change_type": "delete",
                "ids": [23289],
                "action": "unpublish",
                "trigger_user_id": 0,
            }
        ]
    )

    assert changed == {"ods_comments"}
    assert partitions == {"202612"}
    assert executed == [
        (
            "ALTER TABLE warehouse.ods_comments "
            "DELETE WHERE article_id IN %(ids)s SETTINGS mutations_sync = 2",
            {"ids": (23289,)},
        )
    ]


# MQ 数仓事件锁等待超时抛 DistributedLockTimeoutError 且不执行同步、不解锁
@pytest.mark.anyio
async def test_sync_warehouse_event_lock_wait_timeout_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MQ 数仓精确同步显式传有限锁等待上限，超时抛错交给消费端首次重投策略"""
    monkeypatch.setattr(Defaults, "LOCK_SYNC_EVENT_WAIT_SECONDS", 0.03)
    redis_client = FakeRedisClient(None)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    sync = AsyncMock()
    monkeypatch.setattr(task, "_sync_warehouse", sync)

    with pytest.raises(DistributedLockTimeoutError):
        await task.sync_warehouse_event_async(
            AsyncMock(), None, {"resource": "articles", "ids": [1]}
        )

    sync.assert_not_awaited()
    redis_client.unlock.assert_not_awaited()
