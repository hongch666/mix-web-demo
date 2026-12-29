import asyncio
import json
import traceback
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from dateutil.relativedelta import relativedelta
from sqlalchemy import desc, insert, select

from app.core.base import (
    Logger,
    distributed_lock_heartbeat,
    distributed_lock_waiting,
    manual_task_lock,
    task_serial_locks,
)
from app.core.constants import Defaults, Messages, RedisKeys, WarehouseScripts
from app.core.db import (
    clickhouse_async_engine,
    create_warehouse_tables_async,
    execute_clickhouse_query,
    execute_clickhouse_sql,
    get_redis_client,
)
from app.internal.clients import NestjsClient, SpringClient
from app.internal.models import (
    OdsApiLog,
    OdsArticle,
    OdsArticleLog,
    OdsCategory,
    OdsCollect,
    OdsComment,
    OdsFocus,
    OdsLike,
    OdsSubCategory,
    OdsUser,
    SyncWatermark,
)

REMOTE_MODELS: dict[str, type[Any]] = {
    "ods_articles": OdsArticle,
    "ods_user": OdsUser,
    "ods_category": OdsCategory,
    "ods_sub_category": OdsSubCategory,
    "ods_likes": OdsLike,
    "ods_collects": OdsCollect,
    "ods_comments": OdsComment,
    "ods_focus": OdsFocus,
}


def _should_sync_log_sources(resources: Optional[set[str]]) -> bool:
    """
    日志表仅由全量同步刷新

    ods_article_log 与 ods_api_log 的数据源头是 MQ 异步链路加 NestJS 攒批落库，
    实时触发时新日志往往尚未落到 MongoDB，逐次拉取既拉不到最新数据又放大调用量，
    因此统一交给定时任务（每 10 分钟）与手动全量触发处理
    """
    return not resources


def _parse_watermark(value: Optional[str]) -> datetime:
    """将水位字符串解析为 naive datetime，空值兼容返回纪元时间，非空非法值记错并抛出 ValueError"""
    if value is None or not str(value).strip():
        return WarehouseScripts.EPOCH_DATETIME
    text: str = str(value).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError as exc:
        Logger.error(
            f"[warehouse] 非法时间格式，拒绝写入 1970 脏数据: value={text[:100]!r}"
        )
        raise ValueError(f"非法时间格式: {text[:100]!r}") from exc


def _format_watermark(value: datetime) -> str:
    """将 datetime 格式化为水位存储使用的字符串"""
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _to_datetime(value: Any) -> datetime:
    """将任意字段值转为 datetime，空值兼容回落纪元时间，非空非法时间抛出 ValueError"""
    if isinstance(value, datetime):
        return value
    if value is None:
        return WarehouseScripts.EPOCH_DATETIME
    return _parse_watermark(str(value))


def _is_mongo_cursor(value: Any) -> bool:
    """判断字符串是否为 24 位十六进制的 MongoDB ObjectId 游标"""
    cursor = str(value or "")
    return len(cursor) == 24 and all(
        character in "0123456789abcdefABCDEF" for character in cursor
    )


async def _read_watermark(table_name: str) -> datetime:
    """从 ClickHouse 读取指定源表的同步水位时间，缺省为纪元时间"""
    value = await _read_watermark_value(table_name)
    return _parse_watermark(value) if value else WarehouseScripts.EPOCH_DATETIME


async def _read_watermark_value(table_name: str) -> str:
    """读取源表最新一条水位原始字符串，按更新时间取最新行"""

    # ReplacingMergeTree 后台合并前可能同时存在新旧水位，按更新时间取最新一行
    statement = (
        select(SyncWatermark.last_watermark)
        .where(SyncWatermark.table_name == table_name)
        .order_by(desc(SyncWatermark.updated_at))
        .limit(1)
    )
    async with clickhouse_async_engine.connect() as connection:
        result = await connection.execute(statement)
        value = result.scalar_one_or_none()
    return str(value or "")


async def _write_watermark(table_name: str, value: datetime) -> None:
    """以 datetime 形式写入指定源表的同步水位"""
    await _write_watermark_value(table_name, _format_watermark(value))


