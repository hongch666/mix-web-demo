from typing import Annotated

from fastapi import Depends

from app.internal.agents import MCPServerTools
from app.internal.cache import get_ai_user_config_cache, get_mcp_config_cache
from app.internal.clients import get_gozero_client, get_nestjs_client, get_spring_client
from app.internal.crud import (
    get_ai_call_mapper,
    get_ai_history_mapper,
    get_ai_user_config_mapper,
    get_ai_user_summary_mapper,
    get_mcp_server_config_mapper,
)
from app.internal.services import (
    AiCallRecorder,
    AiServiceRegistry,
    get_ai_call_recorder,
    get_ai_service_registry,
)

from .database import provide_db_session_factory
from .logger import provide_logger
from .mappers import (
    AiCallMapperDep,
    AiHistoryMapperDep,
    AiUserSummaryMapperDep,
    McpServerConfigMapperDep,
    provide_vector_store_mapper,
)
from .tools import AgentToolFactoriesDep, build_agent_tool_factories, provide_mcp_tools


def provide_ai_call_recorder(ai_call_mapper: AiCallMapperDep) -> AiCallRecorder:
    return get_ai_call_recorder(ai_call_mapper)


def provide_ai_service_registry(
    ai_history_mapper: AiHistoryMapperDep,
    tool_factories: AgentToolFactoriesDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    recorder: Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)],
    mcp_mapper: McpServerConfigMapperDep,
    mcp_tools: Annotated[MCPServerTools, Depends(provide_mcp_tools)],
) -> AiServiceRegistry:
    return get_ai_service_registry(
        get_ai_user_config_mapper(),
        get_ai_user_config_cache(),
        ai_history_mapper,
        tool_factories,
        ai_user_summary_mapper,
        recorder,
        get_mcp_config_cache(),
        mcp_mapper,
        mcp_tools,
    )


def resolve_ai_service_registry() -> AiServiceRegistry:
    """非请求链路（gRPC Servicer 等）复用请求链路的单例依赖解析 AiServiceRegistry"""
    mcp_mapper = get_mcp_server_config_mapper()
    ai_call_mapper = get_ai_call_mapper(provide_db_session_factory())
    logger = provide_logger()
    return provide_ai_service_registry(
        get_ai_history_mapper(),
        build_agent_tool_factories(
            get_spring_client(),
            get_gozero_client(),
            get_nestjs_client(),
            provide_vector_store_mapper(logger),
            mcp_mapper,
            ai_call_mapper,
        ),
        get_ai_user_summary_mapper(),
        provide_ai_call_recorder(ai_call_mapper),
        mcp_mapper,
        provide_mcp_tools(mcp_mapper),
    )


AiServiceRegistryDep = Annotated[
    AiServiceRegistry, Depends(provide_ai_service_registry)
]
