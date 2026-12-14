import asyncio
from unittest.mock import AsyncMock

import pytest

from app.core.base import KeyedAsyncLock, distributed_lock_waiting


class _WaitingRedisClient:
    """模拟分布式锁先被占用后释放的 Redis 客户端"""

    def __init__(self) -> None:
        self.try_lock = AsyncMock(side_effect=[None, "lock-value"])
        self.unlock = AsyncMock(return_value=True)


# 分布式锁被占用时等待并重试，直到获取成功后再执行并释放
@pytest.mark.anyio
async def test_distributed_lock_waiting_retries_until_acquired() -> None:
    redis_client = _WaitingRedisClient()

    async with distributed_lock_waiting(redis_client, "lock:task", 60, 0):
        pass

    assert redis_client.try_lock.await_count == 2
    redis_client.unlock.assert_awaited_once_with("lock:task", "lock-value")


# 同一 key 的并发调用排队等待前一个完成后才执行，不同 key 互不阻塞
@pytest.mark.anyio
async def test_locked_waits_for_same_key_and_isolates_different_key() -> None:
    lock = KeyedAsyncLock()
    order: list[str] = []
    first_started = asyncio.Event()
    release_first = asyncio.Event()

    async def first_task() -> None:
        async with lock.locked("same"):
            order.append("first-start")
            first_started.set()
            await release_first.wait()
            order.append("first-end")

    async def second_task() -> None:
        async with lock.locked("same"):
            order.append("second")

    async def other_task() -> None:
        async with lock.locked("other"):
            order.append("other")

    first = asyncio.create_task(first_task())
    await first_started.wait()
    second = asyncio.create_task(second_task())
    other = asyncio.create_task(other_task())
    await asyncio.sleep(0)
    assert order == ["first-start", "other"]

    release_first.set()
    await asyncio.gather(first, second, other)
    assert order == ["first-start", "other", "first-end", "second"]
