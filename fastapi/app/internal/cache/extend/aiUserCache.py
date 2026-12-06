from functools import lru_cache
from typing import Any, Optional

from app.core.base import LoggerProtocol
from app.core.constants import Defaults, RedisKeys

from ..baseCache import BaseCache


class AiUserCache(BaseCache[list[dict[str, Any]]]):
    """
    AI 评论作者缓存 - 二级缓存架构（无版本号）

    缓存策略：
    1. L1 缓存（本地内存）- 5分钟 TTL
    2. L2 缓存（Redis）- 1小时 TTL
    3. AI 用户由 Spring 侧初始化且变更极少，按短 TTL 自然过期，不绑定数仓版本号
    """

    # Redis 键前缀
    REDIS_KEY_PREFIX: str = RedisKeys.AI_USERS

    # Redis TTL
    L2_CACHE_TTL: int = Defaults.AI_USER_CACHE_TTL

    async def get(self) -> Optional[list[dict[str, Any]]]:
        """先读本地缓存再读 Redis，两级都未命中时返回 None 交由调用方回源"""
        local_data: Optional[list[dict[str, Any]]] = await self.get_from_local()
        if local_data is not None:
            return local_data
        return await self.get_from_redis()

    async def set(self, data: list[dict[str, Any]]) -> None:
        """同时写入本地与 Redis 缓存，本缓存无版本号需要提交"""
        await self.update_local_cache(data)
        await self.update_redis_cache(data)


@lru_cache
def get_ai_user_cache(logger: LoggerProtocol | None = None) -> AiUserCache:
    """获取 AiUserCache 单例实例"""
    return AiUserCache(logger)
