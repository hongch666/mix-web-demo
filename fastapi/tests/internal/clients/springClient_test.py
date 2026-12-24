from unittest.mock import AsyncMock
from typing import Any

import pytest

from app.internal.clients import springClient as module


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    call = AsyncMock(return_value={"code": 200, "data": {}})
    monkeypatch.setattr(module, "call_remote_service", call)
    return call


@pytest.fixture
def client() -> module.SpringClient:
    return module.SpringClient()


# 同步数仓数据按服务名与分页参数发起 GET 并解包 data 字段
@pytest.mark.anyio
async def test_sync_warehouse_data_forwards_paging_and_unwraps_data(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": {"list": [{"id": 1}]}}

    result = await client.sync_warehouse_data("articles", "2026-01-01", page=2, size=50)

    assert result == {"list": [{"id": 1}]}
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/warehouse/internal/sync/articles",
        method="GET",
        params={"updatedAfter": "2026-01-01", "page": 2, "size": 50},
    )


# 响应缺少 data 字段时同步数仓数据返回空字典
@pytest.mark.anyio
async def test_sync_warehouse_data_returns_empty_dict_when_data_missing(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200}

    assert await client.sync_warehouse_data("articles", "2026-01-01") == {}


# 批量方法传入空 ID 列表时直接返回空列表或空字典且不发远程调用
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "expected"),
    [
        ("get_articles_by_ids", []),
        ("get_users_by_ids", []),
        ("get_categories_by_ids", []),
        ("get_sub_categories_by_ids", []),
        ("get_comments_by_ids", []),
    ],
)
async def test_batch_methods_skip_remote_call_for_empty_ids(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    expected: Any,
) -> None:
    assert await getattr(client, method_name)([]) == expected
    remote.assert_not_awaited()


# 按 ID 批量取文章用 POST 提交 ids，缺少 data 时返回空列表
@pytest.mark.anyio
async def test_get_articles_by_ids_posts_ids_and_defaults_to_empty_list(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200}

    assert await client.get_articles_by_ids([1, 2]) == []

    remote.assert_awaited_once_with(
        service_name="spring",
        path="/articles/internal/batch",
        method="POST",
        json={"ids": [1, 2]},
    )


# 按子分类取分类引用时缺少 data 返回 None 且路径含子分类 ID
@pytest.mark.anyio
async def test_get_category_reference_returns_none_when_data_missing(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200}

    assert await client.get_category_reference_by_sub_category_id(9) is None
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/category/internal/reference/sub/9",
        method="GET",
    )


# 已发布文章把 Spring 分页 total 转整型并把 list 重命名为 records
@pytest.mark.anyio
async def test_get_published_articles_normalizes_spring_page_vo(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": {"total": "7", "list": [{"id": 1}]}}

    result = await client.get_published_articles(page=2, size=20, timeout=8)

    assert result == {"total": 7, "records": [{"id": 1}]}
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/articles/internal/list",
        method="GET",
        params={"page": 2, "size": 20},
        timeout=8,
    )


