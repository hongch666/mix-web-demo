import asyncio
from collections.abc import AsyncIterator

import pytest

from app.core.base import Logger, backgroundTaskTracker as tracker


@pytest.fixture(autouse=True)
async def _clean_tracked_tasks() -> AsyncIterator[None]:
    """每个用例前后清理在途任务集合与引用计数，避免跨用例串扰"""
    tracker.inflight_background_tasks.clear()
    tracker._task_refcounts.clear()
    yield
    for task in list(tracker.inflight_background_tasks):
        if not task.done():
            task.cancel()
    if tracker.inflight_background_tasks:
        await asyncio.gather(*tracker.inflight_background_tasks, return_exceptions=True)
    tracker.inflight_background_tasks.clear()
    tracker._task_refcounts.clear()


@pytest.mark.anyio
async def test_spawn_tracked_background_task_registers_and_removes_done_task() -> None:
    """独立受跟踪任务在运行期间登记强引用，完成与异常后均自动移除且不遗留未取异常"""
    started = asyncio.Event()
    release = asyncio.Event()

    async def job() -> str:
        """通知开始并等待放行后返回结果"""
        started.set()
        await release.wait()
        return "done"

    task = tracker.spawn_tracked_background_task(job())
    done_callback_ran: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    task.add_done_callback(lambda _t: done_callback_ran.set_result(None))
    try:
        assert task in tracker.inflight_background_tasks
        await asyncio.wait_for(started.wait(), timeout=1.0)
        assert task in tracker.inflight_background_tasks
        release.set()
        assert await asyncio.wait_for(task, timeout=1.0) == "done"
        await asyncio.wait_for(done_callback_ran, timeout=1.0)
        assert task not in tracker.inflight_background_tasks
    finally:
        if not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    failed_task = tracker.spawn_tracked_background_task(_raise_value_error())
    failed_callback_ran: asyncio.Future[None] = (
        asyncio.get_running_loop().create_future()
    )
    failed_task.add_done_callback(lambda _t: failed_callback_ran.set_result(None))
    with pytest.raises(ValueError, match="boom"):
        await asyncio.wait_for(failed_task, timeout=1.0)
    await asyncio.wait_for(failed_callback_ran, timeout=1.0)
    assert failed_task not in tracker.inflight_background_tasks


async def _raise_value_error() -> None:
    """立即抛出 ValueError 的协程用于覆盖 done_callback 异常消费分支"""
    raise ValueError("boom")


@pytest.mark.anyio
async def test_track_inflight_background_task_refcounts_nested_entries() -> None:
    """同一 task 嵌套进入跟踪上下文时内层退出不摘除仍由外层持有的登记"""
    current = asyncio.current_task()
    assert current is not None

    async with tracker.track_inflight_background_task():
        assert current in tracker.inflight_background_tasks
        async with tracker.track_inflight_background_task():
            assert current in tracker.inflight_background_tasks
        assert current in tracker.inflight_background_tasks
    assert current not in tracker.inflight_background_tasks
    assert current not in tracker._task_refcounts


@pytest.mark.anyio
async def test_run_tracked_background_task_spawns_independent_task() -> None:
    """run_tracked_background_task 在独立 task 中运行，不与调用方共享 task 生命周期"""
    caller = asyncio.current_task()

    async def inner_func() -> asyncio.Task[object] | None:
        """返回独立任务对象以断言不是调用方 task"""
        assert asyncio.current_task() in tracker.inflight_background_tasks
        return asyncio.current_task()

    inner_task = await tracker.run_tracked_background_task(inner_func)
    assert inner_task is not None
    assert inner_task is not caller
    assert tracker.inflight_background_tasks == set()


@pytest.mark.anyio
async def test_drain_waits_for_tasks_spawned_during_drain() -> None:
    """drain 循环等待覆盖 drain 过程中新加入集合的后台任务"""
    first_started = asyncio.Event()
    child_started = asyncio.Event()
    release_parent = asyncio.Event()

    async def child() -> None:
        """子后台任务只登记已启动，完成后自动移除"""
        child_started.set()

    async def parent() -> None:
        """父任务运行中再投递新的受跟踪子任务"""
        first_started.set()
        tracker.spawn_tracked_background_task(child())
        await release_parent.wait()

    parent_task = tracker.spawn_tracked_background_task(parent())
    try:
        await asyncio.wait_for(first_started.wait(), timeout=1.0)
        release_parent.set()
        await asyncio.wait_for(child_started.wait(), timeout=1.0)
        await asyncio.wait_for(
            tracker.drain_inflight_background_tasks(timeout=2.0), timeout=3.0
        )
        assert parent_task.done()
        loop = asyncio.get_running_loop()
        callbacks_flushed: asyncio.Future[None] = loop.create_future()
        loop.call_soon(callbacks_flushed.set_result, None)
        await asyncio.wait_for(callbacks_flushed, timeout=1.0)
        assert tracker.inflight_background_tasks == set()
    finally:
        if not parent_task.done():
            parent_task.cancel()
            await asyncio.gather(parent_task, return_exceptions=True)


@pytest.mark.anyio
async def test_drain_timeout_cancels_and_bounds_wait_for_stubborn_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """drain 超时取消剩余任务，遇到吞掉 CancelledError 的任务用有界 wait 收尾不永久挂死"""
    started = asyncio.Event()
    cancelled_seen = asyncio.Event()
    allow_exit = asyncio.Event()
    warnings: list[str] = []
    monkeypatch.setattr(Logger, "warning", warnings.append)

    async def stubborn() -> None:
        """吞掉取消后等待显式放行，模拟无法被取消打断的后台任务"""
        started.set()
        try:
            await allow_exit.wait()
        except asyncio.CancelledError:
            cancelled_seen.set()
            await allow_exit.wait()

    task = tracker.spawn_tracked_background_task(stubborn())
    try:
        await asyncio.wait_for(started.wait(), timeout=1.0)
        await asyncio.wait_for(
            tracker.drain_inflight_background_tasks(timeout=0.01, grace_seconds=0.01),
            timeout=1.0,
        )
        assert cancelled_seen.is_set()
        assert len(warnings) == 2
        assert not task.done()
    finally:
        allow_exit.set()
        await asyncio.wait_for(task, timeout=1.0)
    assert task not in tracker.inflight_background_tasks
