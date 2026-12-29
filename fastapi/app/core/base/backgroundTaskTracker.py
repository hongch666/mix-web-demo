import asyncio
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager, suppress
from typing import Any, Optional

from app.core.constants import Defaults, Messages

from .logger import Logger

inflight_background_tasks: set[asyncio.Task[Any]] = set()
"""在途后台任务的模块级强引用集合，停机时等待其结束再释放连接池"""

_task_refcounts: dict[asyncio.Task[Any], int] = {}
"""兼容上下文方式登记当前 task 时的引用计数，避免嵌套或共享 task 提前摘除"""


def _on_tracked_task_done(task: asyncio.Task[Any]) -> None:
    """独立后台任务完成回调：移除强引用并消费未读取的异常避免事件循环告警"""
    inflight_background_tasks.discard(task)
    if not task.cancelled():
        with suppress(BaseException):
            task.exception()


def spawn_tracked_background_task[T](
    coro: Coroutine[Any, Any, T],
) -> asyncio.Task[T]:
    """创建独立受跟踪的后台 Task 并登记强引用，完成后自动移除引用与未处理异常"""
    task: asyncio.Task[T] = asyncio.create_task(coro)
    inflight_background_tasks.add(task)
    task.add_done_callback(_on_tracked_task_done)
    return task


@asynccontextmanager
async def track_inflight_background_task() -> AsyncIterator[None]:
    """以引用计数方式把当前 task 登记为在途后台任务，引用归零才真正移除"""
    current: Optional[asyncio.Task[Any]] = asyncio.current_task()
    if current is not None:
        _task_refcounts[current] = _task_refcounts.get(current, 0) + 1
        inflight_background_tasks.add(current)
    try:
        yield
    finally:
        if current is not None:
            remaining: int = _task_refcounts.get(current, 1) - 1
            if remaining <= 0:
                _task_refcounts.pop(current, None)
                inflight_background_tasks.discard(current)
            else:
                _task_refcounts[current] = remaining


async def run_tracked_background_task[T](
    func: Callable[..., Coroutine[Any, Any, T]], *args: Any, **kwargs: Any
) -> T:
    """在独立受跟踪的后台 Task 中执行函数并等待结果，不与调用方共享 task 生命周期"""
    task: asyncio.Task[T] = spawn_tracked_background_task(func(*args, **kwargs))
    return await task


async def drain_inflight_background_tasks(
    timeout: float = Defaults.LIFESPAN_BACKGROUND_DRAIN_TIMEOUT_SECONDS,
    grace_seconds: float = Defaults.LIFESPAN_BACKGROUND_DRAIN_GRACE_SECONDS,
) -> None:
    """循环等待在途后台任务（含等待期间新登记的任务），超时取消并以有界 wait 收尾"""
    loop = asyncio.get_running_loop()
    deadline: float = loop.time() + max(0.0, timeout)
    while True:
        pending: set[asyncio.Task[Any]] = {
            task for task in inflight_background_tasks if not task.done()
        }
        if not pending:
            return
        remaining: float = deadline - loop.time()
        if remaining <= 0:
            break
        await asyncio.wait(
            pending, timeout=remaining, return_when=asyncio.FIRST_COMPLETED
        )

    remaining_tasks: set[asyncio.Task[Any]] = {
        task for task in inflight_background_tasks if not task.done()
    }
    if not remaining_tasks:
        return
    Logger.warning(Messages.BACKGROUND_TASKS_DRAIN_TIMEOUT(len(remaining_tasks)))
    for task in remaining_tasks:
        if not task.done():
            task.cancel()
    _, stuck_tasks = await asyncio.wait(
        remaining_tasks, timeout=max(0.0, grace_seconds)
    )
    if stuck_tasks:
        Logger.warning(Messages.BACKGROUND_TASKS_DRAIN_STUCK(len(stuck_tasks)))
