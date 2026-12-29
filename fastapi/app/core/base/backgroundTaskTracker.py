import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, Optional, TypeVar

from app.core.constants import Defaults, Messages

from .logger import Logger

T = TypeVar("T")

inflight_background_tasks: set[asyncio.Task[Any]] = set()
"""在途后台任务的模块级强引用集合，停机时等待其结束再释放连接池"""


@asynccontextmanager
async def track_inflight_background_task() -> AsyncIterator[None]:
    """把当前协程登记为在途后台任务，结束时无论成功或异常都移除引用"""
    current: Optional[asyncio.Task[Any]] = asyncio.current_task()
    if current is not None:
        inflight_background_tasks.add(current)
    try:
        yield
    finally:
        if current is not None:
            inflight_background_tasks.discard(current)


async def run_tracked_background_task(
    func: Callable[..., Awaitable[T]], *args: Any, **kwargs: Any
) -> T:
    """在强引用集合跟踪下执行后台任务函数"""
    async with track_inflight_background_task():
        return await func(*args, **kwargs)


async def drain_inflight_background_tasks(
    timeout: float = Defaults.LIFESPAN_BACKGROUND_DRAIN_TIMEOUT_SECONDS,
) -> None:
    """等待在途后台任务完成，超过上限时取消剩余任务避免阻塞连接池释放"""
    pending: list[asyncio.Task[Any]] = [
        task for task in inflight_background_tasks if not task.done()
    ]
    if not pending:
        return
    try:
        await asyncio.wait_for(
            asyncio.gather(*pending, return_exceptions=True), timeout=timeout
        )
    except TimeoutError:
        Logger.warning(Messages.BACKGROUND_TASKS_DRAIN_TIMEOUT(len(pending)))
        for task in pending:
            if not task.done():
                task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
