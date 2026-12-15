from functools import lru_cache
from typing import Optional

from app.internal.agents import AgentToolFactories
from app.internal.clients import SpringClient
from app.internal.crud import AiHistoryMapper, AiUserSummaryMapper

from ..aiCallRecorder import AiCallRecorder
from ..baseAIService import BaseAiService


class QwenService(BaseAiService):
    """通义千问模型服务"""

    def __init__(
        self,
        ai_history_mapper: AiHistoryMapper,
        spring_client: SpringClient,
        tool_factories: Optional[AgentToolFactories] = None,
        ai_user_summary_mapper: Optional[AiUserSummaryMapper] = None,
        ai_call_recorder: Optional[AiCallRecorder] = None,
    ) -> None:
        """以通义千问服务名与模型配置键初始化基类，并注入 Spring 客户端"""
        super().__init__(
            ai_history_mapper,
            service_name="Qwen",
            config_section="closeai",
            model_config_key="qwen_model_name",
            tool_factories=tool_factories,
            ai_user_summary_mapper=ai_user_summary_mapper,
            ai_call_recorder=ai_call_recorder,
        )
        self._spring_client: SpringClient = spring_client


@lru_cache
def get_qwen_service(
    ai_history_mapper: AiHistoryMapper,
    spring_client: SpringClient,
    tool_factories: Optional[AgentToolFactories] = None,
    ai_user_summary_mapper: Optional[AiUserSummaryMapper] = None,
    ai_call_recorder: Optional[AiCallRecorder] = None,
) -> QwenService:
    """获取通义千问服务单例实例"""
    return QwenService(
        ai_history_mapper,
        spring_client,
        tool_factories,
        ai_user_summary_mapper,
        ai_call_recorder,
    )