# 分页响应缺少 total 且使用 records 字段时补零并保留记录
@pytest.mark.anyio
async def test_get_published_articles_falls_back_to_records_field(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": {"records": [{"id": 2}]}}

    assert await client.get_published_articles() == {
        "total": 0,
        "records": [{"id": 2}],
    }


# 总量类统计接口在缺少 data 时默认返回整数 0
@pytest.mark.anyio
@pytest.mark.parametrize(
    "method_name",
    ["get_total_views", "get_total_articles", "get_active_authors"],
)
async def test_count_statistics_default_to_zero_when_data_missing(
    remote: AsyncMock, client: module.SpringClient, method_name: str
) -> None:
    remote.return_value = {"code": 200}

    assert await getattr(client, method_name)() == 0


# 均值类统计接口在缺少 data 时默认返回浮点 0.0
@pytest.mark.anyio
@pytest.mark.parametrize(
    "method_name",
    ["get_average_views", "get_average_likes", "get_average_collects"],
)
async def test_average_statistics_default_to_zero_float_when_data_missing(
    remote: AsyncMock, client: module.SpringClient, method_name: str
) -> None:
    remote.return_value = {"code": 200}

    assert await getattr(client, method_name)() == 0.0


# 月度点赞趋势缺少 data 时返回 total 0 与空列表结构
@pytest.mark.anyio
async def test_get_monthly_like_trend_returns_default_structure_when_missing(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200}

    assert await client.get_monthly_like_trend(7) == {"total": 0, "daily_trends": []}
    assert (
        remote.await_args.kwargs["path"] == "/likes/internal/statistics/monthly-trend/7"
    )


# 用户文章统计一次读取 total 与总阅读量并转为整数
@pytest.mark.anyio
async def test_get_user_article_stats_reads_total_and_views(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": {"total": "5", "total_views": "12"}}

    assert await client.get_user_article_stats(7) == {"total": 5, "total_views": 12}
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/articles/internal/statistics/user/7",
        method="GET",
    )


# 用户文章统计缺少 data 时两项均归零
@pytest.mark.anyio
async def test_get_user_article_stats_defaults_to_zero_when_missing(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200}

    assert await client.get_user_article_stats(7) == {"total": 0, "total_views": 0}


# 用户维度互动统计统一走内部统计接口并兼容缺少 data
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "path"),
    [
        ("get_user_total_likes", "/likes/internal/statistics/user/7"),
        ("get_user_received_likes", "/likes/internal/statistics/author/7"),
        ("get_user_total_collects", "/collects/internal/statistics/user/7"),
        ("get_user_received_collects", "/collects/internal/statistics/author/7"),
        ("get_user_total_comments", "/comments/internal/statistics/user/7"),
        ("get_user_total_followers", "/focus/internal/statistics/follower/7"),
    ],
)
async def test_user_total_statistics_read_internal_path(
    remote: AsyncMock, client: module.SpringClient, method_name: str, path: str
) -> None:
    remote.return_value = {"code": 200, "data": "9"}

    assert await getattr(client, method_name)(7) == 9
    assert remote.await_args.kwargs["path"] == path

    remote.return_value = {"code": 200}
    assert await getattr(client, method_name)(7) == 0


# 删除文章 AI 评论以 POST 调用并返回 None
@pytest.mark.anyio
async def test_delete_ai_comments_posts_and_returns_none(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200}

    assert await client.delete_ai_comments_by_article_id(3) is None
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/comments/internal/statistics/delete-ai/3",
        method="POST",
    )


# 替换文章 AI 评论以 POST 调用新路径并透传评论列表
@pytest.mark.anyio
async def test_replace_ai_comments_posts_to_new_path(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    comments = [{"user_id": 1001, "content": "评论"}]

    assert await client.replace_ai_comments(3, comments) is None
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/comments/internal/ai/replace/3",
        method="POST",
        json={"comments": comments},
    )


# 图谱同步文章转发 updated_after 水位与 timeout 并解包 data
@pytest.mark.anyio
async def test_get_neo4j_sync_articles_forwards_watermark_and_timeout(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": [{"id": 1}]}

    result = await client.get_neo4j_sync_articles("2026-01-01", timeout=20)

    assert result == [{"id": 1}]
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/articles/internal/neo4j-sync",
        method="GET",
        params={"updated_after": "2026-01-01"},
        timeout=20,
    )


# 图谱同步用户未传水位时 params 与 timeout 均为 None
@pytest.mark.anyio
async def test_get_neo4j_sync_users_omits_params_without_watermark(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": []}

    assert await client.get_neo4j_sync_users() == []
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/users/internal/neo4j-sync",
        method="GET",
        params=None,
        timeout=None,
    )


