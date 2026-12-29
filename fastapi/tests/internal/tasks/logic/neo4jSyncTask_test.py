import asyncio
from collections.abc import Generator
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.base import DistributedLockTimeoutError
from app.core.constants import Defaults, RedisKeys
from app.internal.tasks.logic import neo4jSyncTask as task


class FakeRedisClient:
    """最小化模拟 Redis 客户端，只覆盖同步时间戳读写"""

    def __init__(self, lock_value: str | None = "lock-value") -> None:
        self.try_lock = AsyncMock(return_value=lock_value)
        self.unlock = AsyncMock(return_value=True)
        self.get = AsyncMock(return_value=None)
        self.exists = AsyncMock(return_value=0)
        self.set = AsyncMock()


class SummaryWithoutCounters:
    """模拟没有 counters 属性的 Neo4j 结果摘要"""


class CacheInvalidationSpy:
    """记录同步任务触发的三类图谱缓存失效调用"""

    def __init__(self) -> None:
        """初始化整命名空间、按文章、按用户三条失效链路的替身"""
        self.full = AsyncMock()
        self.articles = AsyncMock()
        self.users = AsyncMock()


@pytest.fixture(autouse=True)
def silence_logger(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Neo4j 同步任务日志密集，测试中静默日志"""
    monkeypatch.setattr(task, "Logger", Mock())
    yield


@pytest.fixture(autouse=True)
def fake_cache_invalidation(
    monkeypatch: pytest.MonkeyPatch,
) -> CacheInvalidationSpy:
    """拦截图谱缓存失效

    失效入口内部走 get_graph_signal_cache() 等 lru_cache 单例，它们自带 Redis 客户端，
    和任务里被替换的客户端不是同一个对象；不拦截就会真实拨号并等满连接超时
    """
    spy = CacheInvalidationSpy()
    monkeypatch.setattr(task, "invalidate_graph_signal_caches_full", spy.full)
    monkeypatch.setattr(
        task, "invalidate_graph_signal_cache_for_articles", spy.articles
    )
    monkeypatch.setattr(task, "invalidate_graph_signal_cache_for_users", spy.users)
    return spy


def _build_neo4j_client(**attributes: Any) -> Mock:
    """构造 Neo4j 客户端替身，install_schema 默认提供可等待实现"""
    return Mock(install_schema=AsyncMock(), **attributes)


def _build_service(
    monkeypatch: pytest.MonkeyPatch, neo4j_client: Mock
) -> task.KnowledgeGraphSyncService:
    return task.KnowledgeGraphSyncService(neo4j_client, Mock())


@pytest.mark.anyio
async def test_manual_neo4j_sync_runs_incremental_reconcile_without_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    regular = AsyncMock()
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "_sync_mysql_to_neo4j", regular)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.sync_neo4j_manually_async(False)

    regular.assert_awaited_once_with(force_full=False)
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, RedisKeys.LOCK_TASK_NEO4J_SYNC_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, "lock-value"
    )


@pytest.mark.anyio
async def test_manual_neo4j_sync_full_flag_runs_full_rebuild(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    regular = AsyncMock()
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "_sync_mysql_to_neo4j", regular)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.sync_neo4j_manually_async(True)

    regular.assert_awaited_once_with(force_full=True)
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, RedisKeys.LOCK_TASK_NEO4J_SYNC_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, "lock-value"
    )


# 时间格式化对 datetime 取 ISO 串、字符串直通、None 用当前时间
def test_format_datetime_handles_datetime_text_and_empty() -> None:
    fixed = datetime(2026, 9, 1, 12, 0, 0)

    assert task.KnowledgeGraphSyncService._format_datetime(fixed) == fixed.isoformat()
    assert task.KnowledgeGraphSyncService._format_datetime("2026-09-01") == "2026-09-01"
    assert datetime.fromisoformat(task.KnowledgeGraphSyncService._format_datetime(None))


# 关系键按 用户:目标:类型 三段以冒号拼接
def test_build_relation_key_joins_parts_with_colon() -> None:
    assert task.KnowledgeGraphSyncService._build_relation_key(1, 2, "go") == "1:2:go"


# 摘要或 counters 缺失时删除计数为 0，否则累加节点与关系删除数
def test_extract_deleted_count_handles_missing_counters() -> None:
    assert task.KnowledgeGraphSyncService._extract_deleted_count(None) == 0
    assert (
        task.KnowledgeGraphSyncService._extract_deleted_count(SummaryWithoutCounters())
        == 0
    )

    counters = Mock(nodes_deleted=2, relationships_deleted=3)
    assert (
        task.KnowledgeGraphSyncService._extract_deleted_count(Mock(counters=counters))
        == 5
    )


# 用户字段映射并补角色邮箱默认值，跳过缺少 id 的行
def test_normalize_users_maps_fields_and_skips_missing_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_service(monkeypatch, _build_neo4j_client())
    rows = [
        {
            "id": "1",
            "name": "alice",
            "age": "25",
            "role": None,
            "created_at": None,
            "phone": "13800138000",
        },
        {"id": "2", "name": "bob"},
        {"name": "no-id"},
    ]

    users = service._normalize_users(rows)

    assert len(users) == 2
    assert users[0]["id"] == 1
    assert users[0]["name"] == "alice"
    assert users[0]["age"] == 25
    assert users[0]["role"] == "user"
    assert users[0]["email"] == ""
    assert users[0]["phone"] == "13800138000"
    assert users[0]["signature"] == ""
    assert users[1]["age"] == 0


# 文章归一化转换数值字段并计算内容哈希与标签关系，跳过缺 id 行
def test_normalize_articles_computes_hash_and_tag_relations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_service(monkeypatch, _build_neo4j_client())
    rows = [
        {
            "id": "7",
            "title": "标题",
            "content": "内容",
            "tags": "go, python",
            "status": 1,
            "views": "3",
            "user_id": "2",
            "sub_category_id": None,
        },
        {"id": None},
    ]

    articles = service._normalize_articles(rows)

    assert len(articles) == 1
    assert articles[0]["views"] == 3
    assert articles[0]["userId"] == 2
    assert articles[0]["subCategoryId"] is None
    assert "updatedAt" not in articles[0]
    assert articles[0]["contentHash"] == service._compute_content_hash(
        "标题", "内容", "go, python"
    )
    assert service._build_article_tag_relations(articles) == [
        {"articleId": 7, "tagName": "go"},
        {"articleId": 7, "tagName": "python"},
    ]


# 文章归一化只保留已发布文章，草稿不进入知识图谱
def test_normalize_articles_skips_unpublished_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_service(monkeypatch, _build_neo4j_client())
    rows = [
        {"id": 1, "title": "已发布", "status": 1},
        {"id": 2, "title": "草稿", "status": 0},
        {"id": 3, "title": "字符串状态", "status": "1"},
    ]

    articles = service._normalize_articles(rows)

    assert [item["id"] for item in articles] == [1, 3]


# 精确同步遇到未发布文章时按删除处理，避免取消发布后节点残留在图谱
@pytest.mark.anyio
async def test_sync_article_changes_deletes_unpublished_articles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(run_write_query=AsyncMock())
    service = _build_service(monkeypatch, client)
    service.spring_client.get_articles_by_ids = AsyncMock(
        return_value=[{"id": 1, "title": "草稿", "status": 0}]
    )

    result = await service._sync_article_changes(
        [{"resource": "articles", "change_type": "update", "ids": [1]}]
    )

    assert result["articles_deleted"] == 1
    client.run_write_query.assert_awaited_once_with(
        task.Scripts.NEO4J_DELETE_ARTICLES_BY_IDS_CYPHER, {"ids": [1]}
    )


# 点赞与关注记录缺少用户或目标时被跳过
def test_normalize_likes_and_focus_skip_incomplete_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service = _build_service(monkeypatch, _build_neo4j_client())

    likes = service._normalize_likes(
        [
            {"user_id": "1", "article_id": "2", "created_time": None},
            {"user_id": None, "article_id": "3"},
            {"user_id": "4", "article_id": None},
        ]
    )
    focus = service._normalize_focus(
        [{"user_id": "1", "focus_id": "2"}, {"user_id": None, "focus_id": "3"}]
    )

    assert [item["articleId"] for item in likes] == [2]
    assert [item["followerId"] for item in focus] == [1]
    assert [item["followedId"] for item in focus] == [2]


# 建图 schema 委托 neomodel 客户端按模型声明安装约束
@pytest.mark.anyio
async def test_ensure_schema_delegates_to_client_install_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client()
    service = _build_service(monkeypatch, client)

    await service._ensure_schema()

    client.install_schema.assert_awaited_once()


# 空行集直接返回 0 且不发起写查询
@pytest.mark.anyio
async def test_batch_write_returns_zero_for_empty_rows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(run_write_query=AsyncMock())
    service = _build_service(monkeypatch, client)

    assert await service._batch_write([], "CYPHER", "用户") == 0
    client.run_write_query.assert_not_awaited()


# 1201 行按 500 分批写入为 500/500/201 并返回总数 1201
@pytest.mark.anyio
async def test_batch_write_splits_rows_into_batches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(run_write_query=AsyncMock())
    service = _build_service(monkeypatch, client)
    rows = [{"id": index} for index in range(1201)]

    written = await service._batch_write(rows, "CYPHER", "用户", batch_size=500)

    assert written == 1201
    assert client.run_write_query.await_count == 3
    batch_sizes = [
        len(call.args[1]["rows"]) for call in client.run_write_query.await_args_list
    ]
    assert batch_sizes == [500, 500, 201]


# 保留键为空时跳过清理且不发起写查询
@pytest.mark.anyio
async def test_cleanup_write_skips_empty_keep_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(run_write_query=AsyncMock())
    service = _build_service(monkeypatch, client)

    assert await service._cleanup_write("CYPHER", {"ids": []}, "文章") == 0
    assert await service._cleanup_write("CYPHER", {"keys": []}, "关系") == 0
    client.run_write_query.assert_not_awaited()


# 2500 个关系键按 1000 分批执行 3 次写查询
@pytest.mark.anyio
async def test_cleanup_write_batches_relation_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(run_write_query=AsyncMock(return_value=None))
    service = _build_service(monkeypatch, client)
    keys = [f"key-{index}" for index in range(2500)]

    deleted = await service._cleanup_write("CYPHER", {"keys": keys}, "关系")

    assert deleted == 0
    assert client.run_write_query.await_count == 3
    batch_sizes = [
        len(call.args[1]["keys"]) for call in client.run_write_query.await_args_list
    ]
    assert batch_sizes == [1000, 1000, 500]


# 节点清理一次性传入完整 id 集合而非分批
@pytest.mark.anyio
async def test_cleanup_write_sends_node_ids_in_single_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(run_write_query=AsyncMock(return_value=None))
    service = _build_service(monkeypatch, client)
    ids = list(range(2500))

    await service._cleanup_write("CYPHER", {"ids": ids}, "节点")

    # 节点清理必须一次传入完整集合，分批会误删集合之外的节点
    client.run_write_query.assert_awaited_once_with("CYPHER", {"ids": ids})


# 清理返回的摘要计数累加为节点与关系删除总数
@pytest.mark.anyio
async def test_cleanup_write_sums_deleted_counters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counters = Mock(nodes_deleted=2, relationships_deleted=3)
    client = _build_neo4j_client(
        run_write_query=AsyncMock(return_value=Mock(counters=counters))
    )
    service = _build_service(monkeypatch, client)

    assert await service._cleanup_write("CYPHER", {"ids": [1]}, "节点") == 5


# 图数据总数兼容 int 与数字字符串，非法值或空结果视为无数据
@pytest.mark.anyio
async def test_has_graph_data_reads_total_as_int(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client()
    service = _build_service(monkeypatch, client)

    client.run_query = AsyncMock(return_value=[{"total": 3}])
    assert await service._has_graph_data() is True

    client.run_query = AsyncMock(return_value=[{"total": "4"}])
    assert await service._has_graph_data() is True

    client.run_query = AsyncMock(return_value=[{"total": "unknown"}])
    assert await service._has_graph_data() is False

    client.run_query = AsyncMock(return_value=[])
    assert await service._has_graph_data() is False


# 图数据为空时增量同步回退为全量同步
@pytest.mark.anyio
async def test_sync_incremental_falls_back_to_full_sync_when_graph_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(
        run_query=AsyncMock(return_value=[{"total": 0}]), run_write_query=AsyncMock()
    )
    service = _build_service(monkeypatch, client)
    sync_all = AsyncMock(return_value={"users": 1})
    monkeypatch.setattr(service, "sync_all", sync_all)

    result = await service.sync_incremental(datetime(2026, 9, 1))

    assert result == {"users": 1}
    sync_all.assert_awaited_once_with()


# 缺少上次同步时间时增量同步回退为全量同步
@pytest.mark.anyio
async def test_sync_incremental_falls_back_to_full_sync_without_watermark(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client(
        run_query=AsyncMock(return_value=[{"total": 2}]), run_write_query=AsyncMock()
    )
    service = _build_service(monkeypatch, client)
    sync_all = AsyncMock(return_value={})
    monkeypatch.setattr(service, "sync_all", sync_all)

    await service.sync_incremental(None)

    sync_all.assert_awaited_once_with()


# 有水位时按窗口增量抓取且不执行删除清理
@pytest.mark.anyio
async def test_sync_incremental_uses_watermark_window_and_skips_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    fake_cache_invalidation: CacheInvalidationSpy,
) -> None:
    client = _build_neo4j_client(
        run_query=AsyncMock(return_value=[{"total": 1}]), run_write_query=AsyncMock()
    )
    service = _build_service(monkeypatch, client)
    fetch = AsyncMock(return_value={})
    monkeypatch.setattr(service, "_fetch_snapshot", fetch)
    last_sync_time = datetime(2026, 9, 1, 8, 0, 0)

    result = await service.sync_incremental(last_sync_time)

    fetch.assert_awaited_once_with(last_sync_time)
    assert {"users", "articles", "tagged_as", "follows"} <= set(result)
    assert all(value == 0 for value in result.values())
    # 快照里没有分类变更时退化为按 id 精确失效，不做整命名空间失效
    fake_cache_invalidation.full.assert_not_awaited()
    fake_cache_invalidation.articles.assert_awaited_once_with([])


# 增量同步对水位线之后的文章同样先收敛旧关系，再写入新关系
@pytest.mark.anyio
async def test_sync_incremental_prunes_stale_relations_before_merge(
    monkeypatch: pytest.MonkeyPatch,
    fake_cache_invalidation: CacheInvalidationSpy,
) -> None:
    client = _build_neo4j_client(
        run_query=AsyncMock(return_value=[{"total": 1}]), run_write_query=AsyncMock()
    )
    service = _build_service(monkeypatch, client)
    monkeypatch.setattr(
        service,
        "_fetch_snapshot",
        AsyncMock(
            return_value={
                "articles": [
                    {
                        "id": 7,
                        "title": "标题",
                        "tags": "go",
                        "status": 1,
                        "views": 3,
                        "user_id": 1,
                        "sub_category_id": 2,
                        "create_at": "2026-01-01T00:00:00",
                        "update_at": "2026-01-02T00:00:00",
                    }
                ],
                "sub_categories": [{"id": 19, "name": "sql", "category_id": 2}],
            }
        ),
    )

    await service.sync_incremental(datetime(2026, 9, 1, 8, 0, 0))

    executed = [call.args[0] for call in client.run_write_query.await_args_list]
    assert task.Scripts.NEO4J_PRUNE_ARTICLE_SUB_CATEGORY_CYPHER in executed
    assert task.Scripts.NEO4J_PRUNE_SUB_CATEGORY_CATEGORY_CYPHER in executed
    # 分类维度变更影响范围无法枚举，必须退化为整命名空间失效
    fake_cache_invalidation.full.assert_awaited_once_with()
    fake_cache_invalidation.articles.assert_not_awaited()


# 全量同步汇总快照各类型节点与关系计数且不执行删除清理
@pytest.mark.anyio
async def test_sync_all_merges_snapshot_without_cleanup(
    monkeypatch: pytest.MonkeyPatch,
    fake_cache_invalidation: CacheInvalidationSpy,
) -> None:
    client = _build_neo4j_client(run_write_query=AsyncMock())
    service = _build_service(monkeypatch, client)
    monkeypatch.setattr(
        service,
        "_fetch_snapshot",
        AsyncMock(
            return_value={
                "users": [{"id": "1", "name": "alice"}],
                "articles": [
                    {
                        "id": "7",
                        "title": "标题",
                        "content": "内容",
                        "tags": "go",
                        "status": 1,
                        "user_id": "1",
                        "sub_category_id": None,
                    }
                ],
            }
        ),
    )
    cleanup = AsyncMock()
    monkeypatch.setattr(service, "_cleanup_deleted_graph_data", cleanup)

    result = await service.sync_all()

    assert result["users"] == 1
    assert result["articles"] == 1
    assert result["tags"] == 1
    assert result["tagged_as"] == 1
    assert result["published_by"] == 1
    cleanup.assert_not_awaited()
    fake_cache_invalidation.full.assert_awaited_once_with()


# 分类等基础维度始终全量抓取，其余按同步水位增量抓取
@pytest.mark.anyio
async def test_fetch_snapshot_always_fetches_base_dimensions_in_full(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _build_neo4j_client()
    service = _build_service(monkeypatch, client)
    spring_client = Mock()
    for method in (
        "get_neo4j_sync_users",
        "get_neo4j_sync_categories",
        "get_neo4j_sync_sub_categories",
        "get_neo4j_sync_articles",
        "get_neo4j_sync_likes",
        "get_neo4j_sync_collects",
        "get_neo4j_sync_comments",
        "get_neo4j_sync_focus",
    ):
        setattr(spring_client, method, AsyncMock(return_value=[]))
    service.spring_client = spring_client
    last_sync_time = datetime(2026, 9, 1, 8, 0, 0)

    snapshot = await service._fetch_snapshot(last_sync_time)

    assert set(snapshot) == {
        "users",
        "categories",
        "sub_categories",
        "articles",
        "likes",
        "collects",
        "comments",
        "focus",
    }
    assert spring_client.get_neo4j_sync_users.await_args.args[0] == (
        last_sync_time.isoformat()
    )
    # 分类与子分类是基础维度，始终全量抓取，避免增量窗口内无更新导致基础节点缺失
    assert spring_client.get_neo4j_sync_categories.await_args.args[0] is None
    assert spring_client.get_neo4j_sync_sub_categories.await_args.args[0] is None
    assert (
        spring_client.get_neo4j_sync_categories.await_args.kwargs["timeout"]
        == service.SYNC_FETCH_TIMEOUT
    )


# 同步产生变更时保存最新同步时间戳
@pytest.mark.anyio
async def test_sync_mysql_to_neo4j_saves_watermark_only_when_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync_service = Mock(
        sync_incremental=AsyncMock(return_value={"users": 0, "articles": 2})
    )
    monkeypatch.setattr(task, "get_knowledge_graph_sync_service", lambda: sync_service)
    monkeypatch.setattr(task, "_get_last_sync_time", AsyncMock(return_value=None))
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    result = await task._sync_mysql_to_neo4j()

    assert result == {"users": 0, "articles": 2}
    save_time.assert_awaited_once()


# 同步结果无变更时不更新同步时间戳
@pytest.mark.anyio
async def test_sync_mysql_to_neo4j_skips_watermark_when_nothing_changed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync_service = Mock(sync_incremental=AsyncMock(return_value={"users": 0}))
    monkeypatch.setattr(task, "get_knowledge_graph_sync_service", lambda: sync_service)
    monkeypatch.setattr(task, "_get_last_sync_time", AsyncMock(return_value=None))
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    await task._sync_mysql_to_neo4j()

    save_time.assert_not_awaited()


# 强制全量标记时调用全量同步并保存时间戳
@pytest.mark.anyio
async def test_sync_mysql_to_neo4j_uses_full_sync_when_forced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync_service = Mock(sync_all=AsyncMock(return_value={"users": 1}))
    monkeypatch.setattr(task, "get_knowledge_graph_sync_service", lambda: sync_service)
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    await task._sync_mysql_to_neo4j(force_full=True)

    sync_service.sync_all.assert_awaited_once_with()
    save_time.assert_awaited_once()


# 同步抛错时吞掉异常返回空结果且不保存时间戳
@pytest.mark.anyio
async def test_sync_mysql_to_neo4j_swallows_sync_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sync_service = Mock(
        sync_incremental=AsyncMock(side_effect=RuntimeError("neo4j unavailable"))
    )
    monkeypatch.setattr(task, "get_knowledge_graph_sync_service", lambda: sync_service)
    monkeypatch.setattr(task, "_get_last_sync_time", AsyncMock(return_value=None))
    save_time = AsyncMock()
    monkeypatch.setattr(task, "_save_sync_time", save_time)

    assert await task._sync_mysql_to_neo4j() == {}
    save_time.assert_not_awaited()


# 未获取到分布式锁时跳过同步且不释放锁
@pytest.mark.anyio
async def test_sync_async_skips_when_lock_is_not_acquired(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient(None)
    sync = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_sync_mysql_to_neo4j", sync)

    await task.sync_mysql_to_neo4j_async()

    sync.assert_not_awaited()
    redis_client.unlock.assert_not_awaited()
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, RedisKeys.LOCK_TASK_NEO4J_SYNC_EXPIRE
    )


# 获取锁后透传全量标记给同步函数并释放锁
@pytest.mark.anyio
async def test_sync_async_forwards_full_flag_and_releases_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    sync = AsyncMock()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "_sync_mysql_to_neo4j", sync)

    await task.sync_mysql_to_neo4j_async(force_full=True)

    sync.assert_awaited_once_with(force_full=True)
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, "lock-value"
    )


# 同步时间戳按 ISO 字符串解析为 datetime
@pytest.mark.anyio
async def test_get_last_sync_time_parses_iso_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(return_value="2026-09-01T08:00:00")
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    assert await task._get_last_sync_time() == datetime(2026, 9, 1, 8, 0, 0)


# Redis 读取异常时同步时间戳返回 None
@pytest.mark.anyio
async def test_get_last_sync_time_returns_none_on_redis_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    redis_client.get = AsyncMock(side_effect=RuntimeError("redis down"))
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    assert await task._get_last_sync_time() is None


# 保存时间戳写入 ISO 字符串且吞掉 Redis 异常
@pytest.mark.anyio
async def test_save_sync_time_swallows_redis_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    redis_client.set = AsyncMock(side_effect=RuntimeError("redis down"))
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task._save_sync_time(datetime(2026, 9, 1, 8, 0, 0))

    redis_client.set.assert_awaited_once_with(
        RedisKeys.NEO4J_SYNC_TIME, "2026-09-01T08:00:00"
    )


def _build_sync_service() -> tuple[task.KnowledgeGraphSyncService, Mock, Mock]:
    """构造带 mock 客户端的图谱同步服务"""
    neo4j_client = _build_neo4j_client()
    neo4j_client.run_write_query = AsyncMock(return_value=None)
    spring_client = Mock()
    service = task.KnowledgeGraphSyncService(neo4j_client, spring_client)
    return service, neo4j_client, spring_client


# 精确同步按主键删除文章节点
@pytest.mark.anyio
async def test_sync_changes_deletes_articles_by_ids(
    fake_cache_invalidation: CacheInvalidationSpy,
) -> None:
    service, neo4j_client, _ = _build_sync_service()

    await service.sync_changes(
        [{"resource": "articles", "change_type": "delete", "ids": [7, 8]}]
    )

    executed = [call.args[0] for call in neo4j_client.run_write_query.await_args_list]
    assert task.Scripts.NEO4J_DELETE_ARTICLES_BY_IDS_CYPHER in executed
    # 删除也要按被删文章 id 失效文章维度缓存
    fake_cache_invalidation.articles.assert_awaited_once_with([7, 8])
    fake_cache_invalidation.full.assert_not_awaited()


# 精确同步按主键拉取文章快照并写入节点与关系
@pytest.mark.anyio
async def test_sync_changes_upserts_articles_by_ids(
    fake_cache_invalidation: CacheInvalidationSpy,
) -> None:
    service, neo4j_client, spring_client = _build_sync_service()
    spring_client.get_articles_by_ids = AsyncMock(
        return_value=[
            {
                "id": 7,
                "title": "标题",
                "tags": "go,redis",
                "status": 1,
                "views": 3,
                "user_id": 1,
                "sub_category_id": 2,
                "create_at": "2026-01-01T00:00:00",
                "update_at": "2026-01-02T00:00:00",
            }
        ]
    )

    await service.sync_changes(
        [{"resource": "articles", "change_type": "update", "ids": [7]}]
    )

    spring_client.get_articles_by_ids.assert_awaited_once_with([7])
    executed = [call.args[0] for call in neo4j_client.run_write_query.await_args_list]
    assert task.Scripts.NEO4J_MERGE_ARTICLES_CYPHER in executed
    assert task.Scripts.NEO4J_MERGE_TAGGED_AS_CYPHER in executed
    fake_cache_invalidation.articles.assert_awaited_once_with([7])
    fake_cache_invalidation.users.assert_awaited_once_with([])


# 精确同步改子分类、作者或标签时先删旧关系再 MERGE，避免图上残留两条归属关系
@pytest.mark.anyio
async def test_sync_changes_prunes_stale_article_relations_before_merge() -> None:
    service, neo4j_client, spring_client = _build_sync_service()
    spring_client.get_articles_by_ids = AsyncMock(
        return_value=[
            {
                "id": 7,
                "title": "标题",
                "tags": "go,redis",
                "status": 1,
                "views": 3,
                "user_id": 1,
                "sub_category_id": 2,
                "create_at": "2026-01-01T00:00:00",
                "update_at": "2026-01-02T00:00:00",
            }
        ]
    )

    await service.sync_changes(
        [{"resource": "articles", "change_type": "update", "ids": [7]}]
    )

    executed = [call.args[0] for call in neo4j_client.run_write_query.await_args_list]
    assert task.Scripts.NEO4J_PRUNE_ARTICLE_SUB_CATEGORY_CYPHER in executed
    assert task.Scripts.NEO4J_PRUNE_ARTICLE_AUTHOR_CYPHER in executed
    assert task.Scripts.NEO4J_PRUNE_ARTICLE_TAG_CYPHER in executed
    # 收敛必须先于写入，否则同一轮里会短暂出现新旧两条关系
    assert executed.index(
        task.Scripts.NEO4J_PRUNE_ARTICLE_SUB_CATEGORY_CYPHER
    ) < executed.index(task.Scripts.NEO4J_MERGE_ARTICLE_TO_SUB_CATEGORY_CYPHER)


# 精确同步改子分类的父分类时先删旧的从属关系
@pytest.mark.anyio
async def test_sync_changes_prunes_stale_sub_category_relation() -> None:
    service, neo4j_client, spring_client = _build_sync_service()
    spring_client.get_sub_categories_by_ids = AsyncMock(
        return_value=[{"id": 19, "name": "sql", "category_id": 2}]
    )

    await service.sync_changes(
        [{"resource": "sub_category", "change_type": "update", "ids": [19]}]
    )

    executed = [call.args[0] for call in neo4j_client.run_write_query.await_args_list]
    assert executed.index(
        task.Scripts.NEO4J_PRUNE_SUB_CATEGORY_CATEGORY_CYPHER
    ) < executed.index(task.Scripts.NEO4J_MERGE_SUB_CATEGORY_TO_CATEGORY_CYPHER)


# 点赞关系按触发用户与目标文章精确写入
@pytest.mark.anyio
async def test_sync_changes_upserts_like_relation(
    fake_cache_invalidation: CacheInvalidationSpy,
) -> None:
    service, neo4j_client, _ = _build_sync_service()

    await service.sync_changes(
        [
            {
                "resource": "likes",
                "change_type": "insert",
                "ids": [7],
                "trigger_user_id": 1,
                "occurred_at": "2026-01-01T00:00:00",
            }
        ]
    )

    executed = [call.args[0] for call in neo4j_client.run_write_query.await_args_list]
    assert task.Scripts.NEO4J_MERGE_LIKES_CYPHER in executed
    # 点赞属于用户行为变更，按触发用户精确失效个性化信号
    fake_cache_invalidation.users.assert_awaited_once_with([1])
    fake_cache_invalidation.full.assert_not_awaited()


# 取消点赞按两端主键精确删除关系
@pytest.mark.anyio
async def test_sync_changes_deletes_like_relation(
    fake_cache_invalidation: CacheInvalidationSpy,
) -> None:
    service, neo4j_client, _ = _build_sync_service()

    await service.sync_changes(
        [
            {
                "resource": "likes",
                "change_type": "delete",
                "ids": [7],
                "trigger_user_id": 1,
            }
        ]
    )

    delete_calls = [
        call
        for call in neo4j_client.run_write_query.await_args_list
        if call.args
        and call.args[0] == task.Scripts.NEO4J_DELETE_LIKES_RELATIONS_CYPHER
    ]
    assert delete_calls
    assert delete_calls[0].args[1]["rows"][0]["userId"] == 1
    assert delete_calls[0].args[1]["rows"][0]["articleId"] == 7
    fake_cache_invalidation.users.assert_awaited_once_with([1])


# 评论删除按评论主键精确删除关系
@pytest.mark.anyio
async def test_sync_changes_deletes_comment_relation_by_id() -> None:
    service, neo4j_client, _ = _build_sync_service()

    await service.sync_changes(
        [{"resource": "comments", "change_type": "delete", "ids": [99]}]
    )

    delete_calls = [
        call
        for call in neo4j_client.run_write_query.await_args_list
        if call.args
        and call.args[0] == task.Scripts.NEO4J_DELETE_COMMENTED_ON_BY_IDS_CYPHER
    ]
    assert delete_calls
    assert delete_calls[0].args[1]["commentIds"] == [99]


# 未知资源被跳过且不抛异常
@pytest.mark.anyio
async def test_sync_changes_skips_unknown_resource() -> None:
    service, neo4j_client, _ = _build_sync_service()

    result = await service.sync_changes(
        [{"resource": "unknown", "change_type": "insert", "ids": [1]}]
    )

    assert result == {}
    executed = [call.args[0] for call in neo4j_client.run_write_query.await_args_list]
    assert task.Scripts.NEO4J_DELETE_ARTICLES_BY_IDS_CYPHER not in executed


# 手动精确同步通过 Redis 分布式锁串行执行并释放锁
@pytest.mark.anyio
async def test_sync_neo4j_changes_acquires_and_releases_redis_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    service = Mock(sync_changes=AsyncMock(return_value={"articles": 1}))
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    monkeypatch.setattr(task, "get_knowledge_graph_sync_service", lambda: service)

    events = [{"resource": "articles", "change_type": "delete", "ids": [1]}]
    await task.sync_neo4j_changes_async(events)

    service.sync_changes.assert_awaited_once_with(events)
    redis_client.try_lock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, RedisKeys.LOCK_TASK_NEO4J_SYNC_EXPIRE
    )
    redis_client.unlock.assert_awaited_once_with(
        RedisKeys.LOCK_TASK_NEO4J_SYNC, "lock-value"
    )


# 连续触发的手动精确同步等待 Redis 分布式锁，前一个未完成时后一个等待
@pytest.mark.anyio
async def test_sync_neo4j_changes_waits_for_previous_task(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class StatefulLockRedis:
        """模拟分布式锁持有状态，锁释放后后一个任务才能获取"""

        def __init__(self) -> None:
            self.locked: bool = False

        async def try_lock(self, key: str, expire: int) -> str | None:
            if self.locked:
                return None
            self.locked = True
            return "lock-value"

        async def unlock(self, key: str, value: str) -> bool:
            self.locked = False
            return True

    order: list[int] = []
    first_started = asyncio.Event()
    release_first = asyncio.Event()

    async def fake_changes(events: list[dict[str, Any]]) -> None:
        target = events[0]["ids"][0]
        order.append(target)
        if target == 1:
            first_started.set()
            await release_first.wait()

    monkeypatch.setattr(task, "_sync_neo4j_changes", fake_changes)
    redis_client = StatefulLockRedis()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    first = asyncio.create_task(
        task.sync_neo4j_changes_async(
            [{"resource": "category", "change_type": "delete", "ids": [1]}]
        )
    )
    await first_started.wait()
    second = asyncio.create_task(
        task.sync_neo4j_changes_async(
            [{"resource": "category", "change_type": "delete", "ids": [2]}]
        )
    )
    await asyncio.sleep(0)
    assert order == [1]

    release_first.set()
    await asyncio.wait_for(asyncio.gather(first, second), timeout=2)
    assert order == [1, 2]


# 删除分类时同步删除级联子分类节点
@pytest.mark.anyio
async def test_sync_category_delete_removes_sub_categories() -> None:
    service, neo4j_client, _ = _build_sync_service()

    await service.sync_changes(
        [{"resource": "category", "change_type": "delete", "ids": [19, 24]}]
    )

    executed = [call.args[0] for call in neo4j_client.run_write_query.await_args_list]
    assert task.Scripts.NEO4J_DELETE_CATEGORIES_BY_IDS_CYPHER in executed
    assert task.Scripts.NEO4J_DELETE_SUB_CATEGORIES_BY_CATEGORY_IDS_CYPHER in executed
    sub_calls = [
        call
        for call in neo4j_client.run_write_query.await_args_list
        if call.args[0]
        == task.Scripts.NEO4J_DELETE_SUB_CATEGORIES_BY_CATEGORY_IDS_CYPHER
    ]
    assert sub_calls[0].args[1] == {"categoryIds": [19, 24]}


# 图谱删除墓碑必须写在当前服务的 Redis DB，且写文章前优先过滤墓碑
@pytest.mark.anyio
async def test_neo4j_delete_tombstone_helpers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    redis_client = FakeRedisClient()
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.mark_tombstoned_article_ids([12])
    redis_client.set.assert_awaited_once_with(
        RedisKeys.article_deleted(12), "1", ex=RedisKeys.ARTICLE_DELETED_TTL_SECONDS
    )

    redis_client.exists = AsyncMock(side_effect=[1, 0])
    active, deleted = await task.filter_tombstoned_article_ids([12, 13])
    assert active == [13]
    assert deleted == [12]


@pytest.mark.anyio
async def test_neo4j_tombstone_helpers_use_batch_mget_and_set_many_when_supported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """客户端支持批量接口时墓碑写入走 set_many 与 MGet，不做循环逐键 set/exists"""
    redis_client = FakeRedisClient()
    redis_client.set_many = AsyncMock(return_value=True)
    redis_client.get_many = AsyncMock(return_value={RedisKeys.article_deleted(12): "1"})
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)

    await task.mark_tombstoned_article_ids([12, 13])
    redis_client.set_many.assert_awaited_once_with(
        {
            RedisKeys.article_deleted(12): "1",
            RedisKeys.article_deleted(13): "1",
        },
        ex=RedisKeys.ARTICLE_DELETED_TTL_SECONDS,
    )
    redis_client.set.assert_not_awaited()

    active, deleted = await task.filter_tombstoned_article_ids([12, 13, 14])
    assert active == [13, 14]
    assert deleted == [12]
    redis_client.get_many.assert_awaited_once_with(
        [
            RedisKeys.article_deleted(12),
            RedisKeys.article_deleted(13),
            RedisKeys.article_deleted(14),
        ]
    )
    redis_client.exists.assert_not_awaited()


@pytest.mark.anyio
async def test_neo4j_sync_changes_lock_wait_timeout_raises_and_unlocks_not_called(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MQ Neo4j 精确同步抢锁超时抛 DistributedLockTimeoutError，不执行同步也不误解锁"""
    monkeypatch.setattr(Defaults, "LOCK_SYNC_EVENT_WAIT_SECONDS", 0.03)
    redis_client = FakeRedisClient(None)
    monkeypatch.setattr(task, "get_redis_client", lambda: redis_client)
    inner_sync = AsyncMock()
    monkeypatch.setattr(task, "_sync_neo4j_changes", inner_sync)

    with pytest.raises(DistributedLockTimeoutError):
        await task.sync_neo4j_changes_async(
            [{"resource": "articles", "change_type": "update", "ids": [1]}]
        )

    inner_sync.assert_not_awaited()
    redis_client.unlock.assert_not_awaited()


@pytest.mark.anyio
async def test_neo4j_write_failure_raises_without_counting_success() -> None:
    """run_write_query 失败向上抛出，_batch_write 不返回成功计数且 MQ 精确同步向上抛错供重投"""
    neo4j_client = Mock()
    neo4j_client.run_write_query = AsyncMock(
        side_effect=RuntimeError("neo4j write failed")
    )
    service = task.KnowledgeGraphSyncService(neo4j_client, Mock())

    with pytest.raises(RuntimeError, match="neo4j write failed"):
        await service._batch_write(
            [{"articleId": 1}], "CYPHER", "label", batch_size=500
        )

    neo4j_client.run_write_query.assert_awaited_once()
