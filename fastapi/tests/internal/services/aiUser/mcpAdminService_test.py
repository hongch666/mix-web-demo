import asyncio
from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.errors import BusinessException
from app.internal.models import McpServerConfig
from app.internal.schemas import McpConfigInput
from app.internal.services.aiUser import (
    McpAdminService,
    get_mcp_admin_service,
    mcpAdminService as module,
)

_MASK = "******"
_NOW = datetime(2026, 1, 1, 12, 0, 0)


def _make_db() -> MagicMock:
    """构造会话替身，同步 add/delete 与异步 flush/commit 分开配置"""
    db = MagicMock()
    db.scalars = AsyncMock(return_value=[])
    db.get = AsyncMock(return_value=None)
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    db.rollback = AsyncMock()
    db.delete = AsyncMock()
    db.add = MagicMock()
    return db


def _make_service(
    db: MagicMock | None = None,
) -> tuple[McpAdminService, AsyncMock, AsyncMock]:
    """构造注入缓存与工具发现 Mock 的 MCP 管理服务"""
    cache = AsyncMock()
    tools = AsyncMock()
    return McpAdminService(cache, tools), cache, tools


def _row(
    row_id: int = 1,
    server_name: str = "alpha",
    transport_type: str = "stdio",
    enabled: int = 0,
    **overrides: Any,
) -> McpServerConfig:
    """构造具备完整字段的 MCP 档案实体"""
    defaults: dict[str, Any] = {
        "id": row_id,
        "server_name": server_name,
        "transport_type": transport_type,
        "command": "npx",
        "args_json": ["-y", "@demo/server"],
        "env_json": {"TOKEN": "old-secret"},
        "url": None,
        "headers_json": None,
        "description": "演示服务",
        "enabled": enabled,
        "updated_at": _NOW,
    }
    defaults.update(overrides)
    return McpServerConfig(**defaults)


def _stdio_input(**overrides: Any) -> McpConfigInput:
    """构造合法的 stdio 档案写入参数"""
    defaults: dict[str, Any] = {
        "server_name": "alpha",
        "transport_type": "stdio",
        "command": "npx",
        "args": ["-y"],
        "env": {"TOKEN": "new-secret"},
        "description": "更新说明",
    }
    defaults.update(overrides)
    return McpConfigInput(**defaults)


class _TimeoutContext:
    """模拟退出上下文时触发超时异常的上下文管理器"""

    async def __aenter__(self) -> "_TimeoutContext":
        """进入上下文并返回自身"""
        return self

    async def __aexit__(self, *args: Any) -> None:
        """在无内部异常退出时抛出超时异常以覆盖超时分支"""
        raise TimeoutError


# 凭证脱敏与回填辅助函数覆盖空值、掩码回填及空值剔除分支
def test_mask_and_credentials_handle_none_mask_and_empty_values() -> None:
    assert module._mask(None) is None
    assert module._mask({}) is None
    assert module._mask({"A": "secret", "B": "key"}) == {"A": _MASK, "B": _MASK}

    old = {"TOKEN": "old-secret", "KEEP": "keep"}
    assert module._credentials(old, None) is old
    assert module._credentials(None, None) is None
    assert module._credentials(None, {"NEW": "value"}) == {"NEW": "value"}
    assert module._credentials(None, {"MISSING": _MASK, "EMPTY": ""}) == {}
    assert module._credentials(old, {"TOKEN": _MASK, "EXTRA": _MASK}) == {
        "TOKEN": "old-secret"
    }
    assert module._credentials(old, {}) == {}
    assert module._mask_args(None) is None
    assert module._mask_args([]) is None
    assert module._mask_args(["-y", "@demo/server"]) == [_MASK, _MASK]
    old_args = ["-y", "@demo/server"]
    assert module._args_credentials(old_args, None) is old_args
    assert module._args_credentials(None, ["-y", "@new"]) == ["-y", "@new"]
    assert module._args_credentials(old_args, [_MASK, "@new"]) == [
        "-y",
        "@new",
    ]
    assert module._args_credentials(old_args, []) == []