# 取表列表仅在传入表名时携带 params 过滤，否则为 None
@pytest.mark.anyio
async def test_get_tables_passes_table_filter_only_when_provided(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": [{"name": "user"}]}

    assert await client.get_tables("user") == [{"name": "user"}]
    assert remote.await_args.kwargs["params"] == {"table": "user"}

    remote.reset_mock()
    remote.return_value = {"code": 200, "data": []}

    assert await client.get_tables() == []
    assert remote.await_args.kwargs["params"] is None


# 执行 SQL 用 POST 提交 query 并在缺省时补空 params
@pytest.mark.anyio
async def test_execute_query_posts_query_and_defaults_params(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": {"rows": 2}}

    assert await client.execute_query("SELECT 1") == {"rows": 2}
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/sql-tools/internal/query",
        method="POST",
        json={"query": "SELECT 1", "params": {}},
    )


# 创建评论用 POST 提交评论体并解包 data
@pytest.mark.anyio
async def test_create_comment_posts_body_and_unwraps_data(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": {"id": 5}}

    assert await client.create_comment({"articleId": 1, "content": "hi"}) == {"id": 5}
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/comments/internal/create",
        method="POST",
        json={"articleId": 1, "content": "hi"},
    )


# 远程调用抛异常时原样向上抛出给调用方
@pytest.mark.anyio
async def test_downstream_failure_propagates_to_caller(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.side_effect = RuntimeError("downstream boom")

    with pytest.raises(RuntimeError, match="downstream boom"):
        await client.get_total_views()


# 工厂函数返回经 lru_cache 缓存的同一 SpringClient 实例
def test_factory_returns_lru_cached_singleton() -> None:
    module.get_spring_client.cache_clear()
    try:
        assert module.get_spring_client() is module.get_spring_client()
        assert isinstance(module.get_spring_client(), module.SpringClient)
    finally:
        module.get_spring_client.cache_clear()


# 批量查询用户、分类与子分类非空 ID 时按各自契约 POST 并解包 data
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "path"),
    [
        ("get_users_by_ids", "/users/internal/batch"),
        ("get_categories_by_ids", "/category/internal/batch"),
        ("get_sub_categories_by_ids", "/category/internal/sub/batch"),
        ("get_comments_by_ids", "/comments/internal/batch"),
        ("get_articles_by_ids", "/articles/internal/batch"),
    ],
)
async def test_batch_by_ids_posts_ids_and_unwraps_list_data(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    path: str,
) -> None:
    remote.return_value = {"code": 200, "data": [{"id": 4}]}
    assert await getattr(client, method_name)([4, 5]) == [{"id": 4}]
    remote.assert_awaited_once_with(
        service_name="spring",
        path=path,
        method="POST",
        json={"ids": [4, 5]},
    )

    remote.reset_mock()
    remote.return_value = {"code": 200}
    assert await getattr(client, method_name)([4]) == []
    remote.assert_awaited_once_with(
        service_name="spring",
        path=path,
        method="POST",
        json={"ids": [4]},
    )


# 按 ID 批量查询评论空列表早退且非空列表解包 data
@pytest.mark.anyio
async def test_get_comments_by_ids_non_empty_posts_to_batch_path(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": [{"comment_id": 8}]}

    assert await client.get_comments_by_ids([8]) == [{"comment_id": 8}]
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/comments/internal/batch",
        method="POST",
        json={"ids": [8]},
    )


# AI 用户列表兼容 data 为空、list 为空与正常列表三种响应形态
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"data": {"list": [{"id": 1, "name": "Bot"}]}}, [{"id": 1, "name": "Bot"}]),
        ({"data": {}}, []),
        ({"data": None}, []),
        ({}, []),
    ],
)
async def test_get_ai_users_normalizes_various_data_shapes(
    remote: AsyncMock,
    client: module.SpringClient,
    response: dict[str, Any],
    expected: list[dict[str, Any]],
) -> None:
    remote.return_value = response

    assert await client.get_ai_users() == expected
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/users/internal/ai",
        method="GET",
    )


