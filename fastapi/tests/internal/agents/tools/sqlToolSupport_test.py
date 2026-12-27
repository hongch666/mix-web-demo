"""Agent SQL 工具结果归一化辅助的单元测试"""

from app.internal.agents.tools.sqlToolSupport import (
    normalize_sql_query_result,
    normalize_sql_tables,
)


# 表结构归一化补全 row_count 与列结构字段
def test_normalize_sql_tables_unifies_fields() -> None:
    result = normalize_sql_tables(
        [
            {
                "table": "t",
                "rowCount": 3,
                "columns": [{"name": "id", "type": "bigint", "key": "PRI"}],
            }
        ]
    )

    assert result == [
        {
            "table": "t",
            "row_count": 3,
            "columns": [{"name": "id", "type": "bigint", "key": "PRI", "comment": ""}],
        }
    ]


# 表结构归一化对非列表数据返回空数组且丢弃非对象项
def test_normalize_sql_tables_ignores_invalid_items() -> None:
    assert normalize_sql_tables(None) == []
    assert normalize_sql_tables(["bad", {"table": "t"}]) == [
        {"table": "t", "row_count": -1, "columns": []}
    ]


# 查询结果归一化兼容 rowCount 键并把浮点行数转为整数
def test_normalize_sql_query_result_unifies_row_count() -> None:
    result = normalize_sql_query_result(
        {"columns": ["id"], "rows": [[1], "bad"], "rowCount": 2.0}
    )

    assert result == {"columns": ["id"], "rows": [[1], []], "row_count": 2}


# 查询结果缺少行数时以行数列表长度兜底，非对象返回空结果
def test_normalize_sql_query_result_defaults() -> None:
    assert normalize_sql_query_result({"rows": [[1], [2]]}) == {
        "columns": [],
        "rows": [[1], [2]],
        "row_count": 2,
    }
    assert normalize_sql_query_result(None) == {
        "columns": [],
        "rows": [],
        "row_count": 0,
    }