async def _write_watermark_value(table_name: str, value: str) -> None:
    """先删除同源表旧水位再插入唯一新水位完成 ClickHouse 水位更新"""

    # ClickHouse 没有行级 UPSERT，先清理同一张源表的旧水位，再插入唯一新水位
    await execute_clickhouse_sql(
        WarehouseScripts.WATERMARK_DELETE_BY_TABLE,
        {"table_name": table_name},
    )
    async with clickhouse_async_engine.connect() as connection:
        await connection.execute(
            insert(SyncWatermark),
            {
                "table_name": table_name,
                "last_watermark": value,
                "updated_at": datetime.now(),
            },
        )


async def _insert_rows(model: type[Any], rows: list[dict[str, Any]]) -> None:
    """将归一化后的行批量写入 ClickHouse 目标 ODS 表"""
    if not rows:
        return
    async with clickhouse_async_engine.connect() as connection:
        await connection.execute(insert(model), rows)


def _collect_dirty_partitions(table_name: str, items: list[dict[str, Any]]) -> set[str]:
    """
    从同步的原始行中推导受影响的月份分区

    只对登记在 SOURCE_DIRTY_DATE_FIELD 的源表生效，返回形如 {"202609"} 的分区值集合
    """
    date_field = WarehouseScripts.SOURCE_DIRTY_DATE_FIELD.get(table_name)
    if not date_field:
        return set()
    partitions: set[str] = set()
    for item in items:
        value = item.get(date_field)
        if value is None:
            continue
        moment = _to_datetime(value)
        if moment == WarehouseScripts.EPOCH_DATETIME:
            continue
        partitions.add(moment.strftime("%Y%m"))
    return partitions


def _normalize_row(item: dict[str, Any], columns: Sequence[str]) -> dict[str, Any]:
    """按列类型映射将源表行字段归一化为 ClickHouse 可写入的类型"""
    row: dict[str, Any] = {}
    for column in columns:
        value = item.get(column)
        if column in WarehouseScripts.DATETIME_COLUMNS:
            value = _to_datetime(value)
        elif column in WarehouseScripts.STRING_COLUMNS:
            value = str(value or "")
        elif column in WarehouseScripts.FLOAT_COLUMNS:
            value = float(value or 0.0)
        elif column in WarehouseScripts.INTEGER_COLUMNS:
            value = int(value or 0)
        row[column] = value
    return row


async def _sync_remote_source(
    spring_client: SpringClient,
    table_name: str,
    resource: str,
    columns: Sequence[str],
) -> tuple[bool, set[str]]:
    """
    增量同步一张远端源表到 ODS

    返回 (本次是否有新数据, 受影响的分区值集合)
    MySQL 源表只服务于全量快照表（dim_*、dwd_article_event），不产生脏分区，
    因此需要单独返回是否有变更，避免快照表漏刷新
    """
    total = 0
    watermark = await _read_watermark(table_name)
    page_number = 1
    upper_watermark = watermark
    dirty_partitions: set[str] = set()
    model = REMOTE_MODELS[table_name]
    while True:
        page = await spring_client.sync_warehouse_data(
            resource,
            _format_watermark(watermark),
            page_number,
            WarehouseScripts.BATCH_SIZE,
        )
        items = page.get("list", []) if isinstance(page, dict) else []
        if not items:
            break
        rows = [_normalize_row(item, columns) for item in items]
        next_upper_watermark = _to_datetime(page.get("upper_watermark"))
        dirty = _collect_dirty_partitions(table_name, items)
        await _insert_rows(model, rows)
        dirty_partitions |= dirty
        total += len(rows)
        # Spring 全局使用 snake_case 序列化，分页字段为 upper_watermark 与 has_more
        upper_watermark = max(upper_watermark, next_upper_watermark)
        if not page.get("has_more", False):
            break
        page_number += 1
    if upper_watermark > watermark:
        await _write_watermark(table_name, upper_watermark)
    Logger.info(Messages.WAREHOUSE_ODS_SYNC_SUCCESS(table_name, total))
    return total > 0, dirty_partitions


