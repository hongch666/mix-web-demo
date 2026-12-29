import asyncio
from functools import lru_cache
from typing import Any

from app.core.auth import is_memory_user
from app.internal.clients import SpringClient
from app.internal.models import AiHistory
from app.internal.schemas import AiChatModelMetadata

from ..llm import AiServiceRegistry


class AiChatService:
    """AI聊天服务"""

    def __init__(
        self, registry: AiServiceRegistry, spring_client: SpringClient
    ) -> None:
        self._registry = registry
        self._spring_client = spring_client

    async def get_available_models(self) -> list[str]:
        return [
            config.service_key
            for config in await self._registry.configs()
            if config.enabled
        ]

    async def get_model_metadata(self) -> list[AiChatModelMetadata]:
        config_rows, ai_users = await asyncio.gather(
            self._registry.configs(), self._spring_client.get_ai_users()
        )
        configs = [config for config in config_rows if config.enabled]
        users = {user["id"]: user for user in ai_users}
        return [
            AiChatModelMetadata(
                service_key=config.service_key,
                user_id=config.user_id,
                name=users.get(config.user_id, {}).get("name") or config.service_key,
                img=users.get(config.user_id, {}).get("img"),
            )
            for config in configs
        ]


async def persist_ai_chat_history(
    history_service: Any,
    db: Any,
    user_id: str,
    ask: str,
    reply: str,
    thinking: str | None,
    service: str,
) -> bool:
    """保存真实用户的聊天记录，系统调用不写入共享记忆"""
    if not is_memory_user(user_id):
        return False

    history = AiHistory(
        user_id=int(user_id),
        ask=ask,
        reply=reply,
        thinking=thinking or None,
        ai_type=service,
    )
    await history_service.create_ai_history(history, db)
    return True


@lru_cache
def get_ai_chat_service(
    registry: AiServiceRegistry, spring_client: SpringClient
) -> AiChatService:
    """缓存并返回 AiChatService 单例"""
    return AiChatService(registry, spring_client)
