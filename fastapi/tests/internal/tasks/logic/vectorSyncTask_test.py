import asyncio
from collections.abc import Generator
from contextlib import nullcontext
from datetime import datetime
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.base import DistributedLockTimeoutError
from app.core.constants import Defaults, RedisKeys
from app.internal.tasks.logic import vectorSyncTask as task


class FakeRedisClient:
    """最小化模拟 Redis 客户端，覆盖锁与 hash/时间戳批量读写"""

    def __init__(self, lock_value: str | None = "lock-value") -> None:
        self.try_lock = AsyncMock(return_value=lock_value)
        self.unlock = AsyncMock(return_value=True)
        self.get = AsyncMock(return_value=None)
        self.exists = AsyncMock(return_value=0)
        self.set = AsyncMock()
        self.delete = AsyncMock()
        self.get_many = AsyncMock(side_effect=self._fake_get_many)
        self.set_many = AsyncMock(side_effect=self._fake_set_many)

    async def _fake_get_many(self, keys: list[str]) -> dict[str, object]:
        """批量读取代理到单键 get，兼容测试里对 get 的自定义桩"""
        values = await asyncio.gather(*(self.get(key) for key in keys))
        return {
            key: value
            for key, value in zip(keys, values, strict=True)
            if value is not None
        }

    async def _fake_set_many(
        self, mapping: dict[str, object], ex: int | None = None
    ) -> bool:
        """批量写入代理到单键 set，兼容测试里对 set 的断言"""
        for key, value in mapping.items():
            if ex is None:
                await self.set(key, value)
            else:
                await self.set(key, value, ex=ex)
        return True


@pytest.fixture(autouse=True)
def silence_logger(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """向量同步任务打日志密集，测试中静默日志并隔离 langsmith 上下文"""
    monkeypatch.setattr(task, "Logger", Mock())
    monkeypatch.setattr(task, "get_langsmith_context", lambda **_: nullcontext())
    yield


@pytest.fixture(autouse=True)
def fake_vector_cache_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncMock:
    """拦截向量检索缓存失效

    失效入口内部走 get_vector_query_cache() 这个 lru_cache 单例，它自带 Redis 客户端，
    和用例里替换的假客户端不是同一个对象；不拦截就会真实拨号并等满连接超时
    """
    invalidation = AsyncMock()
    monkeypatch.setattr(task, "invalidate_vector_query_cache", invalidation)
    return invalidation


def _fake_dependencies(
    *,
    spring_client: Mock | None = None,
    vector_mapper: Mock | None = None,
    redis_client: FakeRedisClient | None = None,
) -> task.VectorSyncDependencies:
    """构造向量同步任务的假依赖

    任务入口不传依赖时会走组合根，进而真连接 pgvector 与 Redis，
    单元测试必须显式注入假依赖
    """
    return task.VectorSyncDependencies(
        spring_client=spring_client if spring_client is not None else Mock(),
        vector_mapper=vector_mapper if vector_mapper is not None else Mock(),
        redis_client=redis_client if redis_client is not None else FakeRedisClient(),
    )


@pytest.mark.anyio
async def test_mq_vector_event_reuses_exact_sync_with_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exact = AsyncMock()
    regular = AsyncMock()
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "_sync_changed_articles", exact)
    monkeypatch.setattr(task, "_export_article_vectors_to_postgres", regular)
    dependencies = _fake_dependencies(redis_client=redis_client)

    await task.export_article_vectors_by_changes_async("update", [3], dependencies)

    exact.assert_awaited_once_with(dependencies, "update", [3])
    regular.assert_not_awaited()
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, RedisKeys.LOCK_TASK_VECTOR_SYNC_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, "lock-value"
    )


@pytest.mark.anyio
async def test_manual_vector_sync_runs_regular_reconcile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    exact = AsyncMock()
    regular = AsyncMock()
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "_sync_changed_articles", exact)
    monkeypatch.setattr(task, "_export_article_vectors_to_postgres", regular)
    dependencies = _fake_dependencies(redis_client=redis_client)

    await task.sync_article_vectors_manually_async(dependencies)

    regular.assert_awaited_once_with(dependencies=dependencies)
    exact.assert_not_awaited()
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, RedisKeys.LOCK_TASK_VECTOR_SYNC_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, "lock-value"
    )


