import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from weakref import WeakKeyDictionary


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
