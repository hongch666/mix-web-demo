import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import grpc
import pytest

from app.core.base import Logger
from app.core.client import (
    GrpcChannelPool,
    GrpcClientSettings,
    GrpcInternalClient,
    pb_to_value,
)
from app.core.errors import BusinessException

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


_SPRING_GRPC_CASES: list[dict[str, Any]] = [
    {
        "method": "sync_warehouse_data",
        "args": ("articles", "2024-01-01", 2, 50),
        "rpc": "/spring.warehouse.WarehouseInternalService/SyncWarehouse",
        "idempotent": True,
        "data": {"list": [1]},
        "expect": {"list": [1]},
        "params": {
            "resource": "articles",
            "updated_after": "2024-01-01",
            "page": 2,
            "size": 50,
        },
    },
    {
        "method": "get_articles_by_ids",
        "args": ([1, 2],),
        "rpc": "/spring.article.ArticleInternalService/GetArticlesByIds",
        "idempotent": True,
        "data": [{"id": 1}],
        "expect": [{"id": 1}],
        "body": {"ids": [1, 2]},
    },
    {
        "method": "get_users_by_ids",
        "args": ([7],),
        "rpc": "/spring.user.UserInternalService/GetUsersByIds",
        "idempotent": True,
        "data": [{"id": 7}],
        "expect": [{"id": 7}],
        "body": {"ids": [7]},
    },
    {
        "method": "get_ai_users",
        "args": (),
        "rpc": "/spring.user.UserInternalService/GetAllAiUsers",
        "idempotent": True,
        "data": {"list": [{"id": 5}]},
        "expect": [{"id": 5}],
    },
    {
        "method": "create_ai_user",
        "args": ({"name": "ai"},),
        "rpc": "/spring.user.UserInternalService/CreateAiUser",
        "idempotent": False,
        "data": {"id": 10},
        "expect": {"id": 10},
        "body": {"name": "ai"},
    },
    {
        "method": "update_ai_user",
        "args": (9, {"name": "x"}),
        "rpc": "/spring.user.UserInternalService/UpdateAiUser",
        "idempotent": False,
        "data": None,
        "expect": None,
        "params": {"id": 9},
        "body": {"name": "x"},
    },
    {
        "method": "replace_ai_comments",
        "args": (3, [{"content": "c"}]),
        "rpc": "/spring.comment.CommentInternalService/ReplaceAiComments",
        "idempotent": False,
        "data": None,
        "expect": None,
        "params": {"article_id": 3},
        "body": {"comments": [{"content": "c"}]},
    },
    {
        "method": "is_admin_user",
        "args": (4,),
        "rpc": "/spring.user.UserInternalService/IsAdminUser",
        "idempotent": True,
        "data": True,
        "expect": True,
        "params": {"id": 4},
    },
    {
        "method": "get_categories_by_ids",
        "args": ([2],),
        "rpc": "/spring.category.CategoryInternalService/GetCategoriesByIds",
        "idempotent": True,
        "data": [{"id": 2}],
        "expect": [{"id": 2}],
        "body": {"ids": [2]},
    },
    {
        "method": "get_sub_categories_by_ids",
        "args": ([3],),
        "rpc": "/spring.category.CategoryInternalService/GetSubCategoriesByIds",
        "idempotent": True,
        "data": [{"id": 3}],
        "expect": [{"id": 3}],
        "body": {"ids": [3]},
    },
    {
        "method": "get_all_categories",
        "args": (),
        "rpc": "/spring.category.CategoryInternalService/GetAllCategories",
        "idempotent": True,
        "data": [{"id": 1}],
        "expect": [{"id": 1}],
    },
    {
        "method": "get_subcategories_with_parent",
        "args": (),
        "rpc": "/spring.category.CategoryInternalService/GetSubCategoriesWithParent",
        "idempotent": True,
        "data": [{"id": 1}],
        "expect": [{"id": 1}],
    },
    {
        "method": "get_category_reference_by_sub_category_id",
        "args": (6,),
        "rpc": "/spring.category.CategoryInternalService/GetCategoryReferenceBySubCategoryId",
        "idempotent": True,
        "data": {"ref": "t"},
        "expect": {"ref": "t"},
        "params": {"sub_category_id": 6},
    },
    {
        "method": "get_published_articles",
        "args": (2, 20, 45),
        "rpc": "/spring.article.ArticleInternalService/GetPublishedArticles",
        "idempotent": True,
        "data": {"total": 30, "list": [{"id": 1}]},
        "expect": {"total": 30, "records": [{"id": 1}]},
        "params": {"page": 2, "size": 20},
        "timeout": 45,
    },
    {
        "method": "get_total_views",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetTotalViews",
        "idempotent": True,
        "data": 123,
        "expect": 123,
    },
    {
        "method": "get_total_articles",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetTotalArticles",
        "idempotent": True,
        "data": 55,
        "expect": 55,
    },
    {
        "method": "get_active_authors",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetActiveAuthors",
        "idempotent": True,
        "data": 9,
        "expect": 9,
    },
    {
        "method": "get_average_views",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetAverageViews",
        "idempotent": True,
        "data": 2.5,
        "expect": 2.5,
    },
    {
        "method": "get_articles_for_excel_export",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetArticlesForExcelExport",
        "idempotent": True,
        "data": [{"id": 1}],
        "expect": [{"id": 1}],
    },
    {
        "method": "get_top10_articles",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetTop10Articles",
        "idempotent": True,
        "data": [{"id": 1}],
        "expect": [{"id": 1}],
    },
    {
        "method": "get_category_article_count",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetCategoryArticleCount",
        "idempotent": True,
        "data": [{"category": "a"}],
        "expect": [{"category": "a"}],
    },
    {
        "method": "get_monthly_publish_count",
        "args": (),
        "rpc": "/spring.article.ArticleInternalService/GetMonthlyPublishCount",
        "idempotent": True,
        "data": [{"m": "2024-01"}],
        "expect": [{"m": "2024-01"}],
    },
    {
        "method": "get_total_likes",
        "args": (),
        "rpc": "/spring.like.ArticleLikeInternalService/GetTotalLikes",
        "idempotent": True,
        "data": 88,
        "expect": 88,
    },
    {
        "method": "get_average_likes",
        "args": (),
        "rpc": "/spring.like.ArticleLikeInternalService/GetAverageLikes",
        "idempotent": True,
        "data": 1.5,
        "expect": 1.5,
    },
    {
        "method": "get_monthly_like_trend",
        "args": (8,),
        "rpc": "/spring.like.ArticleLikeInternalService/GetMonthlyLikeTrend",
        "idempotent": True,
        "data": {"total": 2, "daily_trends": [1]},
        "expect": {"total": 2, "daily_trends": [1]},
        "params": {"user_id": 8},
    },
    {
        "method": "get_total_collects",
        "args": (),
        "rpc": "/spring.collect.ArticleCollectInternalService/GetTotalCollects",
        "idempotent": True,
        "data": 66,
        "expect": 66,
    },
    {
        "method": "get_average_collects",
        "args": (),
        "rpc": "/spring.collect.ArticleCollectInternalService/GetAverageCollects",
        "idempotent": True,
        "data": 0.5,
        "expect": 0.5,
    },
    {
        "method": "get_monthly_collect_trend",
        "args": (8,),
        "rpc": "/spring.collect.ArticleCollectInternalService/GetMonthlyCollectTrend",
        "idempotent": True,
        "data": {"total": 4},
        "expect": {"total": 4},
        "params": {"user_id": 8},
    },
    {
        "method": "get_followers_in_period",
        "args": (5, "2024-01-01", "2024-02-01"),
        "rpc": "/spring.focus.FocusInternalService/GetFollowersInPeriod",
        "idempotent": True,
        "data": 12,
        "expect": 12,
        "params": {"user_id": 5, "start_date": "2024-01-01", "end_date": "2024-02-01"},
    },
    {
        "method": "get_author_follow_statistics",
        "args": (5, "2024-02-01"),
        "rpc": "/spring.focus.FocusInternalService/GetAuthorFollowStatistics",
        "idempotent": True,
        "data": {"weeks": []},
        "expect": {"weeks": []},
        "params": {"user_id": 5, "as_of": "2024-02-01"},
    },
    {
        "method": "get_user_article_stats",
        "args": (5,),
        "rpc": "/spring.article.ArticleInternalService/GetUserArticleStats",
        "idempotent": True,
        "data": {"total": 3, "total_views": 99},
        "expect": {"total": 3, "total_views": 99},
        "params": {"user_id": 5},
    },
    {
        "method": "get_user_total_likes",
        "args": (5,),
        "rpc": "/spring.like.ArticleLikeInternalService/GetUserTotalLikes",
        "idempotent": True,
        "data": 7,
        "expect": 7,
        "params": {"user_id": 5},
    },
    {
        "method": "get_user_received_likes",
        "args": (5,),
        "rpc": "/spring.like.ArticleLikeInternalService/GetAuthorReceivedLikes",
        "idempotent": True,
        "data": 8,
        "expect": 8,
        "params": {"user_id": 5},
    },
    {
        "method": "get_user_total_collects",
        "args": (5,),
        "rpc": "/spring.collect.ArticleCollectInternalService/GetUserTotalCollects",
        "idempotent": True,
        "data": 9,
        "expect": 9,
        "params": {"user_id": 5},
    },
    {
        "method": "get_user_received_collects",
        "args": (5,),
        "rpc": "/spring.collect.ArticleCollectInternalService/GetAuthorReceivedCollects",
        "idempotent": True,
        "data": 10,
        "expect": 10,
        "params": {"user_id": 5},
    },
    {
        "method": "get_user_total_comments",
        "args": (5,),
        "rpc": "/spring.comment.CommentInternalService/GetUserTotalComments",
        "idempotent": True,
        "data": 11,
        "expect": 11,
        "params": {"user_id": 5},
    },
    {
        "method": "get_user_total_followers",
        "args": (5,),
        "rpc": "/spring.focus.FocusInternalService/GetUserFollowerCount",
        "idempotent": True,
        "data": 12,
        "expect": 12,
        "params": {"user_id": 5},
    },
    {
        "method": "get_ai_comments_num_by_article_id",
        "args": (44,),
        "rpc": "/spring.comment.CommentInternalService/GetAiCommentCount",
        "idempotent": True,
        "data": 6,
        "expect": 6,
        "params": {"article_id": 44},
    },
    {
        "method": "delete_ai_comments_by_article_id",
        "args": (44,),
        "rpc": "/spring.comment.CommentInternalService/DeleteAiComments",
        "idempotent": False,
        "data": None,
        "expect": None,
        "params": {"article_id": 44},
    },
    {
        "method": "get_monthly_comment_trend",
        "args": (5,),
        "rpc": "/spring.comment.CommentInternalService/GetMonthlyCommentTrend",
        "idempotent": True,
        "data": {"total": 1},
        "expect": {"total": 1},
        "params": {"user_id": 5},
    },
    {
        "method": "create_comment",
        "args": ({"content": "hi"},),
        "rpc": "/spring.comment.CommentInternalService/CreateComment",
        "idempotent": False,
        "data": {"id": 99},
        "expect": {"id": 99},
        "body": {"content": "hi"},
    },
    {
        "method": "get_comments_by_ids",
        "args": ([10],),
        "rpc": "/spring.comment.CommentInternalService/GetCommentsByIds",
        "idempotent": True,
        "data": [{"id": 10}],
        "expect": [{"id": 10}],
        "body": {"ids": [10]},
    },
    {
        "method": "get_neo4j_sync_users",
        "args": ("2024-01-01", 60),
        "rpc": "/spring.user.UserInternalService/GetNeo4jSyncUsers",
        "idempotent": True,
        "data": [{"id": 1}],
        "expect": [{"id": 1}],
        "params": {"updated_after": "2024-01-01"},
        "timeout": 60,
    },
    {
        "method": "get_neo4j_sync_categories",
        "args": (None, None),
        "rpc": "/spring.category.CategoryInternalService/GetNeo4jSyncCategories",
        "idempotent": True,
        "data": [{"id": 2}],
        "expect": [{"id": 2}],
        "timeout": None,
    },
    {
        "method": "get_neo4j_sync_sub_categories",
        "args": ("2024-01-01", 30),
        "rpc": "/spring.category.CategoryInternalService/GetNeo4jSyncSubCategories",
        "idempotent": True,
        "data": [{"id": 3}],
        "expect": [{"id": 3}],
        "params": {"updated_after": "2024-01-01"},
        "timeout": 30,
    },
    {
        "method": "get_neo4j_sync_articles",
        "args": ("2024-01-01", 40),
        "rpc": "/spring.article.ArticleInternalService/GetNeo4jSyncArticles",
        "idempotent": True,
        "data": [{"id": 4}],
        "expect": [{"id": 4}],
        "params": {"updated_after": "2024-01-01"},
        "timeout": 40,
    },
    {
        "method": "get_neo4j_sync_likes",
        "args": ("2024-01-01", 41),
        "rpc": "/spring.like.ArticleLikeInternalService/GetNeo4jSyncLikes",
        "idempotent": True,
        "data": [{"id": 5}],
        "expect": [{"id": 5}],
        "params": {"updated_after": "2024-01-01"},
        "timeout": 41,
    },
    {
        "method": "get_neo4j_sync_collects",
        "args": ("2024-01-01", 42),
        "rpc": "/spring.collect.ArticleCollectInternalService/GetNeo4jSyncCollects",
        "idempotent": True,
        "data": [{"id": 6}],
        "expect": [{"id": 6}],
        "params": {"updated_after": "2024-01-01"},
        "timeout": 42,
    },
    {
        "method": "get_neo4j_sync_comments",
        "args": ("2024-01-01", 43),
        "rpc": "/spring.comment.CommentInternalService/GetNeo4jSyncComments",
        "idempotent": True,
        "data": [{"id": 7}],
        "expect": [{"id": 7}],
        "params": {"updated_after": "2024-01-01"},
        "timeout": 43,
    },
    {
        "method": "get_neo4j_sync_focus",
        "args": ("2024-01-01", 44),
        "rpc": "/spring.focus.FocusInternalService/GetNeo4jSyncFocus",
        "idempotent": True,
        "data": [{"id": 8}],
        "expect": [{"id": 8}],
        "params": {"updated_after": "2024-01-01"},
        "timeout": 44,
    },
    {
        "method": "get_tables",
        "args": ("user",),
        "rpc": "/spring.sqltools.SqlToolsInternalService/GetTables",
        "idempotent": True,
        "data": [{"name": "user"}],
        "expect": [{"name": "user"}],
        "params": {"table": "user"},
    },
    {
        "method": "execute_query",
        "args": ("SELECT 1", {"a": 1}),
        "rpc": "/spring.sqltools.SqlToolsInternalService/ExecuteQuery",
        "idempotent": True,
        "data": {"rows": []},
        "expect": {"rows": []},
        "body": {"query": "SELECT 1", "params": {"a": 1}},
    },
]