def _patch_sources(
    monkeypatch: pytest.MonkeyPatch,
    *,
    pages: list[dict],
    vector_mapper: Mock,
    redis_client: FakeRedisClient | None = None,
) -> Mock:
    spring_client = Mock()
    spring_client.get_published_articles = AsyncMock(side_effect=pages)
    monkeypatch.setattr(task, "get_spring_client", lambda: spring_client)
    monkeypatch.setattr(task, "get_vector_store_mapper", lambda: vector_mapper)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_get_redis_client", lambda: redis_client)
    return spring_client


# 文章字段读取兼容字典与对象属性，缺失字段返回默认值
def test_get_article_field_supports_dict_and_object() -> None:
    class _Article:
        title = "orm-title"

    assert task._get_article_field({"title": "dict-title"}, "title") == "dict-title"
    assert task._get_article_field(_Article(), "title") == "orm-title"
    assert (
        task._get_article_field({"title": "dict-title"}, "content", "fallback")
        == "fallback"
    )


# 标题内容标签首尾空白被忽略且哈希为 32 位
def test_compute_article_hash_ignores_surrounding_whitespace() -> None:
    padded = task._compute_article_hash(
        {"title": " 标题 ", "content": " 内容", "tags": " go "}
    )
    plain = task._compute_article_hash(
        {"title": "标题", "content": "内容", "tags": "go"}
    )

    assert padded == plain
    assert len(padded) == 32


# 内容变化后文章哈希值随之改变
def test_compute_article_hash_changes_with_content() -> None:
    before = task._compute_article_hash({"title": "标题", "content": "旧内容"})
    after = task._compute_article_hash({"title": "标题", "content": "新内容"})

    assert before != after


# 首次无水位时返回已发布文章但不提前提交哈希
@pytest.mark.anyio
async def test_changed_articles_returns_all_published_without_saving_hash() -> None:
    articles = [
        {"id": 1, "status": 1, "title": "a", "content": "x"},
        {"id": 2, "status": 0, "title": "b", "content": "y"},
    ]

    changed = await task._get_changed_articles(articles, None)

    assert [item["id"] for item in changed] == [1]


# 哈希未变化的文章被跳过且不重新保存，批量读取走 get_many
@pytest.mark.anyio
async def test_changed_articles_skips_unchanged_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """内容哈希未变化的文章经 MGet 批量比对后被跳过"""
    article = {"id": 1, "status": 1, "title": "a", "content": "x"}
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(return_value=task._compute_article_hash(article))
    save = AsyncMock()
    monkeypatch.setattr(task, "_save_article_content_hash", save)

    changed = await task._get_changed_articles(
        [article], datetime(2026, 1, 1), redis_client
    )

    assert changed == []
    redis_client.get_many.assert_awaited_once()
    save.assert_not_awaited()


# 首次出现与内容变更的文章都被纳入但不提前保存哈希
@pytest.mark.anyio
async def test_changed_articles_includes_new_and_modified_without_saving_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """首次出现与内容变更的文章都入选，hash 不在筛选阶段提前写回"""
    new_article = {"id": 1, "status": 1, "title": "a", "content": "x"}
    modified_article = {"id": 2, "status": 1, "title": "b", "content": "y"}
    cached: dict[str, str | None] = {
        RedisKeys.article_content_hash(1): None,
        RedisKeys.article_content_hash(2): "stale-hash",
    }
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(side_effect=lambda key: cached.get(key))
    save = AsyncMock()
    monkeypatch.setattr(task, "_save_article_content_hash", save)

    changed = await task._get_changed_articles(
        [new_article, modified_article], datetime(2026, 1, 1), redis_client
    )

    assert [item["id"] for item in changed] == [1, 2]
    redis_client.get_many.assert_awaited_once()
    save.assert_not_awaited()


# 缺少 id 的文章被跳过且不保存哈希
@pytest.mark.anyio
async def test_changed_articles_skips_articles_without_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """缺少 id 的文章直接跳过且不产生单键 hash 读取"""
    save = AsyncMock()
    monkeypatch.setattr(task, "_save_article_content_hash", save)
    redis_client = FakeRedisClient()

    changed = await task._get_changed_articles(
        [{"status": 1, "title": "a"}], datetime(2026, 1, 1), redis_client
    )

    assert changed == []
    save.assert_not_awaited()


