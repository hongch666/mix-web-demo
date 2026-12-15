from typing import Annotated

from fastapi import Depends

from app.internal.services import (
    AiCallRecorder,
    ClaudeService,
    DeepseekService,
    GeminiService,
    GlmService,
    GptService,
    QwenService,
    get_ai_call_recorder,
    get_claude_service,
    get_deepseek_service,
    get_gemini_service,
    get_glm_service,
    get_gpt_service,
    get_qwen_service,
)

from .clients import SpringClientDep
from .database import DbSessionFactoryDep
from .mappers import AiHistoryMapperDep, AiUserSummaryMapperDep
from .tools import AgentToolFactoriesDep


def provide_ai_call_recorder(
    session_factory: DbSessionFactoryDep,
) -> AiCallRecorder:
    """装配 AI 调用记录器单例，MySQL 会话工厂由依赖注入提供"""
    return get_ai_call_recorder(session_factory)


def provide_gpt_service(
    ai_history_mapper: AiHistoryMapperDep,
    spring_client: SpringClientDep,
    tool_factories: AgentToolFactoriesDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    ai_call_recorder: Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)],
) -> GptService:
    """装配 GPT 服务单例，依赖 AI 历史与记忆摘要 Mapper、Spring 客户端、agent 工具工厂及调用记录器"""
    return get_gpt_service(
        ai_history_mapper,
        spring_client,
        tool_factories,
        ai_user_summary_mapper,
        ai_call_recorder,
    )


def provide_gemini_service(
    ai_history_mapper: AiHistoryMapperDep,
    spring_client: SpringClientDep,
    tool_factories: AgentToolFactoriesDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    ai_call_recorder: Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)],
) -> GeminiService:
    """装配 Gemini 服务单例，依赖 AI 历史与记忆摘要 Mapper、Spring 客户端、agent 工具工厂及调用记录器"""
    return get_gemini_service(
        ai_history_mapper,
        spring_client,
        tool_factories,
        ai_user_summary_mapper,
        ai_call_recorder,
    )


def provide_glm_service(
    ai_history_mapper: AiHistoryMapperDep,
    spring_client: SpringClientDep,
    tool_factories: AgentToolFactoriesDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    ai_call_recorder: Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)],
) -> GlmService:
    """装配 GLM 服务单例，依赖 AI 历史与记忆摘要 Mapper、Spring 客户端、agent 工具工厂及调用记录器"""
    return get_glm_service(
        ai_history_mapper,
        spring_client,
        tool_factories,
        ai_user_summary_mapper,
        ai_call_recorder,
    )


def provide_deepseek_service(
    ai_history_mapper: AiHistoryMapperDep,
    spring_client: SpringClientDep,
    tool_factories: AgentToolFactoriesDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    ai_call_recorder: Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)],
) -> DeepseekService:
    """装配 DeepSeek 服务单例，依赖 AI 历史与记忆摘要 Mapper、Spring 客户端、agent 工具工厂及调用记录器"""
    return get_deepseek_service(
        ai_history_mapper,
        spring_client,
        tool_factories,
        ai_user_summary_mapper,
        ai_call_recorder,
    )


def provide_claude_service(
    ai_history_mapper: AiHistoryMapperDep,
    spring_client: SpringClientDep,
    tool_factories: AgentToolFactoriesDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    ai_call_recorder: Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)],
) -> ClaudeService:
    """装配 Claude 服务单例，依赖 AI 历史与记忆摘要 Mapper、Spring 客户端、agent 工具工厂及调用记录器"""
    return get_claude_service(
        ai_history_mapper,
        spring_client,
        tool_factories,
        ai_user_summary_mapper,
        ai_call_recorder,
    )


def provide_qwen_service(
    ai_history_mapper: AiHistoryMapperDep,
    spring_client: SpringClientDep,
    tool_factories: AgentToolFactoriesDep,
    ai_user_summary_mapper: AiUserSummaryMapperDep,
    ai_call_recorder: Annotated[AiCallRecorder, Depends(provide_ai_call_recorder)],
) -> QwenService:
    """装配 Qwen 服务单例，依赖 AI 历史与记忆摘要 Mapper、Spring 客户端、agent 工具工厂及调用记录器"""
    return get_qwen_service(
        ai_history_mapper,
        spring_client,
        tool_factories,
        ai_user_summary_mapper,
        ai_call_recorder,
    )


GptServiceDep = Annotated[GptService, Depends(provide_gpt_service)]
GeminiServiceDep = Annotated[GeminiService, Depends(provide_gemini_service)]
GlmServiceDep = Annotated[GlmService, Depends(provide_glm_service)]
DeepseekServiceDep = Annotated[DeepseekService, Depends(provide_deepseek_service)]
ClaudeServiceDep = Annotated[ClaudeService, Depends(provide_claude_service)]
QwenServiceDep = Annotated[QwenService, Depends(provide_qwen_service)]
