from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import BusinessException
from app.internal.models import AiUserConfig
from app.internal.schemas import AiModelCreate, AiUserCreate, AiUserUpdate
from app.internal.services.aiUser import (
    AiUserAdminService,
    aiUserAdminService as module,
    get_ai_user_admin_service,
)

_NOW = datetime(2026, 2, 3, 4, 5, 6)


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


async def _fill_row_defaults(row: AiUserConfig) -> None:
    """模拟 refresh 回填主键与时间戳以便模型校验通过"""
    row.id = row.id or 900
    row.created_at = row.created_at or _NOW
    row.updated_at = row.updated_at or _NOW


def _make_full_service(
    rows: list[AiUserConfig],
    users: list[dict[str, Any]],
) -> tuple[
    AiUserAdminService,
    AsyncMock,
    AsyncMock,
    AsyncMock,
    AsyncMock,
]:
    """装配 Spring、Mapper、缓存和会话 Mock 的完整服务依赖"""
    spring = AsyncMock()
    spring.get_ai_users.return_value = users
    spring.create_ai_user.return_value = {}
    mapper = AsyncMock()
    mapper.list_all.return_value = rows
    mapper.get_by_user_id.return_value = rows[0] if rows else None
    cache = AsyncMock()
    db = AsyncMock()
    db.add = MagicMock()
    db.refresh.side_effect = _fill_row_defaults
    return AiUserAdminService(spring, mapper, cache), spring, mapper, cache, db


# 列表合并 Spring 用户与本地配置，支持配置、启停、关键字过滤与分页排序
@pytest.mark.anyio
async def test_list_users_applies_filters_sorting_and_pagination() -> None:
    rows = [
        _config(1, 5, 101),
        _config(2, 0, 102),
    ]
    rows[1].enabled = 0
    rows[1].service_key = "svc_beta"
    rows[0].service_key = "svc_alpha"
    users = [
        {"id": 1, "name": "AlphaBot", "email": "a@example.com"},
        {"id": 2, "name": "BetaBot"},
        {"id": 3, "name": "GammaBot"},
        {"id": 4, "name": "DeltaBot"},
    ]
    service, spring, _mapper, _cache, db = _make_full_service(rows, users)

    page = await service.list_users(db, "", None, None, page=1, size=10)
    assert page.total == 4
    assert [item.user_id for item in page.items] == [2, 1, 3, 4]
    assert page.items[0].configured is True
    assert page.items[0].config_id == 102
    assert page.items[0].service_key == "svc_beta"
    assert page.items[2].configured is False
    assert page.items[2].config_id is None
    assert page.items[2].service_key is None
    spring.get_ai_users.assert_awaited()

    only_configured = await service.list_users(db, "", None, True, 1, 10)
    assert [item.user_id for item in only_configured.items] == [2, 1]

    only_unconfigured = await service.list_users(db, "", None, False, 1, 10)
    assert [item.user_id for item in only_unconfigured.items] == [3, 4]

    enabled_one = await service.list_users(db, "", 1, None, 1, 10)
    assert [item.user_id for item in enabled_one.items] == [1]

    enabled_zero = await service.list_users(db, "", 0, None, 1, 10)
    assert [item.user_id for item in enabled_zero.items] == [2]

    by_service_key = await service.list_users(db, "SVC_ALPHA", None, None, 1, 10)
    assert [item.user_id for item in by_service_key.items] == [1]

    by_unconfigured_name = await service.list_users(db, "gamma", None, None, 1, 10)
    assert [item.user_id for item in by_unconfigured_name.items] == [3]

    unmatched = await service.list_users(db, "svc_alpha", None, False, 1, 10)
    assert unmatched.total == 0
    assert unmatched.items == []

    paged = await service.list_users(db, "", None, None, page=2, size=1)
    assert paged.total == 4
    assert [item.user_id for item in paged.items] == [1]

    beyond_last_page = await service.list_users(db, "", None, None, page=9, size=2)
    assert beyond_last_page.total == 4
    assert beyond_last_page.items == []


