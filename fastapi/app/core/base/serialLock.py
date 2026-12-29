import asyncio
from collections.abc import AsyncIterator, Awaitable
from contextlib import asynccontextmanager, suppress
from typing import Any, Optional, cast
from weakref import WeakKeyDictionary

from app.core.constants import Defaults, Messages

from .logger import Logger


class DistributedLockTimeoutError(TimeoutError):
    """等待分布式锁超过最大等待时间"""


class KeyedAsyncLock:
    """进程内按键互斥的异步锁，同一 key 的调用按先来后到排队等待而不是跳过"""

    def __init__(self) -> None:
        """初始化按事件循环隔离的锁表，避免测试中跨事件循环复用同一个锁"""
        self._locks: WeakKeyDictionary[
            asyncio.AbstractEventLoop, dict[str, asyncio.Lock]
        ] = WeakKeyDictionary()

    def _get_lock(self, key: str) -> asyncio.Lock:
        """取出当前事件循环下指定 key 的锁，不存在时创建"""
        loop = asyncio.get_running_loop()
        locks = self._locks.get(loop)
        if locks is None:
            locks = {}
            self._locks[loop] = locks
        lock = locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            locks[key] = lock
        return lock

    @asynccontextmanager
    async def locked(self, key: str) -> AsyncIterator[None]:
        """获取指定 key 的锁，前一个持有者释放后再放行，异常时同样释放"""
        async with self._get_lock(key):
            yield


task_serial_locks: KeyedAsyncLock = KeyedAsyncLock()
"""进程内任务串行锁，手动触发任务不依赖 Redis 分布式锁且等待前一个任务完成"""


async def acquire_distributed_lock(
    redis_client: Any,
    lock_key: str,
    expire_seconds: int,
    retry_interval: float,
    max_wait_seconds: Optional[float] = None,
) -> str:
    """阻塞式获取 Redis 分布式锁，可选最大等待时间，超时抛 DistributedLockTimeoutError"""

    async def wait_for_lock() -> str:
        while True:
            lock_value: Optional[str] = await redis_client.try_lock(
                lock_key, expire_seconds
            )
            if lock_value is not None:
                return lock_value
            await asyncio.sleep(retry_interval)

    if max_wait_seconds is None:
        return await wait_for_lock()
    try:
        return await asyncio.wait_for(wait_for_lock(), timeout=max_wait_seconds)
    except TimeoutError as error:
        raise DistributedLockTimeoutError(
            Messages.DISTRIBUTED_LOCK_WAIT_TIMEOUT(lock_key, max_wait_seconds)
        ) from error


@asynccontextmanager
async def distributed_lock_heartbeat(
    redis_client: Any,
    lock_key: str,
    lock_value: str,
    expire_seconds: int,
    heartbeat_interval: Optional[float] = None,
) -> AsyncIterator[None]:
    """为已持有的分布式锁启动后台续期，退出时取消续期协程"""

    renew_lock = getattr(redis_client, "renew_lock", None)
    if not callable(renew_lock) or expire_seconds <= 0:
        yield
        return

    interval: float = heartbeat_interval or max(
        1.0, expire_seconds * Defaults.LOCK_HEARTBEAT_RATIO
    )
    heartbeat_task: Optional[asyncio.Task[None]] = None

    async def renew_forever() -> None:
        """按固定间隔续期，续期失败仅告警，由 unlock 的持有者校验兜底"""
        while True:
            await asyncio.sleep(interval)
            try:
                renewed: bool = bool(
                    await cast(
                        Awaitable[bool],
                        renew_lock(lock_key, lock_value, expire_seconds),
                    )
                )
                if not renewed:
                    Logger.warning(
                        Messages.REDIS_LOCK_RENEW_FAILED(
                            lock_key, "锁已不属于当前持有者"
                        )
                    )
            except Exception as error:
                Logger.warning(Messages.REDIS_LOCK_RENEW_FAILED(lock_key, error))

    heartbeat_task = asyncio.create_task(renew_forever())
    try:
        yield
    finally:
        heartbeat_task.cancel()
        with suppress(asyncio.CancelledError):
            await heartbeat_task


@asynccontextmanager
async def distributed_lock_waiting(
    redis_client: Any,
    lock_key: str,
    expire_seconds: int,
    retry_interval: float,
    max_wait_seconds: Optional[float] = None,
    heartbeat_interval: Optional[float] = None,
) -> AsyncIterator[None]:
    """以阻塞等待方式持有 Redis 分布式锁并定期续期，异常时释放锁"""

    lock_value: str = await acquire_distributed_lock(
        redis_client,
        lock_key,
        expire_seconds,
        retry_interval,
        max_wait_seconds=max_wait_seconds,
    )
    try:
        async with distributed_lock_heartbeat(
            redis_client,
            lock_key,
            lock_value,
            expire_seconds,
            heartbeat_interval=heartbeat_interval,
        ):
            yield
    finally:
        await redis_client.unlock(lock_key, lock_value)


@asynccontextmanager
async def manual_task_lock(
    redis_client: Any,
    lock_key: str,
    expire_seconds: int,
    retry_interval: float,
    max_wait_seconds: Optional[float] = None,
) -> AsyncIterator[None]:
    """手动任务的进程内串行锁加有限等待分布式锁，避免等待堆积与多实例重叠"""
    wait_timeout: float = (
        max_wait_seconds
        if max_wait_seconds is not None
        else Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS
    )
    async with (
        task_serial_locks.locked(lock_key),
        distributed_lock_waiting(
            redis_client,
            lock_key,
            expire_seconds,
            retry_interval,
            max_wait_seconds=wait_timeout,
        ),
    ):
        yield
