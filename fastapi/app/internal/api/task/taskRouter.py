from fastapi import APIRouter, BackgroundTasks, Body, Query, Request

from app.core.base import ApiResponse, success
from app.core.constants import SwaggerConfig
from app.core.decorators import log, requireInternalToken
from app.dependencies import TaskServiceDep
from app.internal.schemas import Neo4jSyncDTO, VectorSyncDTO, WarehouseSyncDTO

router: APIRouter = APIRouter(
    prefix="/task",
    tags=["定时任务模块"],
)


# 手动触发更新分析接口缓存定时任务接口
@router.post(
    "/update-analyze-caches",
    summary="更新分析接口缓存",
    description="手动触发更新分析接口缓存的定时任务",
    response_model=ApiResponse[None],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@requireInternalToken
@log("手动触发更新分析接口缓存任务", skip_mq=True)
async def task_update_analyze_caches(
    request: Request,
    background_tasks: BackgroundTasks,
    task_service: TaskServiceDep,
) -> ApiResponse:
    """手动触发更新分析接口缓存任务接口"""

    task_service.trigger_update_analyze_caches(background_tasks)
    return success()


# 手动触发向量数据库同步任务接口
@router.post(
    "/vector",
    summary="手动触发向量数据库同步任务",
    description="手动触发同步文章数据PostgreSQL向量数据库的定时任务",
    response_model=ApiResponse[None],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@requireInternalToken
@log("手动触发向量数据库同步任务", skip_mq=True)
async def task_export_vector(
    request: Request,
    background_tasks: BackgroundTasks,
    task_service: TaskServiceDep,
    payload: VectorSyncDTO = Body(default_factory=VectorSyncDTO),
) -> ApiResponse:
    """手动触发向量数据库同步任务接口

    携带文章主键时按主键精确同步，否则执行全量增量同步
    """

    task_service.trigger_vector_sync(
        background_tasks,
        payload.change_type,
        payload.ids,
    )
    return success()


# 手动触发初始化文章内容 hash 缓存任务接口
@router.post(
    "/init-hash-cache",
    summary="初始化文章内容 hash 缓存",
    description="为所有已发布的文章初始化内容 hash 缓存，用于生产环境已有大量文章和向量库数据，但缺少 hash 缓存的场景，此操作只生成 hash，不进行向量同步",
    response_model=ApiResponse[None],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@requireInternalToken
@log("初始化文章内容 hash 缓存", skip_mq=True)
async def task_init_hash_cache(
    request: Request,
    background_tasks: BackgroundTasks,
    task_service: TaskServiceDep,
) -> ApiResponse:
    """初始化文章内容 hash 缓存接口"""

    task_service.trigger_init_hash_cache(background_tasks)
    return success()


# 手动触发清除分析相关缓存任务接口
@router.post(
    "/clear-analyze-caches",
    summary="清除分析相关缓存",
    description="删除所有文章分析相关的缓存数据（包括 Top10、分类统计、月度统计、词云、统计信息等），用于远程触发缓存更新",
    response_model=ApiResponse[None],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@requireInternalToken
@log("清除分析相关缓存", skip_mq=True)
async def task_clear_analyze_caches(
    request: Request,
    background_tasks: BackgroundTasks,
    task_service: TaskServiceDep,
) -> ApiResponse:
    """清除所有分析相关缓存接口"""

    task_service.trigger_clear_analyze_caches(background_tasks)
    return success()


# 手动触发同步 MySQL 到 Neo4j 知识图谱任务接口
@router.post(
    "/sync-neo4j",
    summary="手动触发同步 MySQL 到 Neo4j 知识图谱任务",
    description="手动触发同步 MySQL 数据到 Neo4j 知识图谱的定时任务，force_full=true 时执行全量同步（含安全清理，用于兜底清理 MySQL 已删除数据）",
    response_model=ApiResponse[None],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@requireInternalToken
@log("手动触发同步 MySQL 到 Neo4j 知识图谱任务", skip_mq=True)
async def task_sync_neo4j(
    request: Request,
    background_tasks: BackgroundTasks,
    task_service: TaskServiceDep,
    force_full: bool = Query(
        default=False, description="是否全量同步（含清理），默认增量同步"
    ),
    payload: Neo4jSyncDTO = Body(default_factory=Neo4jSyncDTO),
) -> ApiResponse:
    """手动触发同步 MySQL 到 Neo4j 知识图谱任务接口

    携带变更事件时按主键精确同步，否则执行全量或增量同步
    """

    events = [event.model_dump() for event in payload.events]
    full_sync = force_full or payload.force_full
    task_service.trigger_neo4j_sync(background_tasks, events, full_sync)
    return success()


# 手动触发同步业务数据到 ClickHouse 数仓任务接口
@router.post(
    "/sync-warehouse",
    summary="手动触发 ClickHouse 数仓同步任务",
    description="通过 Spring 和 NestJS 内部接口同步业务数据到 ClickHouse，并刷新数仓汇总表",
    response_model=ApiResponse[None],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@requireInternalToken
@log("手动触发 ClickHouse 数仓同步任务", skip_mq=True)
async def task_sync_warehouse(
    request: Request,
    background_tasks: BackgroundTasks,
    task_service: TaskServiceDep,
    payload: WarehouseSyncDTO = Body(default_factory=WarehouseSyncDTO),
) -> ApiResponse:
    """手动触发 ClickHouse 数仓同步任务接口

    携带资源名时只同步对应源表，否则全表同步
    """

    events = [event.model_dump() for event in payload.events]
    task_service.trigger_warehouse_sync(
        background_tasks, resources=payload.resources, events=events
    )
    return success()
