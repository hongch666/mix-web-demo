import asyncio
from collections.abc import Generator
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.base import DistributedLockTimeoutError
from app.core.constants import RedisKeys
from app.internal.tasks.logic import analyzeCacheTask as task


class FakeRedisClient:
    """最小化模拟 Redis 客户端，只提供分布式锁需要的两个方法"""

    def __init__(self, lock_value: str | None = "lock-value") -> None:
        self.try_lock = AsyncMock(return_value=lock_value)
        self.unlock = AsyncMock(return_value=True)


@pytest.fixture(autouse=True)
def silence_logger(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """分析缓存任务分支众多且都打日志，测试中静默日志避免噪声"""
    monkeypatch.setattr(task, "Logger", Mock())
    yield


def _build_analyze_service() -> Mock:
    service = Mock()
    service.get_top10_articles_service = AsyncMock()
    service.get_wordcloud_service = AsyncMock()
    service.get_wordcloud_service_sf = AsyncMock()
    service.get_article_statistics_service = AsyncMock()
    service.get_category_article_count_service = AsyncMock()
    service.get_monthly_publish_count_service = AsyncMock()
    return service


@pytest.mark.anyio
async def test_manual_update_passes_injected_service_and_session_factory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    update = AsyncMock()
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "_update_analyze_caches_async", update)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    service = _build_analyze_service()
    db_factory = Mock()

    await task.update_analyze_caches_manually_async(service, db_factory)

    update.assert_awaited_once_with(service, db_factory)
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_ANALYZE_CACHE, RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_ANALYZE_CACHE, "lock-value"
    )


# 手动清理分析缓存透传到分析服务并持有分布式锁
@pytest.mark.anyio
async def test_clear_analyze_caches_manually_invokes_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_analyze_service()
    service.clear_analyze_caches = AsyncMock()
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.clear_analyze_caches_manually_async(service)

    service.clear_analyze_caches.assert_awaited_once_with()
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_ANALYZE_CACHE, RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_ANALYZE_CACHE, "lock-value"
    )


# 未获取到分布式锁时跳过缓存更新且不释放锁
@pytest.mark.anyio
async def test_skips_update_when_lock_is_not_acquired(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient(None)
    update = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_update_analyze_caches_async", update)

    await task.update_analyze_caches_async(_build_analyze_service())

    update.assert_not_awaited()
    redis_client.unlock.assert_not_awaited()
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_ANALYZE_CACHE, RedisKeys.LOCK_TASK_ANALYZE_CACHE_EXPIRE
    )


# 获取锁后执行缓存更新并用持有的锁值释放锁
@pytest.mark.anyio
async def test_releases_lock_with_acquired_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    update = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_update_analyze_caches_async", update)

    await task.update_analyze_caches_async(_build_analyze_service())

    update.assert_awaited_once()
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_ANALYZE_CACHE, "lock-value"
    )


# 更新抛异常时仍释放锁并向上抛出原始错误
@pytest.mark.anyio
async def test_releases_lock_even_when_update_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(
        task,
        "_update_analyze_caches_async",
        AsyncMock(side_effect=RuntimeError("update failed")),
    )

    with pytest.raises(RuntimeError, match="update failed"):
        await task.update_analyze_caches_async(_build_analyze_service())

    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_ANALYZE_CACHE, "lock-value"
    )


# 传入 None 服务时直接返回且不创建数据库会话
@pytest.mark.anyio
async def test_update_returns_without_service(monkeypatch: pytest.MonkeyPatch) -> None:
    db_factory = Mock()

    await task._update_analyze_caches_async(None, db_factory)

    db_factory.assert_not_called()


