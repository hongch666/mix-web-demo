"""Agent SQL 工具结果归一化辅助

把 Spring、GoZero、NestJS 三个远程服务返回的表结构与查询结果统一为同一套 JSON 字段，
屏蔽不同服务 proto 的兼容字段差异（如 GoZero 旧 proto 使用 rowCount 作为 gRPC JSON 键）
"""

from typing import Any


def _normalize_row_count(value: Any, default: int) -> int:
    """把行数归一到整数，缺失或无法解析时返回默认值"""
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def normalize_sql_tables(data: Any) -> list[dict[str, Any]]:
    """把表结构数据归一为统一列表，每项包含 table、row_count 与 columns"""
    if not isinstance(data, list):
        return []
    tables: list[dict[str, Any]] = []
    for raw in data:
        if not isinstance(raw, dict):
            continue
        columns: list[dict[str, str]] = []
        raw_columns = raw.get("columns")
        if isinstance(raw_columns, list):
            for column in raw_columns:
                if not isinstance(column, dict):
                    continue
                columns.append(
                    {
                        "name": str(column.get("name", "") or ""),
                        "type": str(column.get("type", "") or ""),
                        "key": str(column.get("key", "") or ""),
                        "comment": str(column.get("comment", "") or ""),
                    }
                )
        raw_row_count = raw.get("row_count")
        if raw_row_count is None:
            raw_row_count = raw.get("rowCount")
        tables.append(
            {
                "table": str(raw.get("table", "") or ""),
                "row_count": _normalize_row_count(raw_row_count, -1),
                "columns": columns,
            }
        )
    return tables


def normalize_sql_query_result(data: Any) -> dict[str, Any]:
    """把查询结果归一为统一对象，包含 columns、rows 与 row_count"""
    if not isinstance(data, dict):
        return {"columns": [], "rows": [], "row_count": 0}
    raw_columns = data.get("columns")
    columns: list[str] = (
        [str(item) for item in raw_columns] if isinstance(raw_columns, list) else []
    )
    raw_rows = data.get("rows")
    rows: list[list[Any]] = (
        [list(row) if isinstance(row, list) else [] for row in raw_rows]
        if isinstance(raw_rows, list)
        else []
    )
    raw_row_count = data.get("row_count")
    if raw_row_count is None:
        raw_row_count = data.get("rowCount")
    return {
        "columns": columns,
        "rows": rows,
        "row_count": _normalize_row_count(raw_row_count, len(rows)),
    }