async def _sync_api_logs(nestjs_client: NestjsClient) -> tuple[bool, set[str]]:
    """按 MongoDB ID 游标增量同步 NestJS API 日志到 ClickHouse ODS 层

    返回 (本次是否有新数据, 受影响的分区值集合)
    """
    stored_cursor = await _read_watermark_value(WarehouseScripts.ODS_API_LOG_TABLE)
    cursor = stored_cursor if _is_mongo_cursor(stored_cursor) else ""
    total = 0
    dirty_partitions: set[str] = set()
    while True:
        page = await nestjs_client.sync_api_logs(
            cursor, WarehouseScripts.ARTICLE_LOG_BATCH_SIZE
        )
        items = page.get("list", []) if isinstance(page, dict) else []
        if not items:
            break
        rows = [
            {
                "event_id": str(item.get("_id") or item.get("id") or ""),
                "user_id": int(item.get("userId") or item.get("user_id") or 0),
                "username": str(item.get("username") or ""),
                "api_description": str(
                    item.get("apiDescription") or item.get("api_description") or ""
                ),
                "api_path": str(item.get("apiPath") or item.get("api_path") or ""),
                "api_method": str(
                    item.get("apiMethod") or item.get("api_method") or ""
                ),
                "response_time": float(
                    item.get("responseTime") or item.get("response_time") or 0.0
                ),
                "created_at": _to_datetime(
                    item.get("createdAt") or item.get("created_at")
                ),
            }
            for item in items
        ]
        await _insert_rows(OdsApiLog, rows)
        dirty_partitions |= _collect_dirty_partitions(
            WarehouseScripts.ODS_API_LOG_TABLE, items
        )
        total += len(rows)
        next_cursor = page.get("nextCursor") or page.get("next_cursor")
        if next_cursor:
            cursor = next_cursor
        else:
            cursor = str(rows[-1]["event_id"])
            break
    if cursor:
        await _write_watermark_value(WarehouseScripts.ODS_API_LOG_TABLE, cursor)
    if total:
        Logger.info(
            Messages.WAREHOUSE_API_LOG_SYNC_SUCCESS(
                WarehouseScripts.ODS_API_LOG_TABLE, total
            )
        )
    return total > 0, dirty_partitions


async def _sync_article_logs(nestjs_client: NestjsClient) -> tuple[bool, set[str]]:
    """按 MongoDB ID 游标增量同步 NestJS 文章行为日志到 ODS 层

    返回 (本次是否有新数据, 受影响的分区值集合)
    """
    stored_cursor = await _read_watermark_value(WarehouseScripts.ODS_ARTICLE_LOG_TABLE)
    cursor = stored_cursor if _is_mongo_cursor(stored_cursor) else ""
    total = 0
    dirty_partitions: set[str] = set()
    while True:
        page = await nestjs_client.sync_article_logs(
            cursor, WarehouseScripts.ARTICLE_LOG_BATCH_SIZE
        )
        items = page.get("list", []) if isinstance(page, dict) else []
        if not items:
            break
        rows = [
            {
                "event_id": str(item.get("_id") or item.get("id") or ""),
                "user_id": int(item.get("userId") or item.get("user_id") or 0),
                "article_id": int(item.get("articleId") or item.get("article_id") or 0),
                "action": str(item.get("action") or ""),
                "content": json.dumps(
                    item.get("content") or {}, ensure_ascii=False, default=str
                ),
                "created_at": _to_datetime(
                    item.get("createdAt") or item.get("created_at")
                ),
            }
            for item in items
        ]
        await _insert_rows(OdsArticleLog, rows)
        dirty_partitions |= _collect_dirty_partitions(
            WarehouseScripts.ODS_ARTICLE_LOG_TABLE, items
        )
        total += len(rows)
        next_cursor = page.get("nextCursor") or page.get("next_cursor")
        if next_cursor:
            cursor = next_cursor
        else:
            cursor = str(rows[-1]["event_id"])
            break
    if cursor:
        await _write_watermark_value(WarehouseScripts.ODS_ARTICLE_LOG_TABLE, cursor)
    if total:
        Logger.info(
            Messages.WAREHOUSE_API_LOG_SYNC_SUCCESS(
                WarehouseScripts.ODS_ARTICLE_LOG_TABLE, total
            )
        )
    return total > 0, dirty_partitions