# 创建 AI 用户以 POST 透传资料字典并返回 data
@pytest.mark.anyio
async def test_create_ai_user_posts_profile_and_returns_data(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    profile = {"name": "Bot", "email": "bot@example.com"}
    remote.return_value = {"code": 200, "data": {"id": 21, **profile}}

    result = await client.create_ai_user(profile)

    assert result == {"id": 21, **profile}
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/users/internal/ai",
        method="POST",
        json=profile,
    )


# 更新 AI 用户以 PUT 调用带用户 ID 的内部路径且不返回值
@pytest.mark.anyio
async def test_update_ai_user_puts_profile_to_user_path(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    profile = {"signature": "新签名"}

    assert await client.update_ai_user(12, profile) is None
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/users/internal/ai/12",
        method="PUT",
        json=profile,
    )


# 管理员判断把下游 data 归一化为布尔值并在缺失时返回 False
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"data": True}, True),
        ({"data": False}, False),
        ({"data": 1}, True),
        ({"data": 0}, False),
        ({"data": None}, False),
        ({}, False),
    ],
)
async def test_is_admin_user_coerces_data_to_bool(
    remote: AsyncMock,
    client: module.SpringClient,
    response: dict[str, Any],
    expected: bool,
) -> None:
    remote.return_value = response

    assert await client.is_admin_user(31) is expected
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/users/internal/is-admin/31",
        method="GET",
    )


# 全量分类与带子分类的父分类接口均走 GET 并兼容缺失 data
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "path"),
    [
        ("get_all_categories", "/category/internal/all"),
        (
            "get_subcategories_with_parent",
            "/category/internal/sub/with-parent",
        ),
    ],
)
async def test_category_listing_methods_read_get_data(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    path: str,
) -> None:
    remote.return_value = {"code": 200, "data": [{"id": 3}]}
    assert await getattr(client, method_name)() == [{"id": 3}]
    remote.assert_awaited_once_with(service_name="spring", path=path, method="GET")

    remote.reset_mock()
    remote.return_value = {"code": 200}
    assert await getattr(client, method_name)() == []
    remote.assert_awaited_once_with(service_name="spring", path=path, method="GET")


# 分类参考查询存在 data 时原样返回字典
@pytest.mark.anyio
async def test_get_category_reference_returns_data_dict(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    reference = {"text": "权威参考", "sub_category_id": 4}
    remote.return_value = {"code": 200, "data": reference}

    assert await client.get_category_reference_by_sub_category_id(4) == reference
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/category/internal/reference/sub/4",
        method="GET",
    )


# 已发布文章分页在 data 为空、total 为空或 list 为空时归一化默认值
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"data": None}, {"total": 0, "records": []}),
        ({}, {"total": 0, "records": []}),
        (
            {"data": {"total": None, "list": [], "records": []}},
            {"total": 0, "records": []},
        ),
        (
            {"data": {"total": "3", "list": [], "records": [{"id": 2}]}},
            {"total": 3, "records": [{"id": 2}]},
        ),
        (
            {"data": {"total": "3", "list": [{"id": 1}], "records": [{"id": 2}]}},
            {"total": 3, "records": [{"id": 1}]},
        ),
    ],
)
async def test_get_published_articles_normalizes_empty_and_fallback_fields(
    remote: AsyncMock,
    client: module.SpringClient,
    response: dict[str, Any],
    expected: dict[str, Any],
) -> None:
    remote.return_value = response

    assert await client.get_published_articles() == expected