# 分页列表按关键字大小写不敏感过滤并对环境变量与请求头脱敏
@pytest.mark.anyio
async def test_list_filters_keyword_case_insensitively_and_masks_credentials() -> None:
    rows = [
        _row(
            1,
            "Alpha-Tool",
            headers_json={"Authorization": "Bearer x"},
            transport_type="sse",
            command=None,
            env_json=None,
            url="https://mcp.example.com/sse",
        ),
        _row(2, "Beta-Tool"),
        _row(3, "myALPHA2", enabled=1),
    ]
    db = _make_db()
    db.scalars.return_value = rows
    service, _cache, _tools = _make_service()

    page = await service.list(db, "aLpHa")

    assert page.total == 2
    assert [item.server_name for item in page.items] == ["Alpha-Tool", "myALPHA2"]
    assert page.items[0].env is None
    assert page.items[0].headers == {"Authorization": _MASK}
    assert page.items[1].env == {"TOKEN": _MASK}
    assert page.items[1].args == [_MASK, _MASK]

    empty_page = await service.list(db, "不匹配的关键字")
    assert empty_page.total == 0
    assert empty_page.items == []

    all_page = await service.list(db, "")
    assert all_page.total == 3


# 新增 stdio 档案写入传输专属字段并在落库后失效缓存
@pytest.mark.anyio
async def test_write_creates_stdio_row_with_cleaned_fields_and_invalidates_cache() -> (
    None
):
    db = _make_db()
    db.add.side_effect = lambda row: setattr(row, "id", 99)
    service, cache, _tools = _make_service()
    request = _stdio_input(
        env={"TOKEN": "secret-token", "EMPTY": ""},
        url="https://should-be-cleared.example.com",
        headers={"X-Drop": "drop"},
    )

    item = await service.write(db, request)

    assert item.id == 99
    assert item.server_name == "alpha"
    assert item.enabled == 0
    assert item.command == "npx"
    assert item.args == [_MASK]
    assert item.env == {"TOKEN": _MASK}
    assert item.url is None
    assert item.headers is None
    added_row = db.add.call_args.args[0]
    assert added_row.args_json == ["-y"]
    assert added_row.env_json == {"TOKEN": "secret-token"}
    assert added_row.headers_json is None
    assert added_row.updated_at is not None
    db.flush.assert_awaited_once()
    db.commit.assert_awaited_once()
    db.rollback.assert_not_awaited()
    cache.invalidate.assert_awaited_once()


# 更新远程档案保留掩码凭证、回填旧请求头并清空 stdio 专属字段
@pytest.mark.anyio
async def test_write_updates_remote_row_merges_masked_headers_and_clears_stdio() -> (
    None
):
    existing = _row(
        7,
        server_name="remote",
        transport_type="streamable_http",
        command="old-cmd",
        args_json=["old"],
        env_json={"OLD": "env"},
        url="https://old.example.com/mcp",
        headers_json={"Authorization": "old-token", "X-Keep": "keep"},
        enabled=1,
    )
    db = _make_db()
    db.get.return_value = existing
    service, cache, _tools = _make_service()
    request = McpConfigInput(
        server_name="remote",
        transport_type="sse",
        url="https://new.example.com/sse",
        command="should-clear",
        args=["should-clear"],
        env={"DROP": "should-clear"},
        headers={"Authorization": _MASK, "X-New": "new-value", "X-Blank": ""},
        description="远程更新",
    )

    item = await service.write(db, request, row_id=7)

    db.get.assert_awaited_once_with(McpServerConfig, 7, with_for_update=True)
    assert existing.command is None
    assert existing.args_json is None
    assert existing.env_json is None
    assert existing.url == "https://new.example.com/sse"
    assert existing.headers_json == {
        "Authorization": "old-token",
        "X-New": "new-value",
    }
    assert item.headers == {"Authorization": _MASK, "X-New": _MASK}
    assert item.enabled == 1
    cache.invalidate.assert_awaited_once()