def _snapshot_tables_by_resource() -> dict[str, set[str]]:
    """构造资源名到当前态快照表的映射，文章额外包含 DWD 事件表"""
    mapping: dict[str, set[str]] = {}
    for table_name, resource, _ in WarehouseScripts.REMOTE_SOURCES:
        mapping.setdefault(resource, set()).add(table_name)
    mapping.setdefault("articles", set()).add("dwd_article_event")
    return mapping


def _extract_event_ids(event: dict[str, Any]) -> set[int]:
    """提取变更事件中的合法正整数主键"""
    return {
        int(item)
        for item in event.get("ids") or []
        if item is not None and int(item) > 0
    }


async def _relation_dirty_partitions(
    table: str,
    time_column: str,
    key_column: str,
    predicate: str,
    params: dict[str, Any],
) -> set[str]:
    """按业务键查询待删除关系行所属月份分区，删除前先确定受影响的分区"""
    sql = WarehouseScripts.ODS_RELATION_PARTITION_SQL.format(
        table=table,
        time_column=time_column,
        predicate=predicate.format(column=key_column),
    )
    rows = await execute_clickhouse_query(sql, params)
    return {str(row[0]) for row in rows if row and row[0]}


async def _delete_relation_rows(
    table: str,
    time_column: str,
    key_column: str,
    where_by_user: bool,
    ids: set[int],
    user_id: int,
) -> set[str]:
    """按业务键删除关系类 ODS 行并返回删除前所在的月份分区"""
    params: dict[str, Any] = {"ids": tuple(sorted(ids))}
    predicate = WarehouseScripts.RELATION_DELETE_PREDICATE_BY_KEY
    if where_by_user:
        params["user_id"] = user_id
        predicate = WarehouseScripts.RELATION_DELETE_PREDICATE_BY_USER_AND_KEY
    partitions = await _relation_dirty_partitions(
        table, time_column, key_column, predicate, params
    )
    await execute_clickhouse_sql(
        f"ALTER TABLE warehouse.{table} "
        + WarehouseScripts.ODS_RELATION_DELETE_SQL.format(
            predicate=predicate.format(column=key_column)
        ),
        params,
    )
    return partitions


async def _purge_deleted_resources(
    events: Optional[list[dict[str, Any]]],
) -> tuple[set[str], set[str]]:
    """按变更事件中的资源、操作类型与触发用户清理数仓当前态快照，返回受影响源表与需要重建的分区"""
    deleted_by_id: dict[str, set[int]] = {}
    changed: set[str] = set()
    dirty_partitions: set[str] = set()
    for event in events or []:
        if str(event.get("change_type") or "") != "delete":
            continue
        resource = str(event.get("resource") or "").strip()
        if not resource:
            continue
        ids = _extract_event_ids(event)
        if not ids:
            continue
        action = str(event.get("action") or "")
        trigger_user_id = int(event.get("trigger_user_id") or 0)
        # 关系类事件的 ids 是文章或被关注用户主键，需结合触发用户定位待删除的关系行
        relation_key = WarehouseScripts.RELATION_ODS_KEYS.get(resource)
        if relation_key and trigger_user_id > 0:
            table, key_column, time_column = relation_key
            dirty_partitions |= await _delete_relation_rows(
                table, time_column, key_column, True, ids, trigger_user_id
            )
            changed.add(table)
            continue
        # 文章取消发布会级联清空点赞、收藏与评论，按文章主键删除关联互动
        if action == "unpublish":
            cascade_key = WarehouseScripts.ARTICLE_RELATION_CASCADE_KEYS.get(resource)
            if cascade_key:
                table, key_column, time_column = cascade_key
                dirty_partitions |= await _delete_relation_rows(
                    table, time_column, key_column, False, ids, 0
                )
                changed.add(table)
                continue
        deleted_by_id.setdefault(resource, set()).update(ids)

    if deleted_by_id:
        mapping = _snapshot_tables_by_resource()
        for resource, ids in deleted_by_id.items():
            for table_name in mapping.get(resource, set()):
                await execute_clickhouse_sql(
                    f"ALTER TABLE warehouse.{table_name} "
                    f"{WarehouseScripts.SNAPSHOT_DELETE_BY_IDS}",
                    {"ids": tuple(sorted(ids))},
                )
                changed.add(table_name)
            # 删除分类会级联删除其子分类，子分类行需按 category_id 一并清理，避免 dim_category 残留
            if resource == "category":
                await execute_clickhouse_sql(
                    "ALTER TABLE warehouse.ods_sub_category "
                    f"{WarehouseScripts.SNAPSHOT_DELETE_BY_CATEGORY_IDS}",
                    {"category_ids": tuple(sorted(ids))},
                )
                changed.add("ods_sub_category")
    return changed, dirty_partitions