# 删除向量库中多出的文章并清理对应内容哈希缓存
@pytest.mark.anyio
async def test_remove_stale_vectors_deletes_diff_and_content_hashes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={1, 2, 3})
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=2)
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "_get_redis_client", lambda: redis_client)

    deleted = await task._remove_stale_vectors(vector_mapper, [{"id": 1}])

    assert deleted == 2
    vector_mapper.delete_by_article_ids.assert_awaited_once_with([2, 3])
    redis_client.delete.assert_awaited_once_with(
        RedisKeys.article_content_hash(2), RedisKeys.article_content_hash(3)
    )


# 无多余向量时不执行删除与缓存清理
@pytest.mark.anyio
async def test_remove_stale_vectors_skips_when_nothing_stale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={1})
    vector_mapper.delete_by_article_ids = AsyncMock()
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "_get_redis_client", lambda: redis_client)

    deleted = await task._remove_stale_vectors(vector_mapper, [{"id": 1}])

    assert deleted == 0
    vector_mapper.delete_by_article_ids.assert_not_awaited()
    redis_client.delete.assert_not_awaited()


# Redis 不可用时仍完成多余向量的删除
@pytest.mark.anyio
async def test_remove_stale_vectors_tolerates_missing_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={5})
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=1)
    monkeypatch.setattr(task, "_get_redis_client", lambda: None)

    assert await task._remove_stale_vectors(vector_mapper, []) == 1


# 拉取已发布文章失败时提前返回且不写入向量
@pytest.mark.anyio
async def test_export_returns_when_article_fetch_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_mapper = Mock()
    vector_mapper.upsert_articles = AsyncMock()
    spring_client = Mock()
    spring_client.get_published_articles = AsyncMock(
        side_effect=RuntimeError("spring unavailable")
    )
    monkeypatch.setattr(task, "get_spring_client", lambda: spring_client)
    monkeypatch.setattr(task, "get_vector_store_mapper", lambda: vector_mapper)
    monkeypatch.setattr(task, "_get_redis_client", lambda: FakeRedisClient())

    await task._export_article_vectors_to_postgres()

    vector_mapper.upsert_articles.assert_not_awaited()


# 快照分页不完整时跳过差集清理且不写入向量
@pytest.mark.anyio
async def test_export_skips_stale_cleanup_when_snapshot_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={1, 2})
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=1)
    vector_mapper.upsert_articles = AsyncMock()
    _patch_sources(
        monkeypatch,
        pages=[
            {"records": [{"id": 1, "status": 1}], "total": 50},
            {"records": [], "total": 50},
        ],
        vector_mapper=vector_mapper,
        redis_client=FakeRedisClient(),
    )
    monkeypatch.setattr(
        task, "_get_last_sync_time", AsyncMock(return_value=datetime(2026, 1, 1))
    )
    monkeypatch.setattr(task, "_get_changed_articles", AsyncMock(return_value=[]))

    await task._export_article_vectors_to_postgres()

    # 分页不完整时差集口径失效，必须跳过快照清理
    vector_mapper.delete_by_article_ids.assert_not_awaited()
    vector_mapper.upsert_articles.assert_not_awaited()


# 无变更文章时不写入向量也不更新同步时间
@pytest.mark.anyio
async def test_export_returns_when_no_changed_articles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={1})
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=0)
    vector_mapper.upsert_articles = AsyncMock()
    _patch_sources(
        monkeypatch,
        pages=[{"records": [{"id": 1, "status": 1}], "total": 1}],
        vector_mapper=vector_mapper,
        redis_client=FakeRedisClient(),
    )
    monkeypatch.setattr(
        task, "_get_last_sync_time", AsyncMock(return_value=datetime(2026, 1, 1))
    )
    monkeypatch.setattr(task, "_get_changed_articles", AsyncMock(return_value=[]))
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    await task._export_article_vectors_to_postgres()

    vector_mapper.upsert_articles.assert_not_awaited()
    save_time.assert_not_awaited()


