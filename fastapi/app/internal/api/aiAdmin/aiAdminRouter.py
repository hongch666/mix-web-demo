from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request

from app.core.base import ApiResponse, success
from app.core.decorators import log, logWithConfig, requireAdmin, requireInternalToken
from app.dependencies import AiServiceRegistryDep, AiUserAdminServiceDep, DbSession
from app.internal.schemas import (
    AiEnabledUpdate,
    AiModelCreate,
    AiSortUpdate,
    AiUserBinding,
    AiUserConfigData,
    AiUserCreate,
    AiUserItem,
    AiUserPage,
    AiUserUpdate,
)

router = APIRouter(prefix="/ai-users", tags=["AI 管理"])
PositiveId = Annotated[int, Path(gt=0)]


@router.get(
    "", response_model=ApiResponse[AiUserPage], summary="查询 AI 用户与模型配置"
)
@log("查询 AI 用户配置")
@requireAdmin
async def list_ai_users(
    service: AiUserAdminServiceDep,
    db: DbSession,
    keyword: Annotated[str, Query(max_length=64)] = "",
    enabled: Literal["0", "1"] | None = None,
    configured: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=500)] = 20,
) -> ApiResponse[AiUserPage]:
    return success(
        await service.list_users(
            db,
            keyword.strip(),
            int(enabled) if enabled is not None else None,
            configured,
            page,
            size,
        )
    )


@router.get(
    "/spring-candidates",
    response_model=ApiResponse[list[AiUserItem]],
    summary="查询未配置 AI 用户",
)
@log("查询未配置 AI 用户")
@requireAdmin
async def list_candidates(
    service: AiUserAdminServiceDep, db: DbSession
) -> ApiResponse[list[AiUserItem]]:
    items = await service.list_users(db, "", None, False, 1, 500)
    return success(items.items)


@router.get(
    "/internal/configured-user-ids",
    response_model=ApiResponse[list[int]],
    summary="查询已配置 AI 作者 ID",
)
@log("内部查询已配置 AI 作者", skip_mq=True)
@requireInternalToken
async def configured_users(
    http_request: Request, registry: AiServiceRegistryDep
) -> ApiResponse[list[int]]:
    return success([config.user_id for config in await registry.configs()])


@router.post(
    "", response_model=ApiResponse[AiUserConfigData], summary="新增 AI 用户与模型配置"
)
@logWithConfig("新增 AI 用户", exclude_fields=["email"])
@requireAdmin
async def create_ai_user(
    request: AiUserCreate, service: AiUserAdminServiceDep, db: DbSession
) -> ApiResponse[AiUserConfigData]:
    return success(await service.create(db, request))


@router.put(
    "/{user_id}",
    response_model=ApiResponse[AiUserConfigData],
    summary="修改 AI 用户和模型配置",
)
@logWithConfig("修改 AI 用户", exclude_fields=["email"])
@requireAdmin
async def update_ai_user(
    user_id: PositiveId,
    request: AiUserUpdate,
    service: AiUserAdminServiceDep,
    db: DbSession,
) -> ApiResponse[AiUserConfigData]:
    return success(await service.update(db, user_id, request))


@router.patch(
    "/enabled/{user_id}",
    response_model=ApiResponse[AiUserConfigData],
    summary="启停 AI 模型",
)
@log("启停 AI 模型")
@requireAdmin
async def toggle_ai_user(
    user_id: PositiveId,
    request: AiEnabledUpdate,
    service: AiUserAdminServiceDep,
    db: DbSession,
) -> ApiResponse[AiUserConfigData]:
    return success(await service.toggle(db, user_id, request.enabled))


@router.patch(
    "/sort/{user_id}",
    response_model=ApiResponse[AiUserConfigData],
    summary="调整 AI 模型展示顺序",
)
@log("调整 AI 模型展示顺序")
@requireAdmin
async def move_ai_user(
    user_id: PositiveId,
    request: AiSortUpdate,
    service: AiUserAdminServiceDep,
    db: DbSession,
) -> ApiResponse[AiUserConfigData]:
    """按展示顺序上移或下移 AI 模型配置"""
    return success(await service.move(db, user_id, request.direction))


@router.post(
    "/config/{user_id}",
    response_model=ApiResponse[AiUserConfigData],
    summary="补建 AI 模型配置",
)
@log("补建 AI 模型配置")
@requireAdmin
async def create_model_config(
    user_id: PositiveId,
    request: AiModelCreate,
    service: AiUserAdminServiceDep,
    db: DbSession,
) -> ApiResponse[AiUserConfigData]:
    return success(await service.create_config(db, user_id, request))


@router.put(
    "/config/binding/{config_id}",
    response_model=ApiResponse[AiUserConfigData],
    summary="改绑 AI 用户",
)
@log("改绑 AI 用户")
@requireAdmin
async def rebind_model(
    config_id: PositiveId,
    request: AiUserBinding,
    service: AiUserAdminServiceDep,
    db: DbSession,
) -> ApiResponse[AiUserConfigData]:
    return success(await service.rebind(db, config_id, request.user_id))


@router.delete(
    "/config/{user_id}", response_model=ApiResponse[None], summary="移除 AI 模型配置"
)
@log("移除 AI 模型配置")
@requireAdmin
async def remove_model(
    user_id: PositiveId, service: AiUserAdminServiceDep, db: DbSession
) -> ApiResponse[None]:
    await service.remove(db, user_id)
    return success()