# 总量与均值统计接口非零返回值与对应内部统计路径正确
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "path", "data", "expected"),
    [
        (
            "get_total_views",
            "/articles/internal/statistics/total-views",
            123,
            123,
        ),
        ("get_total_articles", "/articles/internal/statistics/total", 45, 45),
        (
            "get_active_authors",
            "/articles/internal/statistics/active-authors",
            8,
            8,
        ),
        (
            "get_average_views",
            "/articles/internal/statistics/average-views",
            12.5,
            12.5,
        ),
        ("get_total_likes", "/likes/internal/statistics/total", 66, 66),
        ("get_average_likes", "/likes/internal/statistics/average", 2.5, 2.5),
        ("get_total_collects", "/collects/internal/statistics/total", 19, 19),
        (
            "get_average_collects",
            "/collects/internal/statistics/average",
            1.5,
            1.5,
        ),
    ],
)
async def test_statistics_values_and_internal_paths_match(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    path: str,
    data: Any,
    expected: Any,
) -> None:
    remote.return_value = {"code": 200, "data": data}

    assert await getattr(client, method_name)() == expected
    remote.assert_awaited_once_with(service_name="spring", path=path, method="GET")


# 点赞总数与 AI 评论数在缺少 data 时同样回落为零
@pytest.mark.anyio
@pytest.mark.parametrize("method_name", ["get_total_likes", "get_total_collects"])
async def test_additional_count_statistics_default_to_zero(
    remote: AsyncMock, client: module.SpringClient, method_name: str
) -> None:
    remote.return_value = {"code": 200}
    assert await getattr(client, method_name)() == 0


# 列表型统计接口按各自 GET 路径读取数据并在缺失时返回空列表
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "path"),
    [
        (
            "get_articles_for_excel_export",
            "/articles/internal/statistics/excel-export",
        ),
        ("get_top10_articles", "/articles/internal/statistics/top10"),
        (
            "get_category_article_count",
            "/articles/internal/statistics/category-count",
        ),
        (
            "get_monthly_publish_count",
            "/articles/internal/statistics/monthly-publish-count",
        ),
    ],
)
async def test_list_statistics_methods_read_paths_and_default_empty(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    path: str,
) -> None:
    remote.return_value = {"code": 200, "data": [{"name": "x", "count": 2}]}
    assert await getattr(client, method_name)() == [{"name": "x", "count": 2}]
    remote.assert_awaited_once_with(service_name="spring", path=path, method="GET")

    remote.reset_mock()
    remote.return_value = {"code": 200}
    assert await getattr(client, method_name)() == []


# 点赞、收藏、评论三类月度趋势共用默认结构并支持返回真实趋势
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "path"),
    [
        (
            "get_monthly_like_trend",
            "/likes/internal/statistics/monthly-trend/7",
        ),
        (
            "get_monthly_collect_trend",
            "/collects/internal/statistics/monthly-trend/7",
        ),
        (
            "get_monthly_comment_trend",
            "/comments/internal/statistics/monthly-trend/7",
        ),
    ],
)
async def test_monthly_trends_default_and_populated_payloads(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    path: str,
) -> None:
    trend = {"total": 5, "daily_trends": [{"day": 1, "count": 5}]}
    remote.return_value = {"code": 200, "data": trend}
    assert await getattr(client, method_name)(7) == trend
    remote.assert_awaited_once_with(service_name="spring", path=path, method="GET")

    remote.reset_mock()
    remote.return_value = {"code": 200}
    assert await getattr(client, method_name)(7) == {
        "total": 0,
        "daily_trends": [],
    }


# 时间段新增粉丝数透传起止日期参数并在缺失 data 时返回 0
@pytest.mark.anyio
async def test_get_followers_in_period_forwards_dates_and_defaults_zero(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": 14}

    assert await client.get_followers_in_period(7, "2026-01-01", "2026-01-31") == 14
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/focus/internal/statistics/followers-in-period/7",
        method="GET",
        params={"start_date": "2026-01-01", "end_date": "2026-01-31"},
    )

    remote.return_value = {"code": 200}
    assert await client.get_followers_in_period(7, "2026-01-01", "2026-01-31") == 0


# 作者关注统计透传 as_of 参数并原样返回 data 字典
@pytest.mark.anyio
async def test_get_author_follow_statistics_forwards_as_of_param(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    payload = {"total": 30, "weeks": [1, 2, 3, 4]}
    remote.return_value = {"code": 200, "data": payload}

    assert await client.get_author_follow_statistics(7, "2026-02-01") == payload
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/focus/internal/statistics/author-follows/7",
        method="GET",
        params={"as_of": "2026-02-01"},
    )


