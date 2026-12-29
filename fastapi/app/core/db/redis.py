import asyncio
import contextlib
import inspect
import json
import uuid
from datetime import date, datetime
from decimal import Decimal
from threading import Lock
from time import perf_counter
from typing import Any, Optional

import redis.asyncio as redis
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import Defaults, Messages
from app.core.telemetry.metrics import redis_duration


class MeasuredRedis(redis.Redis):
    """在 Redis 客户端边界记录命令耗时与超时"""

    async def execute_command(self, *args: Any, **options: Any) -> Any:
        """记录固定命令名称，排除密钥和命令参数"""
        command = str(args[0]).split(" ", 1)[0].lower() if args else "other"
        started_at = perf_counter()
        outcome = "success"
        try:
            return await super().execute_command(*args, **options)
        except (RedisTimeoutError, TimeoutError):
            outcome = "timeout"
            raise
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        except Exception:
            outcome = "failure"
            raise
        finally:
            redis_duration.labels(command, outcome).observe(perf_counter() - started_at)


class RedisClient:
    """Redis 客户端 - 单例模式"""

    _instance: Optional["RedisClient"] = None
    _pool: Optional[Any] = None

    def __new__(cls) -> "RedisClient":
        """实现 RedisClient 单例构造，首次实例化时加载 Redis 配置"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialize()
        return cls._instance

    def _initialize(self) -> None:
        """加载 Redis 配置，连接池在当前事件循环中按需创建"""
        try:
            self._redis_config = load_config("database")["redis"]
            self._client: Optional[Any] = None
            self._client_loop: Optional[asyncio.AbstractEventLoop] = None
            self._pool = None
            self._pool_close_tasks: set[asyncio.Task[None]] = set()
            self._init_lock = Lock()
        except Exception as e:
            Logger.error(Messages.REDIS_CONNECTION_FAILED(e))
            self._redis_config = None
            self._client = None
            self._client_loop = None
            self._pool = None
            self._pool_close_tasks = set()
            self._init_lock = Lock()

    def _build_pool_params(self) -> dict[str, Any]:
        """根据 Redis 配置组装连接池参数，含连接超时与可选的账号密码"""
        redis_config: dict[str, Any] = self._redis_config or {}
        pool_params: dict[str, Any] = {
            "host": redis_config["host"],
            "port": redis_config["port"],
            "db": redis_config["db"],
            "decode_responses": redis_config["decode_responses"],
            "max_connections": redis_config["max_connections"],
            "socket_connect_timeout": 5,
            "socket_timeout": 5,
        }
        if redis_config.get("username"):
            pool_params["username"] = redis_config["username"]
        if redis_config.get("password"):
            pool_params["password"] = redis_config["password"]
        return pool_params

    def _schedule_stale_pool_close(self, old_pool: Any) -> None:
        """在当前运行事件循环上调度关闭被替换的旧连接池，异常只记日志且不遗留未 await 协程"""

        async def close_stale_pool() -> None:
            """执行旧连接池 disconnect 并兜底吞掉关闭阶段异常"""
            try:
                disconnect_result: Any = old_pool.disconnect()
                if inspect.isawaitable(disconnect_result):
                    await disconnect_result
            except Exception as error:
                Logger.warning(Messages.REDIS_POOL_CLOSE_FAILED(error))

        task: asyncio.Task[None] = asyncio.get_running_loop().create_task(
            close_stale_pool()
        )
        self._pool_close_tasks.add(task)
        task.add_done_callback(self._pool_close_tasks.discard)

    async def _ensure_client(self) -> Optional[Any]:
        """确保当前事件循环对应的 Redis 客户端可用，按循环对象身份缓存并在换循环时关闭旧池"""
        if self._redis_config is None:
            return None

        try:
            loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()
        except RuntimeError:
            return self._client

        if self._client is not None and self._client_loop is loop:
            return self._client

        stale_pool: Optional[Any] = None
        with self._init_lock:
            if self._client is not None and self._client_loop is loop:
                return self._client

            if self._pool is not None and self._client_loop is not loop:
                stale_pool = self._pool
            pool_params: dict[str, Any] = self._build_pool_params()
            self._pool = redis.ConnectionPool(**pool_params)
            self._client = MeasuredRedis(connection_pool=self._pool)
            self._client_loop = loop

            Logger.info(
                Messages.REDIS_CLIENT_INITIALIZED(
                    str(pool_params["host"]),
                    int(pool_params["port"]),
                    int(pool_params["db"]),
                )
            )
        if stale_pool is not None:
            self._schedule_stale_pool_close(stale_pool)
        return self._client

    def get_client(self) -> Optional[Any]:
        """获取 Redis 客户端"""
        return self._client

    def _json_default(self, obj: Any) -> Any:
        """将常见非 JSON 类型转换为可序列化类型"""
        if isinstance(obj, Decimal):
            return int(obj) if obj == obj.to_integral_value() else float(obj)
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        return str(obj)

    async def is_available(self) -> bool:
        """检查 Redis 是否可用"""
        with contextlib.suppress(Exception):
            client: Optional[Any] = await self._ensure_client()
            if client:
                await client.ping()
                return True
        return False

    async def get(self, key: str) -> Optional[Any]:
        """获取值"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return None
            value: Optional[Any] = await client.get(key)
            if value:
                try:
                    return json.loads(value)
                except Exception:
                    return value
            return None
        except Exception as e:
            Logger.error(Messages.REDIS_GET_FAILED(key, e))
            return None

    async def set(self, key: str, value: Any, ex: Optional[int] = None) -> bool:
        """设置值"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False
            if isinstance(value, (dict, list)):
                value = json.dumps(
                    value, ensure_ascii=False, default=self._json_default
                )
            await client.set(key, value, ex=ex)
            return True
        except Exception as e:
            Logger.error(Messages.REDIS_SET_FAILED(key, e))
            return False

    async def get_many(self, keys: list[str]) -> dict[str, Any]:
        """批量读取多个键，返回命中的键值映射，缺失键不出现在结果中"""
        if not keys:
            return {}

        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return {}

            values: list[Optional[Any]] = await client.mget(keys)
            result: dict[str, Any] = {}
            for key, value in zip(keys, values, strict=False):
                if value is None:
                    continue
                try:
                    result[key] = json.loads(value)
                except Exception:
                    result[key] = value
            return result
        except Exception as e:
            Logger.error(Messages.REDIS_GET_FAILED(",".join(keys), e))
            return {}

    async def set_many(self, mapping: dict[str, Any], ex: Optional[int] = None) -> bool:
        """批量写入多个键值，单次 pipeline 提交，减少逐键往返"""
        if not mapping:
            return True

        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False

            pipe: Any = client.pipeline(transaction=False)
            for key, value in mapping.items():
                if isinstance(value, (dict, list)):
                    value = json.dumps(
                        value, ensure_ascii=False, default=self._json_default
                    )
                pipe.set(key, value, ex=ex)
            await pipe.execute()
            return True
        except Exception as e:
            Logger.error(Messages.REDIS_SET_FAILED(",".join(mapping), e))
            return False

    async def delete(self, *keys: str) -> bool:
        """删除键"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False
            await client.delete(*keys)
            return True
        except Exception as e:
            Logger.error(Messages.REDIS_DELETE_FAILED(keys, e))
            return False

    async def exists(self, key: str) -> bool:
        """检查键是否存在"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False
            return (await client.exists(key)) > 0
        except Exception as e:
            Logger.error(Messages.REDIS_EXISTS_FAILED(key, e))
            return False

    async def expire(self, key: str, seconds: int) -> bool:
        """设置过期时间"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False
            return bool(await client.expire(key, seconds))
        except Exception as e:
            Logger.error(Messages.REDIS_EXPIRE_FAILED(key, e))
            return False

    async def ttl(self, key: str) -> int:
        """获取剩余生存时间（秒）"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return -2
            return await client.ttl(key)
        except Exception as e:
            Logger.error(Messages.REDIS_TTL_FAILED(key, e))
            return -2

    async def keys(self, pattern: str) -> list[str]:
        """获取匹配的键列表"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return []
            return await client.keys(pattern)
        except Exception as e:
            Logger.error(Messages.REDIS_KEYS_FAILED(pattern, e))
            return []

    async def flushdb(self) -> bool:
        """清空当前数据库"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False
            await client.flushdb()
            Logger.warning(Messages.REDIS_DATABASE_CLEARED_MESSAGE)
            return True
        except Exception as e:
            Logger.error(Messages.REDIS_FLUSHDB_FAILED(e))
            return False

    # 发布订阅相关方法

    async def publish(self, channel: str, message: str) -> bool:
        """向指定频道发布一条消息"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False
            await client.publish(channel, message)
            return True
        except Exception as e:
            Logger.error(Messages.REDIS_PUBLISH_FAILED(channel, e))
            return False

    async def get_pubsub(self) -> Optional[Any]:
        """获取 Pub/Sub 订阅对象，Redis 不可用时返回 None"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return None
            return client.pubsub()
        except Exception as e:
            Logger.error(Messages.REDIS_PUBSUB_FAILED(e))
            return None

    async def delete_by_patterns(self, *patterns: str) -> int:
        """按通配模式扫描并分批删除匹配的键，返回实际删除数量

        SCAN 游标逐个遍历，命中键攒满 Defaults.REDIS_SCAN_DELETE_BATCH_SIZE 就 DEL 一次：
        单条命令的参数数量可控，不会像一次性 DEL 上万个键那样长时间占用 Redis 主线程，
        进程内也不会因收集全量键出现瞬时内存峰值。
        中途失败时记录错误并返回已删除的数量，后续批次不再执行
        """
        deleted: int = 0
        batch_size: int = Defaults.REDIS_SCAN_DELETE_BATCH_SIZE
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return 0

            batch: list[str] = []
            for pattern in patterns:
                async for key in client.scan_iter(match=pattern, count=batch_size):
                    batch.append(key)
                    if len(batch) >= batch_size:
                        deleted += await client.delete(*batch)
                        batch.clear()
            if batch:
                deleted += await client.delete(*batch)
            return deleted
        except Exception as e:
            Logger.error(Messages.REDIS_SCAN_DELETE_FAILED(list(patterns), e))
            return deleted

    # 分布式锁相关方法

    async def try_lock(self, lock_key: str, expire_seconds: int) -> Optional[str]:
        """
        尝试获取分布式锁，使用 SET NX EX 原子操作

        Args:
            lock_key: 锁的 Redis key
            expire_seconds: 锁的过期时间（秒），应大于任务执行时间，防止死锁

        Returns:
            锁的唯一标识（UUID），获取失败或 Redis 不可用时返回 None
        """
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                # Redis 未配置时无法保证分布式互斥，直接判定加锁失败
                return None
            lock_value: str = str(uuid.uuid4())
            result: Optional[bool] = await client.set(
                lock_key, lock_value, ex=expire_seconds, nx=True
            )
            return lock_value if result else None
        except Exception as e:
            Logger.error(Messages.REDIS_LOCK_ACQUIRE_FAILED(lock_key, e))
            return None

    async def unlock(self, lock_key: str, lock_value: str) -> bool:
        """
        释放分布式锁（原子操作，使用 Lua 脚本保证只有锁持有者才能解锁）

        Args:
            lock_key: 锁的 Redis key
            lock_value: 加锁时返回的唯一标识

        Returns:
            是否成功释放
        """
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return True
            unlock_script: str = """
            if redis.call("get", KEYS[1]) == ARGV[1] then
                return redis.call("del", KEYS[1])
            else
                return 0
            end
            """
            result: Any = await client.eval(unlock_script, 1, lock_key, lock_value)
            return result == 1
        except Exception as e:
            Logger.error(Messages.REDIS_LOCK_RELEASE_FAILED(lock_key, e))
            return False

    async def renew_lock(
        self, lock_key: str, lock_value: str, expire_seconds: int
    ) -> bool:
        """续期分布式锁（仅当锁仍由当前持有者持有时刷新 TTL）"""
        try:
            client: Optional[Any] = await self._ensure_client()
            if not client:
                return False
            renew_script: str = """
            if redis.call("get", KEYS[1]) == ARGV[1] then
                return redis.call("expire", KEYS[1], ARGV[2])
            else
                return 0
            end
            """
            result: Any = await client.eval(
                renew_script, 1, lock_key, lock_value, expire_seconds
            )
            return result == 1
        except Exception as e:
            Logger.error(Messages.REDIS_LOCK_RENEW_FAILED(lock_key, e))
            return False


_redis_client: Optional[RedisClient] = None


def get_redis_client() -> RedisClient:
    """获取 Redis 客户端单例"""
    global _redis_client
    if _redis_client is None:
        _redis_client = RedisClient()
    return _redis_client