def test_spring_grpc_cases_cover_all_52_public_methods() -> None:
    """验证映射表恰好覆盖 SpringClient 全部 52 个公开业务方法且无遗漏或多余"""
    public = {
        name
        for name, member in inspect.getmembers(module.SpringClient)
        if not name.startswith("_") and inspect.iscoroutinefunction(member)
    }
    table = {case["method"] for case in _SPRING_GRPC_CASES}
    assert len(public) == 52
    assert len(table) == 52
    assert public == table


@pytest.mark.anyio
@pytest.mark.parametrize(
    "spec", _SPRING_GRPC_CASES, ids=[c["method"] for c in _SPRING_GRPC_CASES]
)
async def test_spring_methods_prefer_grpc_and_map_params_and_data(
    spec: dict[str, Any],
) -> None:
    """逐项验证 52 个 SpringClient 方法的 gRPC 全路径、参数/请求体、幂等标记与返回后处理"""
    grpc_client = SimpleNamespace(
        enabled=True, call=AsyncMock(return_value=spec["data"])
    )
    client = module.SpringClient(grpc_client=grpc_client)
    args = spec["args"]
    kwargs = spec.get("kwargs", {})

    result = await getattr(client, spec["method"])(*args, **kwargs)

    assert result == spec["expect"]
    grpc_client.call.assert_awaited_once()
    call = grpc_client.call.await_args
    assert call.args[0] == "spring"
    assert call.args[1] == spec["rpc"]
    _assert_typed_request(call.args[2], spec)
    assert call.kwargs["idempotent"] is spec["idempotent"]
    if "timeout" in spec:
        assert call.kwargs["timeout_seconds"] == spec["timeout"]


