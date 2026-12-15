from collections.abc import Callable
from functools import lru_cache
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.base import Logger
from app.core.constants import Messages
from app.core.db import AsyncSessionLocal
from app.internal.models import AiCallRecord


class AiCallRecorder:
    """AI 调用记录器，负责把模型调用元数据写入 MySQL 审计表"""

    def __init__(
        self,
        session_factory: Optional[Callable[[], AsyncSession]] = None,
    ) -> None:
        """注入 MySQL 会话工厂，缺省使用应用级 AsyncSessionLocal"""
        self._session_factory: Callable[[], AsyncSession] = (
            session_factory or AsyncSessionLocal
        )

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
    ) -> None:
        """写入一条 AI 调用记录，异常只记录告警不向上抛出，避免审计失败影响模型调用"""
        try:
            async with self._session_factory() as session:
                session.add(
                    AiCallRecord(
                        user_id=user_id,
                        scene=scene,
                        provider=provider,
                        model=model,
                        streaming=streaming,
                        status=status,
                        duration_ms=duration_ms,
                        input_chars=input_chars,
                        output_chars=output_chars,
                        error_message=error_message[:512] if error_message else None,
                    )
                )
                await session.commit()
        except Exception as error:
            Logger.warning(Messages.AI_CALL_RECORD_SAVED_FAILED(error))


@lru_cache
def get_ai_call_recorder(
    session_factory: Optional[Callable[[], AsyncSession]] = None,
) -> AiCallRecorder:
    """获取进程级 AI 调用记录器单例，未传入会话工厂时使用应用级 AsyncSessionLocal"""
    return AiCallRecorder(session_factory)