# 文章 AI 评论数查询走评论统计路径并兼容缺省 data
@pytest.mark.anyio
async def test_get_ai_comments_num_by_article_id_reads_ai_count_path(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": 6}

    assert await client.get_ai_comments_num_by_article_id(15) == 6
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/comments/internal/statistics/ai-count/15",
        method="GET",
    )

    remote.return_value = {"code": 200}
    assert await client.get_ai_comments_num_by_article_id(15) == 0


# 其余六类图谱同步接口在有、无水位参数时分别传递 params 与 None
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "path"),
    [
        ("get_neo4j_sync_categories", "/category/internal/neo4j-sync"),
        (
            "get_neo4j_sync_sub_categories",
            "/category/internal/sub/neo4j-sync",
        ),
        ("get_neo4j_sync_likes", "/likes/internal/neo4j-sync"),
        ("get_neo4j_sync_collects", "/collects/internal/neo4j-sync"),
        ("get_neo4j_sync_comments", "/comments/internal/neo4j-sync"),
        ("get_neo4j_sync_focus", "/focus/internal/neo4j-sync"),
    ],
)
async def test_remaining_neo4j_sync_methods_forward_optional_watermark(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    path: str,
) -> None:
    remote.return_value = {"code": 200, "data": [{"id": 1}]}
    assert await getattr(client, method_name)("2026-03-01", timeout=15) == [{"id": 1}]
    remote.assert_awaited_once_with(
        service_name="spring",
        path=path,
        method="GET",
        params={"updated_after": "2026-03-01"},
        timeout=15,
    )

    remote.reset_mock()
    remote.return_value = {"code": 200}
    assert await getattr(client, method_name)() == []
    remote.assert_awaited_once_with(
        service_name="spring",
        path=path,
        method="GET",
        params=None,
        timeout=None,
    )


# 执行 SQL 传入显式参数时原样转发且空响应 data 回落为空字典
@pytest.mark.anyio
async def test_execute_query_forwards_explicit_params_and_handles_missing_data(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200, "data": {"rows": []}}
    params = {"user_id": 42}

    assert await client.execute_query("SELECT * FROM t WHERE id=:user_id", params) == {
        "rows": []
    }
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/sql-tools/internal/query",
        method="POST",
        json={"query": "SELECT * FROM t WHERE id=:user_id", "params": params},
    )

    remote.return_value = {"code": 200}
    assert await client.execute_query("SELECT 1") == {}


# 创建评论在缺少 data 字段时返回空字典
@pytest.mark.anyio
async def test_create_comment_defaults_to_empty_dict_when_data_missing(
    remote: AsyncMock, client: module.SpringClient
) -> None:
    remote.return_value = {"code": 200}
    assert await client.create_comment({"content": "x"}) == {}


# 各类型下游接口遇到远程异常均原样向上传播不吞错
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("method_name", "args"),
    [
        ("get_ai_users", ()),
        ("create_ai_user", ({"name": "Bot"},)),
        ("update_ai_user", (7, {"signature": "s"})),
        ("is_admin_user", (7,)),
        ("get_author_follow_statistics", (7, "2026-02-01")),
        ("get_ai_comments_num_by_article_id", (3,)),
        ("get_comments_by_ids", ([1],)),
        ("execute_query", ("SELECT 1",)),
    ],
)
async def test_untested_endpoints_propagate_downstream_errors(
    remote: AsyncMock,
    client: module.SpringClient,
    method_name: str,
    args: tuple[Any, ...],
) -> None:
    remote.side_effect = RuntimeError("spring service unavailable")

    with pytest.raises(RuntimeError, match="spring service unavailable"):
        await getattr(client, method_name)(*args)
    remote.assert_awaited_once()
