import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from typing import Any, Optional

import grpc.aio
import httpx
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import Logger, drain_inflight_background_tasks
from app.core.client import (
    get_grpc_internal_client,
    set_internal_http_client,
    set_shared_http_client,
    start_nacos,
)
from app.core.config import load_config
from app.core.constants import Messages
from app.core.db import (
    AsyncSessionLocal,
    RabbitMQClient,
    async_engine,
    dispose_clickhouse_async_engine,
    get_neo4j_client,
    get_rabbitmq_client,
    init_databases_async,
)
from app.core.telemetry import monitor_asyncio_tasks, shutdown_telemetry
from app.dependencies import resolve_analyze_service
from app.internal.agents import (
    init_langsmith,
    load_langsmith_config,
    shutdown_langsmith,
)
from app.internal.cache import (
    get_ai_user_config_cache,
    start_cache_invalidation_subscriber,
    stop_cache_invalidation_subscriber,
)
from app.internal.clients import get_nestjs_client, get_spring_client
from app.internal.models import (
    AiCall,
    AiHistory,
    AiUserConfig,
    AiUserSummary,
    McpServerConfig,
)
from app.internal.mq import SyncEventConsumerManager
from app.internal.rpc import start_grpc_server
from app.internal.services import AnalyzeService
from app.internal.tasks import resolve_task_enabled, start_scheduler

# 加载服务器配置
server_config: dict[str, Any] = load_config("server")
IP: str = str(server_config["ip"])
PORT: int = server_config["port"]
SERVER_MODE: str = str(server_config["mode"])