# 变更文章按批写入向量并携带完整元数据，完成后保存同步时间
@pytest.mark.anyio
async def test_export_upserts_batch_and_saves_sync_time(
    monkeypatch: pytest.MonkeyPatch,
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    article = {
        "id": 9,
        "status": 1,
        "title": "标题",
        "content": "内容",
        "tags": "go",
        "user_id": 3,
        "views": 5,
    }
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={9})
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=1)
    vector_mapper.upsert_articles = AsyncMock(return_value=1)
    redis_client = FakeRedisClient()
    _patch_sources(
        monkeypatch,
        pages=[{"records": [article], "total": 1}],
        vector_mapper=vector_mapper,
        redis_client=redis_client,
    )
    monkeypatch.setattr(
        task, "_get_last_sync_time", AsyncMock(return_value=datetime(2026, 1, 1))
    )
    monkeypatch.setattr(
        task, "_get_changed_articles", AsyncMock(return_value=[article])
    )
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    await task._export_article_vectors_to_postgres()

    upsert_kwargs = vector_mapper.upsert_articles.await_args.kwargs
    assert upsert_kwargs["article_ids"] == [9]
    assert upsert_kwargs["titles"] == ["标题"]
    assert upsert_kwargs["contents"] == ["内容"]
    assert upsert_kwargs["metadata_list"] == [
        {
            "user_id": 3,
            "tags": "go",
            "status": 1,
            "views": 5,
            "create_at": "",
            "update_at": "",
        }
    ]
    save_time.assert_awaited_once()
    redis_client.set.assert_any_await(
        RedisKeys.article_content_hash(9), task._compute_article_hash(article)
    )
    # 有向量写入必须失效检索缓存，否则增强检索会继续用旧向量打分
    fake_vector_cache_invalidation.assert_awaited_once_with()


# 分批写入全部失败重试后不更新同步时间
@pytest.mark.anyio
async def test_export_does_not_save_sync_time_when_all_batches_fail(
    monkeypatch: pytest.MonkeyPatch,
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    article = {"id": 9, "status": 1, "title": "t", "content": "c", "tags": ""}
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={9})
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=0)
    vector_mapper.upsert_articles = AsyncMock(side_effect=RuntimeError("upsert failed"))
    _patch_sources(
        monkeypatch,
        pages=[{"records": [article], "total": 1}],
        vector_mapper=vector_mapper,
        redis_client=FakeRedisClient(),
    )
    monkeypatch.setattr(
        task, "_get_last_sync_time", AsyncMock(return_value=datetime(2026, 1, 1))
    )
    monkeypatch.setattr(
        task, "_get_changed_articles", AsyncMock(return_value=[article])
    )
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)
    sleep = AsyncMock()
    monkeypatch.setattr(task, "asyncio", Mock(sleep=sleep))

    await task._export_article_vectors_to_postgres()

    assert vector_mapper.upsert_articles.await_count == 3
    assert sleep.await_count == 2
    save_time.assert_not_awaited()
    # 一条都没写成功时向量未变化，不应触发检索缓存失效
    fake_vector_cache_invalidation.assert_not_awaited()


# 旧向量删除失败时重试整个批次，不得继续插入造成重复向量
@pytest.mark.anyio
async def test_export_retries_batch_when_old_vector_delete_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    article = {"id": 9, "status": 1, "title": "t", "content": "c", "tags": ""}
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={9})
    vector_mapper.delete_by_article_ids = AsyncMock(
        side_effect=RuntimeError("delete failed")
    )
    vector_mapper.upsert_articles = AsyncMock(return_value=1)
    redis_client = FakeRedisClient()
    _patch_sources(
        monkeypatch,
        pages=[{"records": [article], "total": 1}],
        vector_mapper=vector_mapper,
        redis_client=redis_client,
    )
    monkeypatch.setattr(
        task, "_get_last_sync_time", AsyncMock(return_value=datetime(2026, 1, 1))
    )
    monkeypatch.setattr(
        task, "_get_changed_articles", AsyncMock(return_value=[article])
    )
    monkeypatch.setattr(task, "asyncio", Mock(sleep=AsyncMock()))

    await task._export_article_vectors_to_postgres()

    assert vector_mapper.delete_by_article_ids.await_count == 3
    vector_mapper.upsert_articles.assert_not_awaited()
    redis_client.set.assert_not_awaited()