async def _existing_log_partitions(table_name: str) -> set[str]:
    """查询指定数仓表当前存在的分区编号"""
    rows = await execute_clickhouse_query(
        WarehouseScripts.LOG_PARTITION_IDS, {"table": table_name}
    )
    return {str(row[0]) for row in rows if row and row[0]}


async def _apply_log_deletions(
    items: list[dict[str, Any]],
) -> tuple[set[str], set[str]]:
    """把一批删除墓碑按日志类型与月份分组后从对应 ODS 表删除

    返回 (受影响的 ODS 表, 受影响的分区值集合)
    带原日志时间的墓碑按月份分区删除，缺少时间的墓碑退化为不限定分区删除；
    分区已被保留期清理删除时直接跳过，避免对不存在的分区执行删除
    """
    grouped: dict[tuple[str, str], list[str]] = {}
    unpartitioned: dict[str, list[str]] = {}
    for item in items:
        log_type = str(item.get("logType") or item.get("log_type") or "")
        table_name = WarehouseScripts.LOG_DELETION_ODS_TABLES.get(log_type)
        event_id = str(item.get("eventId") or item.get("event_id") or "")
        if not table_name or not event_id:
            continue
        moment = _to_datetime(item.get("logCreatedAt") or item.get("log_created_at"))
        if moment == WarehouseScripts.EPOCH_DATETIME:
            unpartitioned.setdefault(table_name, []).append(event_id)
            continue
        grouped.setdefault((table_name, moment.strftime("%Y%m")), []).append(event_id)
    changed_sources: set[str] = set()
    dirty_partitions: set[str] = set()
    existing_partitions: dict[str, set[str]] = {}
    for (table_name, partition), event_ids in grouped.items():
        if table_name not in existing_partitions:
            existing_partitions[table_name] = await _existing_log_partitions(table_name)
        if partition not in existing_partitions[table_name]:
            continue
        await execute_clickhouse_sql(
            f"ALTER TABLE warehouse.{table_name} "
            f"{WarehouseScripts.ODS_LOG_DELETE_BY_IDS}",
            {"partition": partition, "event_ids": event_ids},
        )
        changed_sources.add(table_name)
        dirty_partitions.add(partition)
    for table_name, event_ids in unpartitioned.items():
        await execute_clickhouse_sql(
            f"ALTER TABLE warehouse.{table_name} "
            f"{WarehouseScripts.ODS_LOG_DELETE_BY_IDS_UNPARTITIONED}",
            {"event_ids": event_ids},
        )
        changed_sources.add(table_name)
    return changed_sources, dirty_partitions


