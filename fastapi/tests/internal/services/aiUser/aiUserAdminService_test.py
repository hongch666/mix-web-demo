from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from app.core.errors import BusinessException
from app.internal.models import AiUserConfig
from app.internal.services.aiUser import AiUserAdminService


def _config(user_id: int, order: int, config_id: int) -> AiUserConfig:
    """构造不依赖数据库的 AI 模型配置行"""
    return AiUserConfig(
        id=config_id,
        service_key=f"KEY{config_id}",
        user_id=user_id,
        closeai_model_id="model",
        enabled=1,
        sort_order=order,
        remark="",
        created_at=datetime(2026, 1, 1),
        updated_at=datetime(2026, 1, 1),
    )


def _make_service(
    rows: list[AiUserConfig],
) -> tuple[AiUserAdminService, AsyncMock, AsyncMock]:
    """装配带 Mock 依赖的管理服务，返回服务、数据库会话与缓存"""
    mapper = AsyncMock()
    mapper.list_all.return_value = rows
    cache = AsyncMock()
    db = AsyncMock()
    return AiUserAdminService(AsyncMock(), mapper, cache), db, cache


# 上移时与前一个配置交换 sort_order 并失效缓存
@pytest.mark.anyio
async def test_move_up_swaps_with_previous_config() -> None:
    rows = [_config(1, 0, 1), _config(2, 1, 2), _config(3, 2, 3)]
    service, db, cache = _make_service(rows)

    data = await service.move(db, 2, "up")

    assert [row.sort_order for row in rows] == [1, 0, 2]
    assert data.user_id == 2
    assert data.sort_order == 0
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()


# 下移时与后一个配置交换 sort_order
@pytest.mark.anyio
async def test_move_down_swaps_with_next_config() -> None:
    rows = [_config(1, 0, 1), _config(2, 1, 2), _config(3, 2, 3)]
    service, db, cache = _make_service(rows)

    data = await service.move(db, 2, "down")

    assert [row.sort_order for row in rows] == [0, 2, 1]
    assert data.sort_order == 2
    db.commit.assert_awaited_once()


# 已在首位时上移不改数据也不写库
@pytest.mark.anyio
async def test_move_up_at_first_position_is_noop() -> None:
    rows = [_config(1, 0, 1), _config(2, 1, 2)]
    service, db, cache = _make_service(rows)

    data = await service.move(db, 1, "up")

    assert data.user_id == 1
    assert [row.sort_order for row in rows] == [0, 1]
    db.flush.assert_not_awaited()
    db.commit.assert_not_awaited()
    cache.invalidate.assert_not_awaited()


# 已在末位时下移不改数据也不写库
@pytest.mark.anyio
async def test_move_down_at_last_position_is_noop() -> None:
    rows = [_config(1, 0, 1), _config(2, 1, 2)]
    service, db, cache = _make_service(rows)

    data = await service.move(db, 2, "down")

    assert data.user_id == 2
    assert [row.sort_order for row in rows] == [0, 1]
    db.commit.assert_not_awaited()


# 目标配置不存在时抛 404 且不写库
@pytest.mark.anyio
async def test_move_missing_config_raises_not_found() -> None:
    service, db, cache = _make_service([_config(1, 0, 1)])

    with pytest.raises(BusinessException) as error:
        await service.move(db, 999, "up")

    assert error.value.error == "NOT_FOUND"
    db.flush.assert_not_awaited()
    cache.invalidate.assert_not_awaited()


# sort_order 重复时按 user_id 展开相邻位置，只移动一位
@pytest.mark.anyio
async def test_move_normalizes_duplicate_sort_order() -> None:
    rows = [_config(1, 0, 1), _config(2, 0, 2), _config(3, 0, 3)]
    service, db, _cache = _make_service(rows)

    data = await service.move(db, 3, "up")

    assert [row.user_id for row in sorted(rows, key=lambda row: row.sort_order)] == [
        1,
        3,
        2,
    ]
    assert data.sort_order == 1
