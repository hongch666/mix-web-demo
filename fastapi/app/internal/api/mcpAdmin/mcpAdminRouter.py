from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.core.base import ApiResponse, success
from app.core.decorators import log, logWithConfig, requireAdmin
from app.dependencies import DbSession, McpAdminServiceDep
from app.internal.schemas import (
    AiEnabledUpdate,
    McpConfigInput,
    McpConfigItem,
    McpConfigPage,
    McpTestResult,
)

router = APIRouter(prefix="/mcp-servers", tags=["MCP 管理"])
PositiveId = Annotated[int, Path(gt=0)]


@router.get("", response_model=ApiResponse[McpConfigPage], summary="查询 MCP 档案")
@log("查询 MCP 档案")
@requireAdmin
async def list_servers(
    service: McpAdminServiceDep,
    db: DbSession,
    keyword: Annotated[str, Query(max_length=64)] = "",
) -> ApiResponse[McpConfigPage]:
    return success(await service.list(db, keyword.strip()))


@router.post("", response_model=ApiResponse[McpConfigItem], summary="新增 MCP 档案")
@logWithConfig(
    "新增 MCP 档案", exclude_fields=["env", "headers", "url", "args", "command"]
)
@requireAdmin
async def create_server(
    request: McpConfigInput, service: McpAdminServiceDep, db: DbSession
) -> ApiResponse[McpConfigItem]:
    return success(await service.write(db, request))


@router.put(
    "/{server_id}", response_model=ApiResponse[McpConfigItem], summary="修改 MCP 档案"
)
@logWithConfig(
    "修改 MCP 档案", exclude_fields=["env", "headers", "url", "args", "command"]
)
@requireAdmin
async def update_server(
    server_id: PositiveId,
    request: McpConfigInput,
    service: McpAdminServiceDep,
    db: DbSession,
) -> ApiResponse[McpConfigItem]:
    return success(await service.write(db, request, server_id))


@router.patch(
    "/{server_id}/enabled",
    response_model=ApiResponse[McpConfigItem],
    summary="启停 MCP 档案",
)
@log("启停 MCP 档案")
@requireAdmin
async def toggle_server(
    server_id: PositiveId,
    request: AiEnabledUpdate,
    service: McpAdminServiceDep,
    db: DbSession,
) -> ApiResponse[McpConfigItem]:
    return success(await service.toggle(db, server_id, request.enabled))


@router.delete(
    "/{server_id}", response_model=ApiResponse[None], summary="删除 MCP 档案"
)
@log("删除 MCP 档案")
@requireAdmin
async def remove_server(
    server_id: PositiveId, service: McpAdminServiceDep, db: DbSession
) -> ApiResponse[None]:
    await service.remove(db, server_id)
    return success()


@router.post(
    "/{server_id}/test",
    response_model=ApiResponse[McpTestResult],
    summary="测试 MCP 档案",
)
@log("测试 MCP 档案", skip_mq=True)
@requireAdmin
async def test_server(
    server_id: PositiveId, service: McpAdminServiceDep, db: DbSession
) -> ApiResponse[McpTestResult]:
    return success(await service.test(db, server_id))
