from typing import Annotated

from fastapi import Depends

from app.core.db import get_clickhouse_session_factory
from app.internal.crud import (
    AiCallMapper,
    AiHistoryMapper,
    AiUserSummaryMapper,
    ApiLogMapper,
    ArticleMapper,
    McpServerConfigMapper,
    UserMapper,
    VectorMapper,
    get_ai_call_mapper,
    get_ai_history_mapper,
    get_ai_user_summary_mapper,
    get_api_log_mapper,
    get_article_mapper,
    get_mcp_server_config_mapper,
    get_user_mapper,
    get_vector_store_mapper,
)

from .database import ClickHouseSessionFactoryDep, DbSessionFactoryDep
from .logger import LoggerDep


def provide_api_log_mapper(
    session_factory: ClickHouseSessionFactoryDep,
) -> ApiLogMapper:
    """装配 API 日志数仓 Mapper 单例，ClickHouse 会话工厂来自 core.db"""
    return get_api_log_mapper(session_factory)


def provide_article_mapper(
    session_factory: ClickHouseSessionFactoryDep,
) -> ArticleMapper:
    """装配文章数仓 Mapper 单例，ClickHouse 会话工厂来自 core.db"""
    return get_article_mapper(session_factory)


def provide_user_mapper(
    session_factory: ClickHouseSessionFactoryDep,
) -> UserMapper:
    """装配用户分析数仓 Mapper 单例，ClickHouse 会话工厂来自 core.db"""
    return get_user_mapper(session_factory)


def provide_vector_store_mapper(logger: LoggerDep) -> VectorMapper:
    """装配 PGVector 向量库 Mapper 单例，logger 由 FastAPI 依赖注入提供"""
    return get_vector_store_mapper(logger)


def provide_ai_call_mapper(
    session_factory: DbSessionFactoryDep,
) -> AiCallMapper:
    """装配 AI 调用记录 Mapper 单例，MySQL 会话工厂来自依赖注入"""
    return get_ai_call_mapper(session_factory)


def resolve_article_mapper() -> ArticleMapper:
    """在调度器等非请求链路中解析文章数仓 Mapper"""
    return get_article_mapper(get_clickhouse_session_factory())


AiCallMapperDep = Annotated[AiCallMapper, Depends(provide_ai_call_mapper)]
AiHistoryMapperDep = Annotated[AiHistoryMapper, Depends(get_ai_history_mapper)]
AiUserSummaryMapperDep = Annotated[
    AiUserSummaryMapper, Depends(get_ai_user_summary_mapper)
]
ApiLogMapperDep = Annotated[ApiLogMapper, Depends(provide_api_log_mapper)]
ArticleMapperDep = Annotated[ArticleMapper, Depends(provide_article_mapper)]
McpServerConfigMapperDep = Annotated[
    McpServerConfigMapper, Depends(get_mcp_server_config_mapper)
]
UserMapperDep = Annotated[UserMapper, Depends(provide_user_mapper)]
VectorMapperDep = Annotated[VectorMapper, Depends(provide_vector_store_mapper)]
