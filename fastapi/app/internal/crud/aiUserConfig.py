from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.internal.models import AiUserConfig


class AiUserConfigMapper:
    """读写 AI 用户模型配置"""

    async def list_all(self, db: AsyncSession) -> list[AiUserConfig]:
        result = await db.scalars(
            select(AiUserConfig).order_by(AiUserConfig.sort_order, AiUserConfig.id)
        )
        return list(result)

    async def get_by_user_id(
        self, db: AsyncSession, user_id: int
    ) -> AiUserConfig | None:
        return await db.scalar(
            select(AiUserConfig).where(AiUserConfig.user_id == user_id)
        )


@lru_cache
def get_ai_user_config_mapper() -> AiUserConfigMapper:
    return AiUserConfigMapper()