# 导入并保留实体引用，确保模型已注册到 Base.metadata
SQLALCHEMY_MODELS: tuple[
    type[AiCall]
    | type[AiHistory]
    | type[AiUserConfig]
    | type[AiUserSummary]
    | type[McpServerConfig],
    ...,
] = (
    AiCall,
    AiHistory,
    AiUserConfig,
    AiUserSummary,
    McpServerConfig,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    """应用生命周期管理：启动时初始化 LangSmith、创建业务与数仓表、注册 Nacos、连接 Neo4j 与 RabbitMQ、启动定时任务调度器和内外网 httpx 连接池，关闭时按序释放全部资源"""

    # 定时任务调度器
    scheduler: Optional[AsyncIOScheduler] = None
    asyncio_task_monitor: Optional[asyncio.Task[None]] = None
    sync_event_consumer: Optional[SyncEventConsumerManager] = None
    grpc_server: Optional[grpc.aio.Server] = None
    grpc_server_cfg: dict[str, Any] = (load_config("grpc") or {}).get("server") or {}
    grpc_port: int = int(grpc_server_cfg.get("port", 18084))

    # LangSmith 初始化（追踪关闭或失败时均不阻断业务启动）
    langsmith_config = load_langsmith_config()
    init_langsmith(langsmith_config)

    # 初始化数据库：业务表、数仓表、向量索引
    if await init_databases_async():
        await get_ai_user_config_cache().invalidate()

    # 核心数据库依赖就绪后再启动 gRPC 监听，避免下游在 DB 未就绪时打到本实例
    grpc_enabled_raw: Any = grpc_server_cfg.get("enabled", True)
    grpc_enabled: bool = (
        grpc_enabled_raw
        if isinstance(grpc_enabled_raw, bool)
        else str(grpc_enabled_raw).strip().lower() in ("1", "true", "yes", "on")
    )
    if grpc_enabled:
        try:
            grpc_server = await start_grpc_server(port=grpc_port)
        except Exception as error:
            grpc_server = None
            Logger.error(
                f"[gRPC] server start failed service=fastapi port={grpc_port} "
                f"error={type(error).__name__}: {error} "
                f"{Messages.GRPC_SERVER_HTTP_ONLY_SUFFIX}"
            )

    # 注册 Nacos 服务
    instance_metadata = (
        {"grpc_port": str(grpc_port)} if grpc_server is not None else None
    )
    start_nacos(ip=IP, port=PORT, metadata=instance_metadata)
    Logger.info(Messages.NACOS_REGISTER_SUCCESS)

    # 初始化 Neo4j（neomodel 全进程单连接；失败不阻断启动，查询时按需重连）
    await get_neo4j_client().connect()

    # 初始化 RabbitMQ 连接（RobustConnection 后续自动处理重连）
    rabbitmq_client: Optional[RabbitMQClient] = get_rabbitmq_client()
    if rabbitmq_client:
        await rabbitmq_client.connect()
    else:
        Logger.warning(Messages.RABBITMQ_CLIENT_NOT_INITIALIZED_MESSAGE)

    # 启动同步增量事件 MQ 消费者，连接不可用时跳过且不阻断服务启动
    if rabbitmq_client is not None:
        try:
            sync_event_consumer = SyncEventConsumerManager(rabbitmq_client)
            await sync_event_consumer.start()
        except Exception as error:
            Logger.error(Messages.SYNC_EVENT_CONSUMER_START_FAILED(error))
            if sync_event_consumer is not None:
                await sync_event_consumer.stop()
            sync_event_consumer = None

    # 启动缓存失效广播订阅（Redis 不可用时订阅自动跳过）
    await start_cache_invalidation_subscriber()

    analyze_service: AnalyzeService = resolve_analyze_service()

    def db_factory() -> AsyncSession:
        """构造一个新的异步数据库会话，供定时任务执行时使用"""
        return AsyncSessionLocal()

    # 先初始化跨服务调用的 httpx 长连接池，确保调度器启动即执行的任务能拿到 HTTP 客户端
    remote_call_config: dict[str, Any] = load_config("remote_call")
    default_timeout: float = float(remote_call_config["timeout"])
    # 内网服务间调用固定 trust_env=False，忽略容器内由 Docker CLI 注入的 HTTP(S)_PROXY
    internal_http_client = httpx.AsyncClient(
        trust_env=False,
        timeout=httpx.Timeout(default_timeout, connect=min(5.0, default_timeout)),
        limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
    )
    set_internal_http_client(internal_http_client)
    Logger.info(Messages.HTTP_CLIENT_INTERNAL_POOL_INITIALIZED)

    # 外部资源抓取（网页、PDF 等）保留环境代理
    shared_http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(default_timeout, connect=min(5.0, default_timeout)),
        limits=httpx.Limits(max_keepalive_connections=20, max_connections=50),
    )
    set_shared_http_client(shared_http_client)
    Logger.info(Messages.HTTP_CLIENT_POOL_INITIALIZED)

    # 定时任务开关关闭时不注册本地调度任务，任务改由外部调度器（DolphinScheduler）触发 /task/* 接口
    if resolve_task_enabled(load_config("task")):
        scheduler = start_scheduler(
            analyze_service=analyze_service,
            db_factory=db_factory,
            nestjs_client=get_nestjs_client(),
            spring_client=get_spring_client(),
        )
    else:
        Logger.info(Messages.SCHEDULER_DISABLED)

    # 指标端点启用时定期采集当前事件循环中的 asyncio task 数量
    if load_config("telemetry")["enabled"]:
        asyncio_task_monitor = asyncio.create_task(monitor_asyncio_tasks())

    # 应用启动日志
    Logger.info(Messages.STARTUP_MESSAGE)
    Logger.info(Messages.STARTUP_SERVER_MODE(SERVER_MODE))
    Logger.info(Messages.STARTUP_SERVICE_ADDRESS(IP, PORT))
    Logger.info(Messages.STARTUP_SWAGGER_ADDRESS(IP, PORT))
    Logger.info(Messages.STARTUP_REDOC_ADDRESS(IP, PORT))

    yield

    # 先停止产生新后台任务的来源：调度器与 task 指标采集器（在途调度任务已由 spawn_tracked_background_task 独立跟踪）
    if scheduler:
        scheduler.shutdown(wait=True)
        Logger.info(Messages.SCHEDULER_STOPPED)
    if asyncio_task_monitor is not None:
        asyncio_task_monitor.cancel()
        with suppress(asyncio.CancelledError):
            await asyncio_task_monitor

    # 停止同步增量事件 MQ 消费者与缓存广播订阅，停止接收新消息并等待在途回调退出
    if sync_event_consumer is not None:
        await sync_event_consumer.stop()
    await stop_cache_invalidation_subscriber()

    # 在释放 gRPC 客户端、数据库与 HTTP 连接池之前，先等待全部在途后台任务 drain 完成
    await drain_inflight_background_tasks()

    # drain 完成后再优雅停止入站 gRPC 服务端并关闭出站 gRPC 客户端连接池
    if grpc_server is not None:
        await grpc_server.stop(grace=5)
    await get_grpc_internal_client().close()

    # 应用关闭时清理数据库连接池
    await get_neo4j_client().close()
    await dispose_clickhouse_async_engine()
    await async_engine.dispose()

    # 应用关闭时清理 httpx 连接池
    await internal_http_client.aclose()
    Logger.info(Messages.HTTP_CLIENT_INTERNAL_POOL_CLOSED)
    await shared_http_client.aclose()
    Logger.info(Messages.HTTP_CLIENT_POOL_CLOSED)

    # 应用关闭时清理 RabbitMQ 连接
    if rabbitmq_client:
        await rabbitmq_client.close_async()
        Logger.info(Messages.RABBITMQ_CONNECTION_CLOSED_MESSAGE)

    # LangSmith 关闭（flush 缓冲区）
    shutdown_langsmith()
    await asyncio.to_thread(shutdown_telemetry)