async def _sync_log_deletions(
    nestjs_client: NestjsClient,
) -> tuple[set[str], set[str]]:
    """按墓碑游标把业务库的日志删除动作同步到数仓

    返回 (受影响的 ODS 表, 受影响的分区值集合)
    删除只发生在业务库，日志增量同步看不到删除动作，因此由 NestJS 记录墓碑，
    这里按游标拉取并清除 ODS 对应行，再由脏分区触发派生层重建
    """
    stored_cursor = await _read_watermark_value(WarehouseScripts.LOG_DELETION_TABLE)
    cursor = stored_cursor if _is_mongo_cursor(stored_cursor) else ""
    changed_sources: set[str] = set()
    dirty_partitions: set[str] = set()
    total = 0
    while True:
        page = await nestjs_client.sync_log_deletions(
            cursor, WarehouseScripts.LOG_DELETION_BATCH_SIZE
        )
        items = page.get("list", []) if isinstance(page, dict) else []
        if not items:
            break
        changed, partitions = await _apply_log_deletions(items)
        changed_sources |= changed
        dirty_partitions |= partitions
        total += len(items)
        next_cursor = page.get("nextCursor") or page.get("next_cursor")
        if next_cursor:
            cursor = next_cursor
        else:
            cursor = str(items[-1].get("_id") or items[-1].get("id") or "")
            break
    if cursor:
        await _write_watermark_value(WarehouseScripts.LOG_DELETION_TABLE, cursor)
    if total:
        Logger.info(Messages.WAREHOUSE_LOG_DELETION_SYNC_SUCCESS(total))
    return changed_sources, dirty_partitions


async def _expired_api_log_partitions(cutoff: datetime) -> list[str]:
    """查询数仓中产生时间早于保留期截止点的 API 日志月份分区"""
    rows = await execute_clickhouse_query(
        WarehouseScripts.ODS_API_LOG_EXPIRED_PARTITIONS, {"cutoff": cutoff}
    )
    return [str(row[0]) for row in rows if row and row[0]]


async def _purge_expired_api_logs(
    current: Optional[datetime] = None,
) -> tuple[bool, set[str]]:
    """按业务库的保留期清理数仓中已被删除的 API 日志

    返回 (本次是否清理过数据, 受影响的分区值集合)
    NestJS 定时任务每天删除超过保留期的 MongoDB 日志，数仓没有对应的删除动作，
    已删除的日志会继续计入 ADS 接口分析，因此按同一保留期对齐：
    整月过期的分区直接 DROP（同步且廉价），跨过截止点的边界月份用 DELETE 精确删除
    """
    moment = current or datetime.now(
        ZoneInfo(WarehouseScripts.API_LOG_TIMEZONE)
    ).replace(tzinfo=None)
    cutoff = moment - relativedelta(months=WarehouseScripts.API_LOG_RETENTION_MONTHS)
    partitions = await _expired_api_log_partitions(cutoff)
    if not partitions:
        return False, set()
    cutoff_month = cutoff.strftime("%Y%m")
    for partition in partitions:
        if partition < cutoff_month:
            await _drop_partition_if_exists(
                WarehouseScripts.ODS_API_LOG_TABLE, partition
            )
    if cutoff_month in partitions:
        await execute_clickhouse_sql(
            WarehouseScripts.ODS_API_LOG_DELETE_EXPIRED,
            {"partition": cutoff_month, "cutoff": cutoff},
        )
    Logger.info(Messages.WAREHOUSE_API_LOG_PURGED(sorted(partitions)))
    return True, set(partitions)


def _resolve_affected_snapshots(changed_sources: set[str]) -> set[str]:
    """
    按依赖图推导受影响的快照表集合

    源表变更先传播到依赖它的分区表（如 ods_likes -> dwd_user_action），
    再传播到依赖这些分区表的 ADS 快照表，因此需要做完整的闭包推导
    """
    affected: set[str] = set(changed_sources)
    dependencies_by_table: dict[str, frozenset[str]] = {
        **WarehouseScripts.PARTITIONED_DEPENDENCIES,
        **WarehouseScripts.SNAPSHOT_DEPENDENCIES,
    }
    changed = True
    while changed:
        changed = False
        for table_name, dependencies in dependencies_by_table.items():
            if table_name in affected:
                continue
            if dependencies & affected:
                affected.add(table_name)
                changed = True
    return affected & set(WarehouseScripts.SNAPSHOT_DEPENDENCIES)


async def _refresh_snapshot_tables(
    steps: Sequence[tuple[str, str]], affected: set[str]
) -> None:
    """重建受影响的快照表：清空后重新插入，未受影响的表直接跳过"""
    for table_name, refresh_sql in steps:
        if table_name not in affected:
            continue
        await execute_clickhouse_sql(WarehouseScripts.TRUNCATE_TEMPLATE % table_name)
        await execute_clickhouse_sql(refresh_sql)


