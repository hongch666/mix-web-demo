from typing import Annotated

from fastapi import Depends

from app.internal.agents import MCPServerTools
from app.internal.cache import get_ai_user_config_cache, get_mcp_config_cache
from app.internal.crud import get_ai_user_config_mapper
from app.internal.services import (
    AiCallRecorder,
    AiServiceRegistry,
    get_ai_call_recorder,
    get_ai_service_registry,
)

from .mappers import (
    AiCallMapperDep,
    AiHistoryMapperDep,
    AiUserSummaryMapperDep,
    McpServerConfigMapperDep,
)
from .tools import AgentToolFactoriesDep, provide_mcp_tools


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


AiServiceRegistryDep = Annotated[
    AiServiceRegistry, Depends(provide_ai_service_registry)
]
