import asyncio
from unittest.mock import AsyncMock

import pytest

from app.core.base import (
    DistributedLockLostError,
    DistributedLockTimeoutError,
    KeyedAsyncLock,
    acquire_distributed_lock,
    distributed_lock_heartbeat,
    distributed_lock_waiting,
    manual_task_lock,
    task_lock_context,
    task_serial_locks,
)
from app.core.constants import Defaults


class _WaitingRedisClient:
    """模拟分布式锁先被占用后释放的 Redis 客户端"""

    def __init__(self) -> None:
        """初始化固定两次尝试才拿到锁的桩方法"""
        self.try_lock = AsyncMock(side_effect=[None, "lock-value"])
        self.unlock = AsyncMock(return_value=True)


@pytest.mark.anyio
async def test_distributed_lock_waiting_retries_until_acquired() -> None:
    """分布式锁被占用时等待并重试，直到获取成功后再执行并释放"""
    redis_client = _WaitingRedisClient()

    async with distributed_lock_waiting(redis_client, "lock:task", 60, 0):
        pass

    assert redis_client.try_lock.await_count == 2
    redis_client.unlock.assert_awaited_once_with("lock:task", "lock-value")


@pytest.mark.anyio
async def test_locked_waits_for_same_key_and_isolates_different_key() -> None:
    """同一 key 的并发调用排队等待前一个完成后才执行，不同 key 互不阻塞"""
    lock = KeyedAsyncLock()
    order: list[str] = []
    first_started = asyncio.Event()
    release_first = asyncio.Event()
    other_done = asyncio.Event()

    async def first_task() -> None:
        """持有 same 锁直到外部放行"""
        async with lock.locked("same"):
            order.append("first-start")
            first_started.set()
            await release_first.wait()
            order.append("first-end")

    async def second_task() -> None:
        """等待 same 锁释放后执行"""
        async with lock.locked("same"):
            order.append("second")

    async def other_task() -> None:
        """获取 different key 锁不被 first_task 阻塞"""
        async with lock.locked("other"):
            order.append("other")
        other_done.set()

    first = asyncio.create_task(first_task())
    await asyncio.wait_for(first_started.wait(), timeout=1.0)
    second = asyncio.create_task(second_task())
    other = asyncio.create_task(other_task())
    await asyncio.wait_for(other_done.wait(), timeout=1.0)
    assert order == ["first-start", "other"]

    release_first.set()
    await asyncio.wait_for(asyncio.gather(first, second, other), timeout=1.0)
    assert order == ["first-start", "other", "first-end", "second"]


