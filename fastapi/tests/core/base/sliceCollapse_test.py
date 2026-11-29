from typing import Any

from app.core.base import collapse_top_slices
from app.core.constants import Defaults


def _build_other(tail: list[dict[str, Any]]) -> dict[str, Any]:
    """按尾部扇区数值求和生成「其他」项，与业务侧构造保持一致"""
    return {"name": "其他", "count": sum(int(item["count"]) for item in tail)}


# 未超过扇区上限时不合并，直接按数值降序返回
def test_returns_sorted_slices_without_other_when_within_limit() -> None:
    items = [
        {"name": "a", "count": 1},
        {"name": "c", "count": 9},
        {"name": "b", "count": 5},
    ]

    result = collapse_top_slices(items, "count", _build_other, max_slices=3)

    assert [item["name"] for item in result] == ["c", "b", "a"]


# 超过扇区上限时保留前若干项，尾部求和合并为「其他」并排在最后
def test_merges_tail_into_other_slice() -> None:
    items = [{"name": f"n{index}", "count": index} for index in range(1, 9)]

    result = collapse_top_slices(items, "count", _build_other, max_slices=5)

    assert [item["name"] for item in result] == ["n8", "n7", "n6", "n5", "其他"]
    assert result[-1]["count"] == 1 + 2 + 3 + 4


# 默认上限下最多返回 20 个扇区，「其他」占比为尾部实际数值之和
def test_default_limit_returns_at_most_twenty_slices() -> None:
    items = [{"name": f"n{index}", "count": index} for index in range(1, 26)]

    result = collapse_top_slices(items, "count", _build_other)

    assert len(result) == Defaults.PIE_MAX_SLICES
    assert result[-1] == {"name": "其他", "count": sum(range(1, 7))}
    assert [item["count"] for item in result[:-1]] == list(range(25, 6, -1))


# 尾部数值全为 0 时合并扇区没有占比，直接丢弃这段明细
def test_drops_zero_valued_tail_instead_of_other() -> None:
    items = [{"name": "hit", "count": 3}] + [
        {"name": f"zero{index}", "count": 0} for index in range(1, 21)
    ]

    result = collapse_top_slices(items, "count", _build_other)

    assert len(result) == Defaults.PIE_MAX_SLICES - 1
    assert result[0] == {"name": "hit", "count": 3}
    assert all(item["name"] != "其他" for item in result)


# 缺少数值字段的扇区按 0 参与排序与合并，不抛异常
def test_missing_value_field_is_treated_as_zero() -> None:
    items = [{"name": "empty"}, {"name": "hit", "count": 4}]

    result = collapse_top_slices(items, "count", _build_other, max_slices=5)

    assert [item["name"] for item in result] == ["hit", "empty"]
