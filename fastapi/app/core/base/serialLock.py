import asyncio
from collections.abc import AsyncIterator, Awaitable
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from typing import Any, Optional, cast
from weakref import WeakKeyDictionary

from app.core.constants import Defaults, Messages

from .logger import Logger


class DistributedLockTimeoutError(TimeoutError):
    """等待分布式锁超过最大等待时间"""


class DistributedLockLostError(RuntimeError):
    """持有分布式锁期间锁已丢失"""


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

    @asynccontextmanager
    async def try_locked(self, key: str) -> AsyncIterator[bool]:
        """非阻塞尝试获取指定 key 的进程内锁，已被占用时立即返回 False 不等待"""
        lock = self._get_lock(key)
        if lock.locked():
            yield False
            return
        await lock.acquire()
        try:
            yield True
        finally:
            lock.release()

    @asynccontextmanager
    async def locked_for(self, key: str, timeout: float) -> AsyncIterator[None]:
        """限时获取指定 key 的进程内锁，超过上限抛 DistributedLockTimeoutError"""
        lock = self._get_lock(key)
        if lock.locked():
            try:
                await asyncio.wait_for(lock.acquire(), timeout=max(0.0, timeout))
            except TimeoutError as error:
                raise DistributedLockTimeoutError(
                    Messages.DISTRIBUTED_LOCK_WAIT_TIMEOUT(key, timeout)
                ) from error
        else:
            await lock.acquire()
        try:
            yield
        finally:
            lock.release()


task_serial_locks: KeyedAsyncLock = KeyedAsyncLock()
"""进程内任务串行锁，与任务统一锁封装配合保证先本地后 Redis 的固定加锁顺序"""


async def _release_lock_safely(
    redis_client: Any, lock_key: str, lock_value: str
) -> bool:
    """安全释放分布式锁，释放自身异常只记告警不掩盖原异常"""
    try:
        released: bool = bool(
            await cast(Awaitable[bool], redis_client.unlock(lock_key, lock_value))
        )
        return released
    except Exception as error:
        Logger.warning(Messages.REDIS_LOCK_RELEASE_FAILED(lock_key, error))
        return False


async def _release_and_log_redis_lock(
    redis_client: Any, lock_key: str, lock_value: str
) -> None:
    """释放分布式锁并记录释放结果日志，供退出栈逆序回调使用"""
    released: bool = await _release_lock_safely(redis_client, lock_key, lock_value)
    if released:
        Logger.info(Messages.REDIS_LOCK_RELEASE_SUCCESS_MESSAGE(lock_key))
    else:
        Logger.info(Messages.REDIS_LOCK_RELEASE_FAIL_MESSAGE(lock_key))


async def acquire_distributed_lock(
    redis_client: Any,
    lock_key: str,
    expire_seconds: int,
    retry_interval: float,
    max_wait_seconds: Optional[float] = None,
) -> str:
    """有限等待获取 Redis 分布式锁，超时或取消边界抢到锁时补偿释放并抛错"""

    wait_timeout: float = (
        max_wait_seconds
        if max_wait_seconds is not None
        else Defaults.LOCK_DEFAULT_WAIT_SECONDS
    )
    acquired_values: list[str] = []

    async def wait_for_lock() -> str:
        """按间隔重试抢锁，抢到后先同步记录锁值再返回以便取消边界补偿释放"""
        while True:
            lock_value: Optional[str] = await redis_client.try_lock(
                lock_key, expire_seconds
            )
            if lock_value is not None:
                acquired_values.append(lock_value)
                return lock_value
            await asyncio.sleep(retry_interval)

    lock_task: asyncio.Task[str] = asyncio.create_task(wait_for_lock())
    try:
        return await asyncio.wait_for(
            asyncio.shield(lock_task), timeout=max(0.0, wait_timeout)
        )
    except (TimeoutError, asyncio.CancelledError) as error:
        if not lock_task.done():
            lock_task.cancel()
            # 有界等待内部抢锁任务完成取消收尾，再检查是否已在取消边界抢到锁，杜绝无心跳孤儿锁
            await asyncio.wait(
                {lock_task}, timeout=Defaults.LOCK_CANCEL_SETTLE_TIMEOUT_SECONDS
            )
        orphan_value: Optional[str] = acquired_values[-1] if acquired_values else None
        if orphan_value is None and lock_task.done() and not lock_task.cancelled():
            with suppress(Exception):
                orphan_value = lock_task.result()
        if orphan_value is not None:
            try:
                await asyncio.shield(redis_client.unlock(lock_key, orphan_value))
            except Exception as unlock_error:
                Logger.warning(
                    Messages.REDIS_LOCK_RELEASE_FAILED(lock_key, unlock_error)
                )
            except asyncio.CancelledError:
                pass
        if isinstance(error, asyncio.CancelledError):
            raise
        raise DistributedLockTimeoutError(
            Messages.DISTRIBUTED_LOCK_WAIT_TIMEOUT(lock_key, wait_timeout)
        ) from error