# 更新 stdio 档案时掩码参数按位置保留旧值并替换新值
@pytest.mark.anyio
async def test_write_updates_stdio_row_merges_masked_args() -> None:
    existing = _row(
        8,
        server_name="alpha",
        transport_type="stdio",
        args_json=["-y", "@old/server"],
        env_json={"TOKEN": "old-secret"},
    )
    db = _make_db()
    db.get.return_value = existing
    service, cache, _tools = _make_service()
    request = _stdio_input(args=[_MASK, "@new/server"], env={"TOKEN": _MASK})

    item = await service.write(db, request, row_id=8)

    assert existing.args_json == ["-y", "@new/server"]
    assert existing.env_json == {"TOKEN": "old-secret"}
    assert item.args == [_MASK, _MASK]
    assert item.env == {"TOKEN": _MASK}
    cache.invalidate.assert_awaited_once()


# 更新时档案名称与原名称不一致直接拒绝且不写库
@pytest.mark.anyio
async def test_write_rejects_renaming_existing_server_name() -> None:
    existing = _row(5, server_name="original")
    db = _make_db()
    db.get.return_value = existing
    service, cache, _tools = _make_service()

    with pytest.raises(BusinessException) as error:
        await service.write(db, _stdio_input(server_name="renamed"), row_id=5)

    assert error.value.status_code == 400
    assert error.value.error == "BAD_REQUEST"
    db.add.assert_not_called()
    db.flush.assert_not_awaited()
    db.commit.assert_not_awaited()
    cache.invalidate.assert_not_awaited()


# 连接配置不合法时由连接校验拒绝且不落库
@pytest.mark.anyio
async def test_write_invalid_connection_config_propagates_validation_error() -> None:
    db = _make_db()
    service, cache, _tools = _make_service()

    with pytest.raises(BusinessException) as error:
        await service.write(
            db,
            _stdio_input(server_name="sse-bad", transport_type="sse", url="ftp://bad"),
        )

    assert error.value.status_code == 400
    db.flush.assert_not_awaited()
    cache.invalidate.assert_not_awaited()


# flush 或 commit 触发唯一约束冲突时回滚事务并抛 409 冲突
@pytest.mark.anyio
@pytest.mark.parametrize("stage", ["flush", "commit"])
async def test_write_integrity_error_rolls_back_and_raises_conflict(
    stage: str,
) -> None:
    db = _make_db()

    async def fail_flush() -> None:
        """在 flush 阶段抛出唯一约束冲突"""
        raise IntegrityError("INSERT", {}, Exception("duplicate"))

    async def fail_commit() -> None:
        """在 commit 阶段抛出唯一约束冲突"""
        raise IntegrityError("COMMIT", {}, Exception("duplicate"))

    db.add.side_effect = lambda row: setattr(row, "id", 3)
    if stage == "flush":
        db.flush.side_effect = fail_flush
    else:
        db.commit.side_effect = fail_commit
    service, cache, _tools = _make_service()

    with pytest.raises(BusinessException) as error:
        await service.write(db, _stdio_input())

    assert error.value.status_code == 409
    assert error.value.error == "CONFLICT"
    db.rollback.assert_awaited_once()
    cache.invalidate.assert_not_awaited()


# 删除仅允许未启用档案，启用中或不存在时拒绝
@pytest.mark.anyio
async def test_remove_checks_existence_and_disabled_state() -> None:
    db = _make_db()
    service, cache, _tools = _make_service()

    with pytest.raises(BusinessException) as missing_error:
        await service.remove(db, 404)
    assert missing_error.value.status_code == 404

    db.get.return_value = _row(2, enabled=1)
    with pytest.raises(BusinessException) as enabled_error:
        await service.remove(db, 2)
    assert enabled_error.value.status_code == 409
    db.delete.assert_not_awaited()

    target = _row(2, enabled=0)
    db.get.return_value = target
    assert await service.remove(db, 2) is None
    db.delete.assert_awaited_once_with(target)
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()
    db.get.assert_awaited_with(McpServerConfig, 2, with_for_update=True)