# 存在服务时为每路 DB 缓存创建独立会话并并发刷新全部 5 项缓存
@pytest.mark.anyio
async def test_update_refreshes_all_caches_concurrently_with_independent_sessions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_analyze_service()
    sessions: list[Mock] = []
    started = asyncio.Event()
    all_entered = 0

    def create_session() -> Mock:
        """为每路刷新提供可独立关闭的会话"""
        db = Mock()
        db.close = AsyncMock()
        sessions.append(db)
        return db

    async def wait_for_peers(*_args: object) -> None:
        """五个并发分支全部进入后再放行，证明 5 路并行而非串行"""
        nonlocal all_entered
        all_entered += 1
        if all_entered == 5:
            started.set()
        await asyncio.wait_for(started.wait(), timeout=1)

    for name in (
        "get_top10_articles_service",
        "get_wordcloud_service_sf",
        "get_article_statistics_service",
        "get_category_article_count_service",
        "get_monthly_publish_count_service",
    ):
        setattr(service, name, AsyncMock(side_effect=wait_for_peers))

    await task._update_analyze_caches_async(service, create_session)

    assert all_entered == 5
    assert len(sessions) == 4
    assert len({id(db) for db in sessions}) == 4
    for db in sessions:
        db.close.assert_awaited_once_with()
    service.get_wordcloud_service.assert_not_awaited()


# 未提供会话工厂时以 None 会话刷新缓存
@pytest.mark.anyio
async def test_update_passes_none_session_without_db_factory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_analyze_service()

    await task._update_analyze_caches_async(service, None)

    service.get_top10_articles_service.assert_awaited_once_with(None)
    service.get_wordcloud_service_sf.assert_awaited_once_with()
    service.get_monthly_publish_count_service.assert_awaited_once_with(None)


# 单项缓存刷新失败不中断，其余缓存仍全部刷新并关闭各自会话
@pytest.mark.anyio
async def test_update_continues_after_single_cache_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_analyze_service()
    service.get_top10_articles_service = AsyncMock(
        side_effect=RuntimeError("top10 failed")
    )
    db = Mock()
    db.close = AsyncMock()
    sessions = [
        db,
        Mock(close=AsyncMock()),
        Mock(close=AsyncMock()),
        Mock(close=AsyncMock()),
    ]
    db_factory = Mock(side_effect=sessions)

    await task._update_analyze_caches_async(service, db_factory)

    service.get_wordcloud_service_sf.assert_awaited_once_with()
    service.get_article_statistics_service.assert_awaited_once()
    service.get_category_article_count_service.assert_awaited_once()
    service.get_monthly_publish_count_service.assert_awaited_once()
    for session in sessions:
        session.close.assert_awaited_once_with()


# 会话关闭抛异常被吞掉不影响任务完成
@pytest.mark.anyio
async def test_update_swallows_session_close_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_analyze_service()
    db = Mock()
    db.close = AsyncMock(side_effect=RuntimeError("close failed"))
    sessions = [
        db,
        Mock(close=AsyncMock()),
        Mock(close=AsyncMock()),
        Mock(close=AsyncMock()),
    ]

    await task._update_analyze_caches_async(service, Mock(side_effect=sessions))

    db.close.assert_awaited_once_with()


# 会话工厂创建失败时吞掉异常且不触碰任何缓存
@pytest.mark.anyio
async def test_update_swallows_db_factory_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_analyze_service()
    db_factory = Mock(side_effect=RuntimeError("session unavailable"))

    await task._update_analyze_caches_async(service, db_factory)

    service.get_top10_articles_service.assert_not_awaited()


# manual_task_lock 等待分布式锁超时时明确报错，不执行任务且不堆积后台调用
@pytest.mark.anyio
async def test_manual_update_raises_on_lock_wait_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient(None)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    update = AsyncMock()
    monkeypatch.setattr(task, "_update_analyze_caches_async", update)

    with pytest.raises(DistributedLockTimeoutError, match="等待锁超时"):
        await task.update_analyze_caches_manually_async(
            _build_analyze_service(), Mock(), max_wait_seconds=0
        )

    update.assert_not_awaited()
