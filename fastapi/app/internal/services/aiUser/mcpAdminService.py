import asyncio
from datetime import datetime
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Messages
from app.core.errors import BusinessException
from app.internal.agents import MCPServerTools, validate_mcp_connection
from app.internal.cache import McpConfigCache
from app.internal.models import McpServerConfig
from app.internal.schemas import (
    McpConfigInput,
    McpConfigItem,
    McpConfigPage,
    McpTestResult,
)

_MASK = "******"


def _mask(fields: dict[str, str] | None) -> dict[str, str] | None:
    return {key: _MASK for key in fields} if fields else None


def _mask_args(args: list[str] | None) -> list[str] | None:
    """命令参数非空时逐项替换为掩码"""
    return [_MASK for _ in args] if args else None


def _credentials(
    old: dict[str, str] | None, new: dict[str, str] | None
) -> dict[str, str] | None:
    if new is None:
        return old
    values = {
        key: (old or {}).get(key, "") if value == _MASK else value
        for key, value in new.items()
    }
    return {key: value for key, value in values.items() if value}


def _args_credentials(old: list[str] | None, new: list[str] | None) -> list[str] | None:
    """合并命令参数，掩码项按位置沿用旧值，其余使用新值"""
    if new is None:
        return old
    old_values = old or []
    return [
        old_values[index] if value == _MASK and index < len(old_values) else value
        for index, value in enumerate(new)
    ]


class McpAdminService:
    """管理所有启用 AI 共用的 MCP 档案"""

    def __init__(self, cache: McpConfigCache, tools: MCPServerTools) -> None:
        self._cache = cache
        self._tools = tools

    async def list(self, db: AsyncSession, keyword: str) -> McpConfigPage:
        rows = await db.scalars(
            select(McpServerConfig).order_by(
                McpServerConfig.enabled.desc(), McpServerConfig.id
            )
        )
        items = [
            self._item(row)
            for row in rows
            if keyword.casefold() in row.server_name.casefold()
        ]
        return McpConfigPage(items=items, total=len(items))

    async def write(
        self, db: AsyncSession, request: McpConfigInput, row_id: int | None = None
    ) -> McpConfigItem:
        row = (
            await self._require_row(db, row_id, lock=True)
            if row_id
            else McpServerConfig(enabled=0)
        )
        if row_id and row.server_name != request.server_name:
            raise BusinessException.bad_request(Messages.MCP_PROFILE_NAME_IMMUTABLE)
        row.server_name = request.server_name
        row.transport_type = request.transport_type
        row.description = request.description
        row.updated_at = datetime.now()
        stdio = request.transport_type == "stdio"
        row.command = request.command if stdio else None
        row.args_json = (
            _args_credentials(row.args_json, request.args) if stdio else None
        )
        row.env_json = _credentials(row.env_json, request.env) if stdio else None
        row.url = request.url if not stdio else None
        row.headers_json = (
            _credentials(row.headers_json, request.headers) if not stdio else None
        )
        validate_mcp_connection(row)
        db.add(row)
        try:
            await db.flush()
            item = self._item(row)
            await db.commit()
        except IntegrityError as error:
            await db.rollback()
            raise BusinessException.conflict(
                Messages.MCP_PROFILE_NAME_CONFLICT
            ) from error
        await self._cache.invalidate()
        return item

    async def remove(self, db: AsyncSession, row_id: int) -> None:
        row = await self._require_row(db, row_id, lock=True)
        if row.enabled:
            raise BusinessException.conflict(Messages.MCP_PROFILE_DISABLE_REQUIRED)
        await db.delete(row)
        await db.commit()
        await self._cache.invalidate()

    async def toggle(
        self, db: AsyncSession, row_id: int, enabled: int
    ) -> McpConfigItem:
        """独立启停指定档案并失效共用工具缓存"""
        row = await self._require_row(db, row_id, lock=True)
        if enabled:
            validate_mcp_connection(row)
        row.enabled = enabled
        row.updated_at = datetime.now()
        await db.flush()
        item = self._item(row)
        await db.commit()
        await self._cache.invalidate()
        return item

    async def test(self, db: AsyncSession, row_id: int) -> McpTestResult:
        row = await self._require_row(db, row_id)
        try:
            async with asyncio.timeout(5):
                tools = await self._tools.discover_server_tools(row)
        except BusinessException as error:
            return McpTestResult(success=False, message=error.message)
        except Exception:
            return McpTestResult(success=False, message=Messages.MCP_TEST_TIMEOUT)
        return McpTestResult(
            success=True,
            tool_count=len(tools),
            tool_names=[tool.name for tool in tools[:10]],
            message=Messages.MCP_TEST_SUCCESS,
        )

    @staticmethod
    async def _require_row(
        db: AsyncSession, row_id: int, *, lock: bool = False
    ) -> McpServerConfig:
        row = await db.get(McpServerConfig, row_id, with_for_update=lock)
        if row is None:
            raise BusinessException.not_found(Messages.MCP_PROFILE_NOT_FOUND)
        return row

    @staticmethod
    def _item(row: McpServerConfig) -> McpConfigItem:
        return McpConfigItem(
            id=row.id,
            server_name=row.server_name,
            transport_type=row.transport_type,
            command=row.command,
            args=_mask_args(row.args_json),
            url=row.url,
            description=row.description,
            env=_mask(row.env_json),
            headers=_mask(row.headers_json),
            enabled=row.enabled,
            updated_at=row.updated_at,
        )


@lru_cache
def get_mcp_admin_service(
    cache: McpConfigCache, tools: MCPServerTools
) -> McpAdminService:
    return McpAdminService(cache, tools)
