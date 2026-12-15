from functools import lru_cache
from uuid import uuid4

from app.core.constants import RedisKeys

from ..pubSubCache import KeyedPubSubCache


class AiUserConfigCache(KeyedPubSubCache[list[dict]]):
    """两级模型配置缓存，版本隔离写入前启动的回源请求"""

    REDIS_KEY_PREFIX = RedisKeys.AI_USER_CONFIG_PREFIX
    INVALIDATION_NAMESPACE = "ai-user-config"
    VERSION_KEY = RedisKeys.AI_USER_CONFIG_VERSION
    L1_CACHE_TTL = 15
    L2_CACHE_TTL = 30

    async def version(self) -> str | None:
        value = await self._redis.get(self.VERSION_KEY)
        if value is not None:
            return str(value)
        return "initial" if await self._redis.is_available() else None

    async def invalidate(self) -> None:
        await self._redis.set(self.VERSION_KEY, uuid4().hex)
        await self.invalidate_namespace()


@lru_cache
def get_ai_user_config_cache() -> AiUserConfigCache:
    return AiUserConfigCache()


class McpConfigCache(AiUserConfigCache):
    """共用 MCP 配置缓存，只缓存启用档案的标识"""

    REDIS_KEY_PREFIX = RedisKeys.MCP_CONFIG_PREFIX
    INVALIDATION_NAMESPACE = "mcp-config"
    VERSION_KEY = RedisKeys.MCP_CONFIG_VERSION


@lru_cache
def get_mcp_config_cache() -> McpConfigCache:
    return McpConfigCache()