@asynccontextmanager
async def distributed_lock_heartbeat(
    redis_client: Any,
    lock_key: str,
    lock_value: str,
    expire_seconds: int,
    heartbeat_interval: Optional[float] = None,
) -> AsyncIterator[None]:
    """为已持有的分布式锁启动后台续期，退出时取消续期并在锁曾丢失时按规则报错"""

    renew_lock = getattr(redis_client, "renew_lock", None)
    if not callable(renew_lock) or expire_seconds <= 0:
        yield
        return

    interval: float = heartbeat_interval or max(
        1.0, expire_seconds * Defaults.LOCK_HEARTBEAT_RATIO
    )
    lost: bool = False

    async def renew_forever() -> None:
        """按固定间隔续期，确认锁已易主或连续续期异常达到上限时标记锁丢失并停止续期"""
        nonlocal lost
        consecutive_failures: int = 0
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
                    lost = True
                    Logger.warning(
                        Messages.REDIS_LOCK_RENEW_FAILED(
                            lock_key, "锁已不属于当前持有者"
                        )
                    )
                    return
                consecutive_failures = 0
            except asyncio.CancelledError:
                raise
            except Exception as error:
                consecutive_failures += 1
                Logger.warning(Messages.REDIS_LOCK_RENEW_FAILED(lock_key, error))
                if consecutive_failures >= Defaults.LOCK_HEARTBEAT_MAX_FAILURES:
                    lost = True
                    return

    heartbeat_task: asyncio.Task[None] = asyncio.create_task(renew_forever())
    exited_with_error: bool = False
    try:
        yield
    except BaseException:
        exited_with_error = True
        raise
    finally:
        heartbeat_task.cancel()
        with suppress(asyncio.CancelledError, Exception):
            await heartbeat_task
        if lost:
            if exited_with_error:
                Logger.warning(Messages.DISTRIBUTED_LOCK_LOST(lock_key))
            else:
                raise DistributedLockLostError(Messages.DISTRIBUTED_LOCK_LOST(lock_key))


@asynccontextmanager
async def distributed_lock_waiting(
    redis_client: Any,
    lock_key: str,
    expire_seconds: int,
    retry_interval: float,
    max_wait_seconds: Optional[float] = None,
    heartbeat_interval: Optional[float] = None,
) -> AsyncIterator[None]:
    """以有限等待方式持有 Redis 分布式锁并定期续期，异常时安全释放锁"""
    wait_timeout: float = (
        max_wait_seconds
        if max_wait_seconds is not None
        else Defaults.LOCK_DEFAULT_WAIT_SECONDS
    )
    lock_value: str = await acquire_distributed_lock(
        redis_client,
        lock_key,
        expire_seconds,
        retry_interval,
        max_wait_seconds=wait_timeout,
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
        await _release_lock_safely(redis_client, lock_key, lock_value)


@asynccontextmanager
async def task_lock_context(
    redis_client: Any,
    lock_key: str,
    expire_seconds: int,
    retry_interval: float = Defaults.LOCK_TASK_WAIT_INTERVAL_SECONDS,
    *,
    scheduled: bool = False,
    max_wait_seconds: Optional[float] = None,
    heartbeat_interval: Optional[float] = None,
) -> AsyncIterator[bool]:
    """按「本地进程内锁 → Redis 分布式锁 → 心跳续期」唯一顺序持锁并在退出时逆序释放

    scheduled=True 时本地锁非阻塞、Redis 单次 try_lock，抢不到立即 yield False 由调用方跳过；
    scheduled=False 时本地与 Redis 均为有限等待，超时抛 DistributedLockTimeoutError
    """
    lock_value: Optional[str]
    async with AsyncExitStack() as stack:
        if scheduled:
            local_acquired: bool = await stack.enter_async_context(
                task_serial_locks.try_locked(lock_key)
            )
            if not local_acquired:
                Logger.info(Messages.REDIS_LOCK_ACQUIRE_FAIL_MESSAGE(lock_key))
                yield False
                return
            lock_value = await redis_client.try_lock(lock_key, expire_seconds)
            if lock_value is None:
                Logger.info(Messages.REDIS_LOCK_ACQUIRE_FAIL_MESSAGE(lock_key))
                yield False
                return
        else:
            wait_timeout: float = (
                max_wait_seconds
                if max_wait_seconds is not None
                else Defaults.LOCK_TASK_MANUAL_WAIT_SECONDS
            )
            await stack.enter_async_context(
                task_serial_locks.locked_for(lock_key, wait_timeout)
            )
            lock_value = await acquire_distributed_lock(
                redis_client,
                lock_key,
                expire_seconds,
                retry_interval,
                max_wait_seconds=wait_timeout,
            )

        await stack.enter_async_context(
            distributed_lock_heartbeat(
                redis_client,
                lock_key,
                lock_value,
                expire_seconds,
                heartbeat_interval=heartbeat_interval,
            )
        )
        stack.push_async_callback(
            _release_and_log_redis_lock, redis_client, lock_key, lock_value
        )
        yield True


@asynccontextmanager
async def manual_task_lock(
    redis_client: Any,
    lock_key: str,
    expire_seconds: int,
    retry_interval: float,
    max_wait_seconds: Optional[float] = None,
) -> AsyncIterator[None]:
    """手动任务锁，基于统一 task_lock_context 先本地后 Redis 有限等待并带心跳"""
    async with task_lock_context(
        redis_client,
        lock_key,
        expire_seconds,
        retry_interval,
        scheduled=False,
        max_wait_seconds=max_wait_seconds,
    ):
        yield