@pytest.mark.anyio
async def test_spring_empty_ids_short_circuit_without_grpc_or_http() -> None:
    """验证空 ids 批量查询在 gRPC 启用时依然直接短路返回空列表不发请求"""
    grpc_client = SimpleNamespace(enabled=True, call=AsyncMock())
    client = module.SpringClient(grpc_client=grpc_client)
    assert await client.get_articles_by_ids([]) == []
    assert await client.get_users_by_ids([]) == []
    assert await client.get_categories_by_ids([]) == []
    assert await client.get_sub_categories_by_ids([]) == []
    assert await client.get_comments_by_ids([]) == []
    grpc_client.call.assert_not_awaited()


@pytest.mark.anyio
async def test_spring_grpc_manager_unavailable_falls_back_http_for_read_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """使用真实 GrpcInternalClient 验证只读接口 UNAVAILABLE 时回退原 HTTP 并保留契约路径"""
    remote = AsyncMock(return_value={"code": 200, "data": [{"id": 101}]})
    monkeypatch.setattr(module, "call_remote_service", remote)
    monkeypatch.setattr(Logger, "warning", Mock())
    monkeypatch.setattr(Logger, "info", Mock())

    class _Channel:
        """抛出 UNAVAILABLE 的假 Channel"""

        def unary_unary(
            self,
            method: str,
            request_serializer: Any = None,
            response_deserializer: Any = None,
        ) -> Any:
            """返回抛错的异步调用"""

            async def call(req: Any, timeout: Any = None, metadata: Any = None) -> Any:
                """抛出 UNAVAILABLE 状态错误"""
                raise grpc.aio.AioRpcError(
                    grpc.StatusCode.UNAVAILABLE,
                    grpc.aio.Metadata(),
                    grpc.aio.Metadata(),
                    "unavailable",
                    "",
                )

            return call

    pool = GrpcChannelPool(
        nacos_client=SimpleNamespace(), channel_factory=lambda t: _Channel()
    )  # type: ignore[arg-type]
    pool.resolve_target = AsyncMock(return_value="127.0.0.1:18081")  # type: ignore[method-assign]
    token_util = SimpleNamespace(generate_internal_token=lambda u, s: "fake-jwt")
    grpc_manager = GrpcInternalClient(
        pool=pool,
        settings=GrpcClientSettings(enabled=True, fallback_http=True, access_log=False),
        token_util=token_util,  # type: ignore[arg-type]
    )
    client = module.SpringClient(grpc_client=grpc_manager)

    result = await client.get_articles_by_ids([101])
    assert result == [{"id": 101}]
    remote.assert_awaited_once_with(
        service_name="spring",
        path="/articles/internal/batch",
        method="POST",
        json={"ids": [101]},
    )

    remote.reset_mock()
    remote.side_effect = BusinessException("x", 400)
    with pytest.raises(BusinessException):
        await client.get_articles_by_ids([101])