@pytest.mark.anyio
async def test_acquire_and_waiting_default_to_finite_max_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未传 max_wait_seconds 时底层与上下文均使用有限默认上限并在超时抛错"""
    monkeypatch.setattr(Defaults, "LOCK_DEFAULT_WAIT_SECONDS", 0.05)
    redis_client = AsyncMock()
    redis_client.try_lock.return_value = None

    with pytest.raises(DistributedLockTimeoutError):
        await acquire_distributed_lock(redis_client, "lock:default", 30, 0.01)

    with pytest.raises(DistributedLockTimeoutError):
        async with distributed_lock_waiting(redis_client, "lock:default", 30, 0.01):
            pass
    redis_client.unlock.assert_not_awaited()


@pytest.mark.anyio
async def test_acquire_distributed_lock_compensates_unlock_on_cancel_boundary() -> None:
    """try_lock 在取消边界已抢到锁但外层超时时补偿 unlock，不遗留无心跳孤儿锁"""
    redis_client = AsyncMock()
    redis_client.unlock.return_value = True

    async def try_lock_slow_set(_key: str, _expire: int) -> str:
        """模拟 SET NX 请求被取消时已在服务端写入成功，取消清理阶段返回已拿到的锁值"""
        try:
            await asyncio.get_running_loop().create_future()
        except asyncio.CancelledError:
            return "orphan-lock-value"

    redis_client.try_lock.side_effect = try_lock_slow_set

    with pytest.raises(DistributedLockTimeoutError):
        await acquire_distributed_lock(redis_client, "lock:race", 30, 0.01, 0.02)

    redis_client.unlock.assert_awaited_once_with("lock:race", "orphan-lock-value")


@pytest.mark.anyio
async def test_acquire_distributed_lock_compensation_failure_only_logs() -> None:
    """补偿释放自身抛异常时只记日志并仍抛出超时错误"""
    redis_client = AsyncMock()
    redis_client.unlock.side_effect = RuntimeError("unlock failed")

    async def try_lock_slow_set(_key: str, _expire: int) -> str:
        """取消时返回已抢到的锁值触发补偿释放"""
        try:
            await asyncio.get_running_loop().create_future()
        except asyncio.CancelledError:
            return "orphan-value"

    redis_client.try_lock.side_effect = try_lock_slow_set
    with pytest.raises(DistributedLockTimeoutError):
        await acquire_distributed_lock(redis_client, "lock:race2", 30, 0.01, 0.02)
    redis_client.unlock.assert_awaited_once_with("lock:race2", "orphan-value")


@pytest.mark.anyio
async def test_acquire_distributed_lock_outer_cancel_compensates_and_reraises() -> None:
    """外层任务被业务取消时，补偿释放已抢到的锁并原样抛出 CancelledError"""
    started_try = asyncio.Event()
    redis_client = AsyncMock()
    redis_client.unlock.return_value = True

    async def try_lock_slow_set(_key: str, _expire: int) -> str:
        """先通知已进入 try_lock，再等永久 Future，取消时返回锁值"""
        started_try.set()
        try:
            await asyncio.get_running_loop().create_future()
        except asyncio.CancelledError:
            return "cancel-value"

    redis_client.try_lock.side_effect = try_lock_slow_set
    task = asyncio.create_task(
        acquire_distributed_lock(redis_client, "lock:cancel", 30, 0.01, 30.0)
    )
    await asyncio.wait_for(started_try.wait(), timeout=1.0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    redis_client.unlock.assert_awaited_once_with("lock:cancel", "cancel-value")


@pytest.mark.anyio
async def test_heartbeat_raises_lock_lost_on_normal_exit_and_keeps_biz_error_on_error_exit() -> (
    None
):
    """心跳发现锁已易主时：正常完成退出抛锁丢失异常，业务异常退出保留原异常"""
    renewed_once = asyncio.Event()

    class LosingRedis:
        """模拟锁已被其他持有者抢占导致 renew_lock 返回 False"""

        def __init__(self, event: asyncio.Event) -> None:
            """绑定本实例的通知事件"""
            self.event = event

        async def renew_lock(self, _key: str, _value: str, _expire: int) -> bool:
            """返回续期失败并通知测试屏障"""
            self.event.set()
            return False

    with pytest.raises(DistributedLockLostError):
        async with distributed_lock_heartbeat(
            LosingRedis(renewed_once), "lock:lost", "v1", 60, heartbeat_interval=0.02
        ):
            await asyncio.wait_for(renewed_once.wait(), timeout=1.0)

    renewed_again = asyncio.Event()
    with pytest.raises(ValueError, match="business failed"):
        async with distributed_lock_heartbeat(
            LosingRedis(renewed_again), "lock:lost", "v1", 60, heartbeat_interval=0.02
        ):
            await asyncio.wait_for(renewed_again.wait(), timeout=1.0)
            raise ValueError("business failed")


@pytest.mark.anyio
async def test_heartbeat_marks_lost_after_consecutive_exceptions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """心跳续期持续抛异常达到上限时标记锁丢失并在退出时抛锁丢失异常"""
    monkeypatch.setattr(Defaults, "LOCK_HEARTBEAT_MAX_FAILURES", 2)
    failures_reached = asyncio.Event()

    class FailingRenewRedis:
        """renew_lock 持续抛网络异常的客户端"""

        async def renew_lock(self, _key: str, _value: str, _expire: int) -> bool:
            """前两次抛错触发上限，第二次通知测试屏障"""
            FailingRenewRedis.calls += 1
            if FailingRenewRedis.calls >= 2:
                failures_reached.set()
            raise RuntimeError("redis unreachable")

        calls = 0

    with pytest.raises(DistributedLockLostError):
        async with distributed_lock_heartbeat(
            FailingRenewRedis(), "lock:err", "v1", 60, heartbeat_interval=0.01
        ):
            await asyncio.wait_for(failures_reached.wait(), timeout=1.0)


@pytest.mark.anyio
async def test_distributed_lock_waiting_unlock_error_does_not_mask_body_error() -> None:
    """distributed_lock_waiting 退出时 unlock 异常只记告警，不覆盖业务异常"""
    redis_client = AsyncMock()
    redis_client.try_lock.return_value = "v1"
    redis_client.unlock.side_effect = RuntimeError("unlock network error")

    with pytest.raises(ValueError, match="body error"):
        async with distributed_lock_waiting(redis_client, "lock:u", 30, 0.01):
            raise ValueError("body error")


@pytest.mark.anyio
async def test_task_lock_context_scheduled_skips_local_contention_without_touching_redis() -> (
    None
):
    """定时模式本地锁被占用时立即跳过且不访问 Redis，释放后后续任务可正常执行"""
    key = "lock:scheduled:local"
    local_entered = asyncio.Event()
    release_local = asyncio.Event()
    redis_client = AsyncMock()
    redis_client.try_lock.return_value = "redis-lock-value"
    redis_client.unlock.return_value = True

    async def hold_local() -> None:
        """直接持有本地进程内串行锁模拟同进程另一个任务已占本地锁"""
        async with task_serial_locks.locked(key):
            local_entered.set()
            await release_local.wait()

    holder = asyncio.create_task(hold_local())
    try:
        await asyncio.wait_for(local_entered.wait(), timeout=1.0)
        ran = False
        async with task_lock_context(redis_client, key, 30, scheduled=True) as acquired:
            if acquired:
                ran = True
        assert ran is False
        redis_client.try_lock.assert_not_awaited()

        release_local.set()
        await asyncio.wait_for(holder, timeout=1.0)

        async with task_lock_context(redis_client, key, 30, scheduled=True) as acquired:
            assert acquired is True
        redis_client.unlock.assert_awaited_once_with(key, "redis-lock-value")
    finally:
        release_local.set()
        if not holder.done():
            holder.cancel()
            await asyncio.gather(holder, return_exceptions=True)


@pytest.mark.anyio
async def test_task_lock_context_scheduled_skips_redis_contention_and_releases_local() -> (
    None
):
    """定时模式本地抢到但 Redis try_lock 失败时跳过并释放本地锁"""
    redis_client = AsyncMock()
    redis_client.try_lock.return_value = None
    redis_client.unlock = AsyncMock()

    async with task_lock_context(
        redis_client, "lock:scheduled:redis", 30, scheduled=True
    ) as acquired:
        assert acquired is False
    redis_client.unlock.assert_not_awaited()

    # 本地锁已释放，后续立即可非阻塞拿到
    async with task_serial_locks.try_locked("lock:scheduled:redis") as got_local:
        assert got_local is True


@pytest.mark.anyio
async def test_task_lock_context_manual_bounds_local_wait_without_touching_redis() -> (
    None
):
    """非定时模式本地锁等待超限抛 DistributedLockTimeoutError 且不触碰 Redis"""
    key = "lock:manual:local-wait"
    local_entered = asyncio.Event()
    release_local = asyncio.Event()
    redis_client = AsyncMock()

    async def hold_local() -> None:
        """持有本地锁直到放行"""
        async with task_serial_locks.locked(key):
            local_entered.set()
            await release_local.wait()

    holder = asyncio.create_task(hold_local())
    try:
        await asyncio.wait_for(local_entered.wait(), timeout=1.0)
        with pytest.raises(DistributedLockTimeoutError):
            async with task_lock_context(redis_client, key, 30, max_wait_seconds=0.05):
                pass
        redis_client.try_lock.assert_not_awaited()
        redis_client.unlock.assert_not_awaited()
    finally:
        release_local.set()
        await asyncio.wait_for(holder, timeout=1.0)


@pytest.mark.anyio
async def test_scheduled_and_manual_tasks_share_order_without_ab_ba_deadlock() -> None:
    """定时与手动并发交错执行不会 AB-BA 互等，且持锁期间互斥"""
    key = "lock:abba:shared"
    redis_state = {"held": False}
    order: list[str] = []
    first_entered = asyncio.Event()
    release_first = asyncio.Event()

    class FakeRedis:
        """模拟 SET NX EX 互斥语义的 Redis 锁"""

        async def try_lock(self, _key: str, _expire: int) -> str | None:
            """原子尝试加锁"""
            if redis_state["held"]:
                return None
            redis_state["held"] = True
            return "v"

        async def unlock(self, _key: str, _value: str) -> bool:
            """释放锁"""
            redis_state["held"] = False
            return True

    fake_redis = FakeRedis()

    async def scheduled_run() -> None:
        """定时路径持锁后记录进入并等待放行"""
        async with task_lock_context(
            fake_redis, key, 30, retry_interval=0.01, scheduled=True
        ) as acquired:
            if not acquired:
                order.append("scheduled-skip")
                return
            order.append("scheduled-enter")
            first_entered.set()
            await release_first.wait()
            order.append("scheduled-exit")

    async def manual_run() -> None:
        """手动路径以有限等待进入"""
        async with manual_task_lock(fake_redis, key, 30, 0.01, max_wait_seconds=2.0):
            order.append("manual-enter")

    first = asyncio.create_task(scheduled_run())
    await asyncio.wait_for(first_entered.wait(), timeout=1.0)
    second = asyncio.create_task(manual_run())

    # 先确认手动任务已开始等待本地锁（通过让其内部 Future 就绪无 sleep：直接放行后检查串行结果）
    release_first.set()
    await asyncio.wait_for(asyncio.gather(first, second), timeout=2.0)
    assert order in (
        ["scheduled-enter", "scheduled-exit", "manual-enter"],
        ["scheduled-skip", "manual-enter"],
    )
