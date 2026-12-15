from collections.abc import Callable
from functools import lru_cache

from sqlalchemy.ext.asyncio import AsyncSession

from app.internal.models import AiCall


class AiCallMapper:
    """AI 调用记录 Mapper"""

    def __init__(self, session_factory: Callable[[], AsyncSession]) -> None:
        """保存 MySQL 会话工厂，供独立审计会话写入使用"""
        self._session_factory: Callable[[], AsyncSession] = session_factory

    async def create_ai_call_async(self, ai_call: AiCall) -> AiCall:
        """在独立会话中写入一条 AI 调用记录并提交返回"""
        async with self._session_factory() as session:
            session.add(ai_call)
            await session.commit()
            await session.refresh(ai_call)
            return ai_call


@lru_cache
def get_ai_call_mapper(
    session_factory: Callable[[], AsyncSession],
) -> AiCallMapper:
    """获取 AI 调用记录 Mapper 的进程级单例"""
    return AiCallMapper(session_factory)