def _assert_subset(actual: Any, expected: Any) -> None:
    """递归断言实际字典或列表包含期望值子集，忽略强类型消息额外的默认值字段"""
    if isinstance(expected, dict):
        assert isinstance(actual, dict)
        for key, val in expected.items():
            assert key in actual
            _assert_subset(actual[key], val)
    elif isinstance(expected, list):
        assert isinstance(actual, list)
        assert len(actual) == len(expected)
        for actual_item, expected_item in zip(actual, expected, strict=True):
            _assert_subset(actual_item, expected_item)
    else:
        assert actual == expected


def _assert_typed_request(req: Any, spec: dict[str, Any]) -> None:
    """按 protobuf 描述符校验强类型请求的顶层参数与 body 子消息字段"""
    converted = pb_to_value(req)
    fields: dict[str, Any] = {f.name: f for f in req.DESCRIPTOR.fields}
    fields.update({f.json_name: f for f in req.DESCRIPTOR.fields})
    for key, val in spec.get("params", {}).items():
        f = fields[key]
        expected = str(val) if f.type == f.TYPE_STRING else val
        _assert_subset(converted[f.json_name], expected)
    if "body" in spec:
        body_field = req.DESCRIPTOR.fields_by_name.get("body")
        assert body_field is not None
        assert req.HasField("body")
        _assert_subset(converted[body_field.json_name], spec["body"])


@pytest.mark.anyio
@pytest.mark.parametrize("remote_timeout", [42, None])
async def test_sync_warehouse_data_grpc_uses_remote_call_http_timeout(
    monkeypatch: pytest.MonkeyPatch, remote_timeout: int | None
) -> None:
    """验证数仓批量拉取 gRPC 显式超时与 HTTP 兜底实际使用的 remote_call.timeout 对齐（默认 30 秒）"""
    cfg: dict[str, Any] = {} if remote_timeout is None else {"timeout": remote_timeout}
    monkeypatch.setattr(
        module,
        "load_config",
        lambda section=None: cfg if section == "remote_call" else {},
    )
    grpc_client = SimpleNamespace(
        enabled=True, call=AsyncMock(return_value={"list": [], "total": 0})
    )
    client = module.SpringClient(grpc_client=grpc_client)
    result = await client.sync_warehouse_data("articles", "2026-01-01")
    assert result == {"list": [], "total": 0}
    expected = float(remote_timeout if remote_timeout is not None else 30.0)
    assert grpc_client.call.await_args.kwargs["timeout_seconds"] == expected