# 关闭增量同步时仅推送已发布文章且不更新增量时间
@pytest.mark.anyio
async def test_export_full_mode_uses_published_articles(
    monkeypatch: pytest.MonkeyPatch,
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    published = {"id": 1, "status": 1, "title": "a", "content": "x", "tags": ""}
    draft = {"id": 2, "status": 0, "title": "b", "content": "y", "tags": ""}
    vector_mapper = Mock()
    vector_mapper.list_article_ids = AsyncMock(return_value={1})
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=0)
    vector_mapper.upsert_articles = AsyncMock(return_value=1)
    _patch_sources(
        monkeypatch,
        pages=[{"records": [published, draft], "total": 2}],
        vector_mapper=vector_mapper,
        redis_client=FakeRedisClient(),
    )
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    await task._export_article_vectors_to_postgres(enable_incremental_sync=False)

    assert vector_mapper.upsert_articles.await_args.kwargs["article_ids"] == [1]
    save_time.assert_not_awaited()
    fake_vector_cache_invalidation.assert_awaited_once_with()


# 未获取到分布式锁时跳过向量导出且不释放锁
@pytest.mark.anyio
async def test_export_async_skips_when_lock_is_not_acquired(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient(None)
    dependencies = _fake_dependencies(redis_client=redis_client)
    export = AsyncMock()
    monkeypatch.setattr(task, "_export_article_vectors_to_postgres", export)

    await task.export_article_vectors_to_postgres_async(dependencies=dependencies)

    export.assert_not_awaited()
    redis_client.unlock.assert_not_awaited()
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, RedisKeys.LOCK_TASK_VECTOR_SYNC_EXPIRE
    )


# 获取锁后透传增量开关给导出函数并释放锁
@pytest.mark.anyio
async def test_export_async_unlocks_and_forwards_incremental_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    dependencies = _fake_dependencies(redis_client=redis_client)
    export = AsyncMock()
    monkeypatch.setattr(task, "_export_article_vectors_to_postgres", export)

    await task.export_article_vectors_to_postgres_async(
        dependencies=dependencies, enable_incremental_sync=False
    )

    export.assert_awaited_once_with(dependencies, enable_incremental_sync=False)
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, "lock-value"
    )


# 初始化哈希缓存时只补缺少的文章并保存同步时间
@pytest.mark.anyio
async def test_hash_init_skips_existing_hashes_and_saves_timestamp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    articles = [
        {"id": 1, "status": 1, "title": "a", "content": "x"},
        {"id": 2, "status": 1, "title": "b", "content": "y"},
        {"id": 3, "status": 0, "title": "c", "content": "z"},
    ]
    spring_client = Mock()
    spring_client.get_published_articles = AsyncMock(
        return_value={"records": articles, "total": 3}
    )
    redis_client = FakeRedisClient()
    redis_client.get_many = AsyncMock(
        return_value={RedisKeys.article_content_hash(1): "existing"}
    )
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    await task._initialize_article_content_hash_cache(
        dependencies=_fake_dependencies(
            spring_client=spring_client, redis_client=redis_client
        )
    )

    redis_client.get_many.assert_awaited_once()
    redis_client.set_many.assert_awaited_once()
    assert set(redis_client.set_many.await_args.args[0]) == {
        RedisKeys.article_content_hash(2)
    }
    save_time.assert_awaited_once()


# 无已发布文章时不保存同步时间
@pytest.mark.anyio
async def test_hash_init_returns_when_no_articles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spring_client = Mock()
    spring_client.get_published_articles = AsyncMock(
        return_value={"records": [], "total": 0}
    )
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    await task._initialize_article_content_hash_cache(
        dependencies=_fake_dependencies(spring_client=spring_client)
    )

    save_time.assert_not_awaited()


# 同步时间戳按 ISO 字符串解析为 datetime
@pytest.mark.anyio
async def test_get_last_sync_time_parses_iso_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(return_value="2026-09-01T10:00:00")
    monkeypatch.setattr(task, "_get_redis_client", lambda: redis_client)

    assert await task._get_last_sync_time() == datetime(2026, 9, 1, 10, 0, 0)


# Redis 读取异常时同步时间戳返回 None
@pytest.mark.anyio
async def test_get_last_sync_time_returns_none_on_redis_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(side_effect=RuntimeError("redis down"))
    monkeypatch.setattr(task, "_get_redis_client", lambda: redis_client)

    assert await task._get_last_sync_time() is None