# 启用时执行连接校验，停用时跳过校验并返回更新后的配置项
@pytest.mark.anyio
async def test_toggle_validates_only_when_enabling() -> None:
    db = _make_db()
    # 停用路径使用缺少命令的非法 stdio 档案也能成功，证明未触发连接校验
    invalid_row = _row(3, command="", enabled=1)
    db.get.return_value = invalid_row
    service, cache, _tools = _make_service()

    enabled_item = await service.toggle(db, 3, 0)
    assert enabled_item.enabled == 0
    db.flush.assert_awaited_once()
    db.commit.assert_awaited_once()
    cache.invalidate.assert_awaited_once()

    invalid_row.command = "npx"
    enabled_item = await service.toggle(db, 3, 1)
    assert enabled_item.enabled == 1
    assert db.flush.await_count == 2
    assert db.commit.await_count == 2
    assert cache.invalidate.await_count == 2

    invalid_row.command = "   "
    with pytest.raises(BusinessException) as error:
        await service.toggle(db, 3, 1)
    assert error.value.status_code == 400
    assert invalid_row.enabled == 1
    assert db.commit.await_count == 2


# 连接测试成功时返回工具总数与前十个工具名称
@pytest.mark.anyio
async def test_test_reports_tool_count_and_caps_sample_names_at_ten() -> None:
    db = _make_db()
    target = _row(4)
    db.get.return_value = target
    service, _cache, tools = _make_service()
    discovered = [SimpleNamespace(name=f"tool_{i}") for i in range(12)]
    tools.discover_server_tools.return_value = discovered

    result = await service.test(db, 4)

    assert result.success is True
    assert result.tool_count == 12
    assert result.tool_names == [f"tool_{i}" for i in range(10)]
    assert result.message == "连接成功"
    db.get.assert_awaited_once_with(McpServerConfig, 4, with_for_update=False)
    tools.discover_server_tools.assert_awaited_once_with(target)


# 连接测试遇到业务异常时返回其错误文案且不向外抛出
@pytest.mark.anyio
async def test_test_converts_business_exception_to_failed_result() -> None:
    db = _make_db()
    db.get.return_value = _row(4)
    service, _cache, tools = _make_service()
    tools.discover_server_tools.side_effect = BusinessException.bad_request(
        "MCP 连接参数被拒绝"
    )

    result = await service.test(db, 4)

    assert result.success is False
    assert result.message == "MCP 连接参数被拒绝"
    assert result.tool_count == 0


# 连接测试遇到普通异常或超时时返回统一失败提示
@pytest.mark.anyio
async def test_test_converts_unexpected_error_and_timeout_to_failed_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _make_db()
    db.get.return_value = _row(4)
    service, _cache, tools = _make_service()
    tools.discover_server_tools.side_effect = RuntimeError("connection refused")

    result = await service.test(db, 4)
    assert result.success is False
    assert result.message == "无法连接 MCP 或发现工具超时"

    tools.discover_server_tools.side_effect = None
    tools.discover_server_tools.return_value = []
    monkeypatch.setattr(asyncio, "timeout", lambda _seconds: _TimeoutContext())

    timeout_result = await service.test(db, 4)
    assert timeout_result.success is False
    assert timeout_result.message == "无法连接 MCP 或发现工具超时"


# 连接测试在档案不存在时抛出 404 且不调用工具发现
@pytest.mark.anyio
async def test_test_missing_row_raises_not_found_without_discovery() -> None:
    db = _make_db()
    service, _cache, tools = _make_service()

    with pytest.raises(BusinessException) as error:
        await service.test(db, 404)

    assert error.value.error == "NOT_FOUND"
    tools.discover_server_tools.assert_not_awaited()


# 工厂函数对相同依赖参数复用 lru_cache 单例
def test_get_mcp_admin_service_caches_singleton_per_dependencies() -> None:
    module.get_mcp_admin_service.cache_clear()
    cache = AsyncMock()
    tools = AsyncMock()
    try:
        first = get_mcp_admin_service(cache, tools)
        second = get_mcp_admin_service(cache, tools)
        assert isinstance(first, McpAdminService)
        assert first is second
    finally:
        module.get_mcp_admin_service.cache_clear()