# create 先调用 Spring 创建资料并剔除 None 字段，再落库模型配置
@pytest.mark.anyio
async def test_create_provisions_spring_profile_then_saves_model_config() -> None:
    service, spring, _mapper, cache, db = _make_full_service([], [])
    spring.create_ai_user.return_value = {"id": 42, "name": "NewBot"}
    request = AiUserCreate(
        name="NewBot",
        email="bot@example.com",
        img=None,
        signature="智能助手签名",
        service_key="new_bot",
        closeai_model_id="model-x",
        enabled=1,
        sort_order=4,
        remark="初始备注",
    )

    data = await service.create(db, request)

    spring.create_ai_user.assert_awaited_once_with(
        {
            "name": "NewBot",
            "email": "bot@example.com",
            "signature": "智能助手签名",
        }
    )
    assert data.user_id == 42
    assert data.service_key == "new_bot"
    assert data.closeai_model_id == "model-x"
    assert data.sort_order == 4
    added = db.add.call_args.args[0]
    assert isinstance(added, AiUserConfig)
    assert added.user_id == 42
    db.flush.assert_awaited_once()
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()


# create_config 校验目标属于 Spring AI 用户后保存，用户不存在时抛 404
@pytest.mark.anyio
@pytest.mark.parametrize(
    "users",
    [[], [{"id": 10, "name": "OtherBot"}]],
)
async def test_create_config_rejects_user_not_in_spring_ai_list(
    users: list[dict[str, Any]],
) -> None:
    service, _spring, _mapper, cache, db = _make_full_service([], users)
    request = AiModelCreate(service_key="target_key", closeai_model_id="m1")

    with pytest.raises(BusinessException) as error:
        await service.create_config(db, 99, request)

    assert error.value.status_code == 404
    assert error.value.message == "Spring AI 用户不存在"
    db.add.assert_not_called()
    db.flush.assert_not_awaited()
    cache.invalidate.assert_not_awaited()


@pytest.mark.anyio
async def test_create_config_saves_when_spring_ai_user_exists() -> None:
    service, spring, _mapper, cache, db = _make_full_service(
        [], [{"id": 9, "name": "TargetBot"}]
    )
    request = AiModelCreate(
        service_key="target_key",
        closeai_model_id="m1",
        enabled=0,
        sort_order=7,
        remark="备注",
    )

    data = await service.create_config(db, 9, request)

    assert data.user_id == 9
    assert data.service_key == "target_key"
    assert data.enabled == 0
    spring.create_ai_user.assert_not_awaited()
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()


# update 有资料字段时同步 Spring 并仅更新显式传入的非资料字段
@pytest.mark.anyio
async def test_update_syncs_non_none_profile_and_set_model_fields() -> None:
    row = _config(7, 1, 70)
    row.service_key = "keep_key"
    row.remark = "原备注"
    service, spring, mapper, cache, db = _make_full_service([row], [])
    mapper.get_by_user_id.return_value = row
    request = AiUserUpdate.model_validate(
        {
            "closeai_model_id": "new-model",
            "enabled": 0,
            "email": "new@example.com",
            "img": None,
        }
    )

    data = await service.update(db, 7, request)

    spring.update_ai_user.assert_awaited_once_with(7, {"email": "new@example.com"})
    assert row.closeai_model_id == "new-model"
    assert row.enabled == 0
    assert row.service_key == "keep_key"
    assert row.remark == "原备注"
    assert data.closeai_model_id == "new-model"
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()


# update 不含资料字段时不调用 Spring 更新接口
@pytest.mark.anyio
async def test_update_without_profile_fields_skips_spring_call() -> None:
    row = _config(7, 1, 70)
    service, spring, mapper, _cache, db = _make_full_service([row], [])
    mapper.get_by_user_id.return_value = row
    request = AiUserUpdate.model_validate(
        {"closeai_model_id": "same-model", "remark": "仅改模型备注"}
    )

    data = await service.update(db, 7, request)

    spring.update_ai_user.assert_not_awaited()
    assert row.remark == "仅改模型备注"
    assert data.remark == "仅改模型备注"
    db.commit.assert_awaited_once()


# update / toggle 目标模型配置不存在时抛 404 且不写库
@pytest.mark.anyio
@pytest.mark.parametrize("operation", ["update", "toggle"])
async def test_update_and_toggle_missing_config_raise_not_found(
    operation: str,
) -> None:
    service, spring, mapper, cache, db = _make_full_service([], [])
    mapper.get_by_user_id.return_value = None

    with pytest.raises(BusinessException) as error:
        if operation == "update":
            await service.update(
                db,
                99,
                AiUserUpdate.model_validate(
                    {"closeai_model_id": "m", "email": "a@b.com"}
                ),
            )
        else:
            await service.toggle(db, 99, 1)

    assert error.value.status_code == 404
    assert error.value.message == "模型配置不存在"
    spring.update_ai_user.assert_not_awaited()
    db.commit.assert_not_awaited()
    cache.invalidate.assert_not_awaited()