async def _drop_partition_if_exists(table_name: str, partition: str) -> None:
    """
    删除分区，分区不存在时静默跳过

    ClickHouse 的 DROP PARTITION 在分区不存在时会报错，
    而脏分区来自全部源表的并集，某张表未必对所有脏分区都有数据（如首次运行或空表）
    """
    try:
        await execute_clickhouse_sql(
            WarehouseScripts.PARTITION_DROP_TEMPLATE % (table_name, partition)
        )
    except Exception as error:
        Logger.debug(
            Messages.WAREHOUSE_PARTITION_DROP_SKIPPED(table_name, partition, error)
        )


async def _refresh_partitions(dirty_partitions: set[str]) -> None:
    """
    按分区增量重建分区表

    对每个脏分区执行 DROP PARTITION 后重新插入，分区表按依赖顺序处理，
    上游分区（dwd）必须先于下游分区（dws/ads）重建
    """
    for table_name in WarehouseScripts.PARTITIONED_REFRESH_ORDER:
        refresh_sql, _ = WarehouseScripts.PARTITIONED_REFRESH_STEPS[table_name]
        for partition in sorted(dirty_partitions):
            await _drop_partition_if_exists(table_name, partition)
            await execute_clickhouse_sql(refresh_sql, {"partition": partition})


async def _refresh_warehouse(
    dirty_partitions: set[str], changed_sources: set[str]
) -> None:
    """
    刷新派生层

    执行顺序为「上游快照表 -> 分区表 -> 下游快照表」：
    分区表依赖 dim_*、dwd_article_event，而 ads_platform_stats、ads_user_stats 等
    又依赖分区表结果，因此上游快照表必须先重建，依赖分区表的下游快照表必须最后重建
    """
    affected_snapshots = _resolve_affected_snapshots(changed_sources)
    if affected_snapshots:
        Logger.info(Messages.WAREHOUSE_AFFECTED_SNAPSHOTS(sorted(affected_snapshots)))
    await _refresh_snapshot_tables(
        WarehouseScripts.UPSTREAM_SNAPSHOT_STEPS, affected_snapshots
    )
    if dirty_partitions:
        await _refresh_partitions(dirty_partitions)
    await _refresh_snapshot_tables(
        WarehouseScripts.DOWNSTREAM_SNAPSHOT_STEPS, affected_snapshots
    )


async def _sync_warehouse(
    spring_client: SpringClient,
    nestjs_client: Optional[NestjsClient] = None,
    resources: Optional[set[str]] = None,
    events: Optional[list[dict[str, Any]]] = None,
    raise_errors: bool = False,
) -> None:
    """执行数仓全链路同步：并发拉取 ODS 源表、同步日志表并刷新快照表与脏分区"""
    await create_warehouse_tables_async()
    # 按资源名收窄源表范围，实现表粒度精确同步
    sources = [
        source
        for source in WarehouseScripts.REMOTE_SOURCES
        if not resources or source[1] in resources
    ]
    source_results = await asyncio.gather(
        *(_sync_remote_source(spring_client, *source) for source in sources)
    )
    dirty_partitions: set[str] = set()
    changed_sources: set[str] = set()
    for (table_name, _, _), (changed, partitions) in zip(
        sources, source_results, strict=False
    ):
        if changed:
            changed_sources.add(table_name)
        dirty_partitions |= partitions
    try:
        purged_resources, purged_partitions = await _purge_deleted_resources(events)
        if purged_resources:
            changed_sources |= purged_resources
        dirty_partitions |= purged_partitions
        if nestjs_client and _should_sync_log_sources(resources):
            article_log_result, api_log_result = await asyncio.gather(
                _sync_article_logs(nestjs_client),
                _sync_api_logs(nestjs_client),
            )
            event_changed, event_partitions = article_log_result
            api_changed, api_partitions = api_log_result
            if event_changed:
                changed_sources.add(WarehouseScripts.ODS_ARTICLE_LOG_TABLE)
            if api_changed:
                changed_sources.add(WarehouseScripts.ODS_API_LOG_TABLE)
            dirty_partitions |= event_partitions
            dirty_partitions |= api_partitions
            # 业务库已按保留期删除的日志同步从数仓清除，否则 ADS 接口分析会继续统计已删除数据
            purged, purged_partitions = await _purge_expired_api_logs()
            if purged:
                changed_sources.add(WarehouseScripts.ODS_API_LOG_TABLE)
                dirty_partitions |= purged_partitions
            # 单条与批量删除只发生在业务库，按墓碑补齐数仓侧的删除动作
            deleted_sources, deleted_partitions = await _sync_log_deletions(
                nestjs_client
            )
            if deleted_sources:
                changed_sources |= deleted_sources
                dirty_partitions |= deleted_partitions
        if dirty_partitions or changed_sources:
            if dirty_partitions:
                Logger.info(
                    Messages.WAREHOUSE_DIRTY_PARTITIONS(sorted(dirty_partitions))
                )
            await _refresh_warehouse(dirty_partitions, changed_sources)
        else:
            Logger.info(Messages.WAREHOUSE_REFRESH_SKIPPED)
        Logger.info(Messages.WAREHOUSE_REFRESH_SUCCESS)
    except Exception as error:
        Logger.error(Messages.WAREHOUSE_REFRESH_FAILED(error))
        Logger.debug(traceback.format_exc())
        if raise_errors or isinstance(error, ValueError):
            raise