# 保存时间戳写入 ISO 字符串且吞掉 Redis 异常
@pytest.mark.anyio
async def test_save_sync_time_swallows_redis_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    redis_client.set = AsyncMock(side_effect=RuntimeError("redis down"))
    monkeypatch.setattr(task, "_get_redis_client", lambda: redis_client)

    await task._save_sync_time(datetime(2026, 9, 1))

    redis_client.set.assert_awaited_once_with(
        RedisKeys.VECTOR_SYNC_TIME, "2026-09-01T00:00:00"
    )


# Redis 不可用时文章哈希读写均静默跳过
@pytest.mark.anyio
async def test_article_hash_access_is_noop_without_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(task, "_get_redis_client", lambda: None)

    assert await task._get_article_content_hash(1) is None
    await task._save_article_content_hash(1, "hash-value")


# 精确删除按主键删除向量并清理内容哈希，不查询 Spring
@pytest.mark.anyio
async def test_exact_vector_delete_removes_vectors_and_hashes(
    monkeypatch: pytest.MonkeyPatch,
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    vector_mapper = Mock()
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=2)
    redis_client = FakeRedisClient()
    spring_client = Mock()
    spring_client.get_articles_by_ids = AsyncMock(return_value=[])

    monkeypatch.setattr(task, "get_spring_client", lambda: spring_client)
    monkeypatch.setattr(task, "get_vector_store_mapper", lambda: vector_mapper)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.export_article_vectors_by_changes_async("delete", [11, 12])

    vector_mapper.delete_by_article_ids.assert_awaited_once_with([11, 12])
    redis_client.delete.assert_awaited_once()
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, RedisKeys.LOCK_TASK_VECTOR_SYNC_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_VECTOR_SYNC, "lock-value"
    )
    spring_client.get_articles_by_ids.assert_not_awaited()
    fake_vector_cache_invalidation.assert_awaited_once_with()


# 精确写入只处理已发布且内容变化的文章
@pytest.mark.anyio
async def test_exact_vector_upsert_only_writes_changed_published_articles(
    monkeypatch: pytest.MonkeyPatch,
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    vector_mapper = Mock()
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=1)
    vector_mapper.upsert_articles = AsyncMock(return_value=1)
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(return_value=None)
    spring_client = Mock()
    spring_client.get_articles_by_ids = AsyncMock(
        return_value=[
            {"id": 11, "title": "标题", "content": "内容", "tags": "go", "status": 1},
            {"id": 12, "title": "草稿", "content": "内容", "tags": "", "status": 0},
        ]
    )

    monkeypatch.setattr(task, "get_spring_client", lambda: spring_client)
    monkeypatch.setattr(task, "get_vector_store_mapper", lambda: vector_mapper)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.export_article_vectors_by_changes_async("update", [11, 12])

    spring_client.get_articles_by_ids.assert_awaited_once_with([11, 12])
    vector_mapper.upsert_articles.assert_awaited_once()
    written_ids = vector_mapper.upsert_articles.await_args.kwargs["article_ids"]
    assert written_ids == [11]
    fake_vector_cache_invalidation.assert_awaited_once_with()


# 内容哈希一致时跳过向量写入，避免无意义写放大
@pytest.mark.anyio
async def test_exact_vector_upsert_skips_unchanged_content(
    monkeypatch: pytest.MonkeyPatch,
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    article = {"id": 11, "title": "标题", "content": "内容", "tags": "go", "status": 1}
    current_hash = task._compute_article_hash(article)

    vector_mapper = Mock()
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=0)
    vector_mapper.upsert_articles = AsyncMock(return_value=0)
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(return_value=current_hash)
    spring_client = Mock()
    spring_client.get_articles_by_ids = AsyncMock(return_value=[article])

    monkeypatch.setattr(task, "get_spring_client", lambda: spring_client)
    monkeypatch.setattr(task, "get_vector_store_mapper", lambda: vector_mapper)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.export_article_vectors_by_changes_async("update", [11])

    vector_mapper.upsert_articles.assert_not_awaited()
    # 内容未变化时向量没被改写，不需要失效检索缓存
    fake_vector_cache_invalidation.assert_not_awaited()


