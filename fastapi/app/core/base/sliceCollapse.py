from collections.abc import Callable, Sequence
from typing import Any

from app.core.constants import Defaults


def collapse_top_slices(
    items: Sequence[dict[str, Any]],
    value_key: str,
    build_other: Callable[[list[dict[str, Any]]], dict[str, Any]],
    *,
    max_slices: int = Defaults.PIE_MAX_SLICES,
) -> list[dict[str, Any]]:
    """按数值降序排序，超出扇区上限时把占比最小的尾部合并为「其他」，未超上限时原样降序返回"""
    ordered: list[dict[str, Any]] = sorted(
        items, key=lambda item: _slice_value(item, value_key), reverse=True
    )
    if max_slices < 2 or len(ordered) <= max_slices:
        return ordered

    # 预留最后一个位置给「其他」，尽量多保留明细，合并后的「其他」占比因此最小
    tail: list[dict[str, Any]] = ordered[max_slices - 1 :]
    other: dict[str, Any] = build_other(tail)
    if _slice_value(other, value_key) <= 0:
        # 尾部数值全为 0 时合并扇区没有占比，直接丢弃这段明细
        return ordered[: max_slices - 1]
    return [*ordered[: max_slices - 1], other]


def _slice_value(item: dict[str, Any], value_key: str) -> float:
    """读取扇区数值并兼容 None 与非数值类型，缺失时按 0 参与排序与合并"""
    try:
        return float(item.get(value_key) or 0)
    except (TypeError, ValueError):
        return 0.0