async def sync_warehouse_async(
    spring_client: Optional[SpringClient] = None,
    nestjs_client: Optional[NestjsClient] = None,
    resources: Optional[list[str]] = None,
    events: Optional[list[dict[str, Any]]] = None,
) -> None:
    """通过 Spring/Nest 内部接口同步 ODS 并刷新数仓，可按资源名精确到表"""
    if spring_client is None:
        return
    resource_set: Optional[set[str]] = set(resources) if resources else None
    redis_client = get_redis_client()
    lock_value = await redis_client.try_lock(
        RedisKeys.LOCK_TASK_WAREHOUSE, RedisKeys.LOCK_TASK_WAREHOUSE_EXPIRE
    )
    if lock_value is None:
        Logger.info(Messages.WAREHOUSE_LOCK_NOT_ACQUIRED)
        return
    try:
        async with (
            distributed_lock_heartbeat(
                redis_client,
                RedisKeys.LOCK_TASK_WAREHOUSE,
                lock_value,
                RedisKeys.LOCK_TASK_WAREHOUSE_EXPIRE,
            ),
            task_serial_locks.locked(RedisKeys.LOCK_TASK_WAREHOUSE),
        ):
            await _sync_warehouse(spring_client, nestjs_client, resource_set, events)
    finally:
        await redis_client.unlock(RedisKeys.LOCK_TASK_WAREHOUSE, lock_value)


async def sync_warehouse_manually_async(
    spring_client: Optional[SpringClient] = None,
    nestjs_client: Optional[NestjsClient] = None,
    max_wait_seconds: Optional[float] = None,
) -> None:
    """手动触发数仓全表兜底同步，进程串行加有限等待分布式锁"""
    if spring_client is None:
        return
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_WAREHOUSE
    async with manual_task_lock(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_WAREHOUSE_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
        max_wait_seconds=max_wait_seconds,
    ):
        await _sync_warehouse(spring_client, nestjs_client)


async def sync_warehouse_event_async(
    spring_client: Optional[SpringClient],
    nestjs_client: Optional[NestjsClient],
    event: dict[str, Any],
) -> None:
    """按 MQ 增量事件同步对应数仓资源，失败向上抛出供消费重试"""
    if spring_client is None or not event:
        return
    resource = str(event.get("resource") or "").strip()
    resources = {resource} if resource else None
    redis_client = get_redis_client()
    lock_key: str = RedisKeys.LOCK_TASK_WAREHOUSE
    async with distributed_lock_waiting(
        redis_client,
        lock_key,
        RedisKeys.LOCK_TASK_WAREHOUSE_EXPIRE,
        Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
    ):
        await _sync_warehouse(
            spring_client, nestjs_client, resources, [event], raise_errors=True
        )