# 删除墓碑必须写在当前服务的 Redis DB，且写文章前优先过滤墓碑
@pytest.mark.anyio
async def test_vector_delete_tombstone_helpers() -> None:
    redis_client = FakeRedisClient()
    await task._mark_tombstoned_article_ids([9], redis_client)

    redis_client.set.assert_awaited_once_with(
        RedisKeys.article_deleted(9), "1", ex=RedisKeys.ARTICLE_DELETED_TTL_SECONDS
    )

    redis_client.get_many = AsyncMock(return_value={RedisKeys.article_deleted(9): "1"})
    active, tombstoned = await task._filter_tombstoned_article_ids(
        [9, 10], redis_client
    )
    assert active == [10]
    assert tombstoned == [9]
    redis_client.get_many.assert_awaited_once_with(
        [RedisKeys.article_deleted(9), RedisKeys.article_deleted(10)]
    )
    redis_client.set_many.assert_awaited_once_with(
        {RedisKeys.article_deleted(9): "1"},
        ex=RedisKeys.ARTICLE_DELETED_TTL_SECONDS,
    )


@pytest.mark.anyio
async def test_exact_vector_upsert_failure_keeps_hash_untouched_for_requeue_retry(
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    """精确同步写向量失败时不推进 Redis hash，重投后仍判为变更并成功写入"""
    article = {"id": 21, "status": 1, "title": "标题", "content": "正文", "tags": "go"}
    vector_mapper = Mock()
    vector_mapper.delete_by_article_ids = AsyncMock(return_value=1)
    vector_mapper.upsert_articles = AsyncMock(
        side_effect=[RuntimeError("vector db down"), 2]
    )
    spring_client = Mock()
    spring_client.get_articles_by_ids = AsyncMock(return_value=[article])
    redis_client = FakeRedisClient()
    dependencies = task.VectorSyncDependencies(
        spring_client=spring_client,
        vector_mapper=vector_mapper,
        redis_client=redis_client,
    )

    with pytest.raises(RuntimeError, match="vector db down"):
        await task.export_article_vectors_by_changes_async("update", [21], dependencies)

    redis_client.set_many.assert_not_awaited()
    redis_client.set.assert_not_awaited()
    redis_client.unlock.assert_awaited_once()
    fake_vector_cache_invalidation.assert_not_awaited()

    await task.export_article_vectors_by_changes_async("update", [21], dependencies)
    assert vector_mapper.upsert_articles.await_count == 2
    redis_client.set_many.assert_awaited_once_with(
        {RedisKeys.article_content_hash(21): task._compute_article_hash(article)},
        ex=None,
    )
    fake_vector_cache_invalidation.assert_awaited_once_with()


@pytest.mark.anyio
async def test_exact_vector_delete_failure_keeps_hash_untouched(
    fake_vector_cache_invalidation: AsyncMock,
) -> None:
    """精确同步删除旧向量失败时不写新向量也不更新 Redis hash"""
    article = {"id": 22, "status": 1, "title": "t", "content": "c", "tags": ""}
    vector_mapper = Mock()
    vector_mapper.delete_by_article_ids = AsyncMock(
        side_effect=RuntimeError("delete failed")
    )
    vector_mapper.upsert_articles = AsyncMock(return_value=1)
    spring_client = Mock()
    spring_client.get_articles_by_ids = AsyncMock(return_value=[article])
    redis_client = FakeRedisClient()
    dependencies = task.VectorSyncDependencies(
        spring_client=spring_client,
        vector_mapper=vector_mapper,
        redis_client=redis_client,
    )

    with pytest.raises(RuntimeError, match="delete failed"):
        await task.export_article_vectors_by_changes_async("update", [22], dependencies)

    vector_mapper.upsert_articles.assert_not_awaited()
    redis_client.set_many.assert_not_awaited()
    redis_client.unlock.assert_awaited_once()
    fake_vector_cache_invalidation.assert_not_awaited()


@pytest.mark.anyio
async def test_vector_mq_exact_sync_lock_wait_timeout_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MQ 精确向量同步显式传有限锁等待上限，抢不到锁抛 DistributedLockTimeoutError"""
    monkeypatch.setattr(Defaults, "LOCK_SYNC_EVENT_WAIT_SECONDS", 0.03)
    redis_client = FakeRedisClient(lock_value=None)
    dependencies = _fake_dependencies(redis_client=redis_client)
    exact = AsyncMock()
    monkeypatch.setattr(task, "_sync_changed_articles", exact)

    with pytest.raises(DistributedLockTimeoutError):
        await task.export_article_vectors_by_changes_async("update", [3], dependencies)

    exact.assert_not_awaited()
    redis_client.unlock.assert_not_awaited()