# toggle 更新启停状态并提交失效缓存
@pytest.mark.anyio
@pytest.mark.parametrize("enabled", [0, 1])
async def test_toggle_updates_enabled_state_and_invalidates_cache(
    enabled: int,
) -> None:
    row = _config(5, 0, 50)
    row.enabled = 1 - enabled
    service, _spring, mapper, cache, db = _make_full_service([row], [])
    mapper.get_by_user_id.return_value = row

    data = await service.toggle(db, 5, enabled)

    assert row.enabled == enabled
    assert data.enabled == enabled
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()


# rebind 校验配置行与目标 Spring AI 用户后更换绑定用户
@pytest.mark.anyio
async def test_rebind_handles_missing_row_missing_user_and_success() -> None:
    row = _config(1, 0, 501)
    service, spring, _mapper, cache, db = _make_full_service([row], [])
    db.get.return_value = None

    with pytest.raises(BusinessException) as missing_row_error:
        await service.rebind(db, 999, 2)
    assert missing_row_error.value.status_code == 404
    assert missing_row_error.value.message == "模型配置不存在"
    spring.get_ai_users.assert_not_awaited()

    db.get.return_value = row
    spring.get_ai_users.return_value = [{"id": 2, "name": "BotTwo"}]
    with pytest.raises(BusinessException) as missing_user_error:
        await service.rebind(db, 501, 88)
    assert missing_user_error.value.status_code == 404
    assert missing_user_error.value.message == "Spring AI 用户不存在"
    assert row.user_id == 1
    db.commit.assert_not_awaited()

    data = await service.rebind(db, 501, 2)
    db.get.assert_awaited_with(AiUserConfig, 501)
    assert row.user_id == 2
    assert data.user_id == 2
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()


# remove 删除已存在配置并提交失效缓存，配置不存在时抛 404
@pytest.mark.anyio
async def test_remove_deletes_existing_config_and_rejects_missing() -> None:
    row = _config(3, 0, 30)
    service, _spring, mapper, cache, db = _make_full_service([row], [])
    mapper.get_by_user_id.return_value = None

    with pytest.raises(BusinessException) as error:
        await service.remove(db, 3)
    assert error.value.status_code == 404
    db.delete.assert_not_awaited()

    mapper.get_by_user_id.return_value = row
    assert await service.remove(db, 3) is None
    db.delete.assert_awaited_once_with(row)
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()


# _save 在 flush、refresh 或 commit 阶段触发唯一约束冲突时回滚并抛 409
@pytest.mark.anyio
@pytest.mark.parametrize("stage", ["flush", "refresh", "commit"])
async def test_save_integrity_error_rolls_back_and_raises_conflict(
    stage: str,
) -> None:
    service, _spring, _mapper, cache, db = _make_full_service(
        [], [{"id": 9, "name": "Bot"}]
    )
    db_method = getattr(db, stage)

    async def raise_integrity(*args: Any, **kwargs: Any) -> None:
        """抛出模拟数据库唯一约束冲突的 IntegrityError"""
        raise IntegrityError("INSERT", {}, Exception("duplicate key"))

    db_method.side_effect = raise_integrity
    request = AiModelCreate(service_key="dup_key", closeai_model_id="m1")

    with pytest.raises(BusinessException) as error:
        await service.create_config(db, 9, request)

    assert error.value.status_code == 409
    assert error.value.error == "CONFLICT"
    assert error.value.message == "聊天服务标识或 AI 用户已被占用"
    db.rollback.assert_awaited_once()
    if stage != "commit":
        db.commit.assert_not_awaited()
    cache.invalidate.assert_not_awaited()


# 工厂函数返回同一组依赖对应的 lru_cache 单例
def test_get_ai_user_admin_service_returns_cached_singleton() -> None:
    module.get_ai_user_admin_service.cache_clear()
    spring, mapper, cache = AsyncMock(), AsyncMock(), AsyncMock()
    try:
        first = get_ai_user_admin_service(spring, mapper, cache)
        second = get_ai_user_admin_service(spring, mapper, cache)
        assert isinstance(first, AiUserAdminService)
        assert first is second
    finally:
        module.get_ai_user_admin_service.cache_clear()
