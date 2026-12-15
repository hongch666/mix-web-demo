from functools import lru_cache
from typing import Optional

from app.core.base import Logger
from app.core.constants import Messages
from app.internal.crud import AiCallMapper
from app.internal.models import AiCall


class AiCallRecorder:
    """AI 调用记录器，负责把模型调用元数据整理为审计实体并委托 Mapper 写入"""

    def __init__(self, ai_call_mapper: AiCallMapper) -> None:
        """注入 AI 调用记录 Mapper，数据库持久化统一由 Mapper 负责"""
        self._ai_call_mapper: AiCallMapper = ai_call_mapper

    async def record(
        self,
        *,
        user_id: Optional[int],
        scene: str,
        provider: str,
        model: str,
        streaming: bool,
        status: str,
        duration_ms: int,
        input_chars: int,
        output_chars: int,
        error_message: Optional[str] = None,
        run_id: Optional[str] = None,
        input_tokens: int = 0,
        output_tokens: int = 0,
    ) -> None:
        """写入一条 AI 调用记录，异常只记录告警不向上抛出，避免审计失败影响模型调用"""
        try:
            await self._ai_call_mapper.create_ai_call_async(
                AiCall(
                    run_id=run_id[:64] if run_id else None,
                    user_id=user_id,
                    scene=scene,
                    provider=provider,
                    model=model,
                    streaming=streaming,
                    status=status,
                    duration_ms=duration_ms,
                    input_chars=input_chars,
                    output_chars=output_chars,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    error_message=error_message[:512] if error_message else None,
                )
            )
        except Exception as error:
            Logger.warning(Messages.AI_CALL_RECORD_SAVED_FAILED(error))


@lru_cache
def get_ai_call_recorder(ai_call_mapper: AiCallMapper) -> AiCallRecorder:
    """获取进程级 AI 调用记录器单例"""
    return AiCallRecorder(ai_call_mapper)
