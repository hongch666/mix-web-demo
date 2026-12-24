import importlib
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from tests.internal.api.router_test_support import RouterAuth, router_client

from app.dependencies import UserServiceDep
from app.internal.api.user.userRouter import router

_REQUIRE_SELF_MODULE = importlib.import_module("app.core.decorators.requireSelf")


def _patch_is_admin(monkeypatch: pytest.MonkeyPatch, is_admin: bool) -> AsyncMock:
    """打桩 requireSelf 内部的默认管理员查询函数，避免访问真实 Spring 服务"""
    checker = AsyncMock(return_value=is_admin)
    monkeypatch.setattr(_REQUIRE_SELF_MODULE, "_is_admin", checker)
    return checker


def _recording_mock(calls: list[tuple[Any, ...]], result: Any) -> AsyncMock:
    """构造记录位置实参的 AsyncMock，闭包不被依赖默认值的深拷贝隔离"""

    async def _impl(*args: Any) -> Any:
        calls.append(args)
        return result

    return AsyncMock(side_effect=_impl)


def _follower_payload(period: str = "day") -> dict[str, Any]:
    """构造新增粉丝趋势服务返回值"""
    return {
        "period": period,
        "timeline": [{"date": "2026-12-24", "count": 3}],
    }


def _trend_payload() -> dict[str, Any]:
    """构造行为趋势服务返回值"""
    return {
        "total": 9,
        "daily_trends": [{"date": "2026-12-01", "count": 9}],
    }


def _profile_payload() -> dict[str, Any]:
    """构造用户画像服务返回值"""
    return {
        "user_id": 7,
        "user_name": "小明",
        "total_articles": 12,
        "total_views_received": 300,
        "total_likes_received": 45,
        "total_collects_received": 20,
        "total_followers": 18,
        "total_likes_given": 60,
        "total_collects_given": 30,
        "total_comments": 14,
        "total_focus": 9,
        "last_active_time": "2026-12-24 08:00:00",
    }


@pytest.mark.parametrize(
    "query_params,expected_period",
    [(None, "day"), ({"period": "month"}, "month")],
)
def test_get_new_followers_for_self_returns_timeline(
    router_auth: RouterAuth,
    monkeypatch: pytest.MonkeyPatch,
    query_params: dict[str, str] | None,
    expected_period: str,
) -> None:
    """查询本人新增粉丝时支持默认周期与显式周期并透传参数"""
    checker = _patch_is_admin(monkeypatch, False)
    calls: list[tuple[Any, ...]] = []

    async def _impl(user_id: int, period: str) -> Any:
        calls.append((user_id, period))
        return _follower_payload(period)

    service = SimpleNamespace(get_new_followers_service=AsyncMock(side_effect=_impl))
    params = dict(query_params or {}, user_id=7)

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(
            "/analyze/user/new-followers",
            params=params,
            headers=router_auth.user_headers(7),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["period"] == expected_period
    assert body["data"]["timeline"][0]["count"] == 3
    assert calls == [(7, expected_period)]
    checker.assert_not_awaited()


def test_get_article_view_distribution_returns_articles(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """文章浏览分布接口把服务字典转换为具名响应模型返回"""
    _patch_is_admin(monkeypatch, False)
    calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        get_article_view_distribution_service=_recording_mock(
            calls,
            {
                "total_views": 25,
                "articles": [{"article_id": 10, "title": "FastAPI 实践", "views": 25}],
            },
        )
    )

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(
            "/analyze/user/article-view-distribution",
            params={"user_id": 7},
            headers=router_auth.user_headers(7),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["total_views"] == 25
    assert body["data"]["articles"][0]["title"] == "FastAPI 实践"
    assert calls == [(7,)]


def test_get_author_follow_statistics_returns_four_weeks(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """关注作者统计接口返回总数与四周区间数据"""
    _patch_is_admin(monkeypatch, False)
    weeks = [
        {
            "start_date": f"2026-12-{day:02d}",
            "end_date": f"2026-12-{day + 6:02d}",
            "count": index,
        }
        for index, day in enumerate((1, 8, 15, 22), start=1)
    ]
    calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        get_author_follow_statistics_service=_recording_mock(
            calls,
            {
                "total_authors": 20,
                "new_active_follows": 10,
                "weekly_new_active_follows": weeks,
            },
        )
    )

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(
            "/analyze/user/author-follow-statistics",
            params={"user_id": 7},
            headers=router_auth.user_headers(7),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["total_authors"] == 20
    assert body["data"]["new_active_follows"] == 10
    assert len(body["data"]["weekly_new_active_follows"]) == 4
    assert body["data"]["weekly_new_active_follows"][0]["start_date"] == ("2026-12-01")
    assert calls == [(7,)]


@pytest.mark.parametrize(
    "path,method_name",
    [
        (
            "/analyze/user/monthly-comment-trend",
            "get_monthly_comment_trend_service",
        ),
        (
            "/analyze/user/monthly-like-trend",
            "get_monthly_like_trend_service",
        ),
        (
            "/analyze/user/monthly-collect-trend",
            "get_monthly_collect_trend_service",
        ),
    ],
)
def test_monthly_trend_endpoints_return_totals(
    router_auth: RouterAuth,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    method_name: str,
) -> None:
    """本月评论、点赞、收藏趋势接口均调用对应服务方法并透传用户 ID"""
    _patch_is_admin(monkeypatch, False)
    trend_calls: dict[str, list[tuple[Any, ...]]] = {
        "get_monthly_comment_trend_service": [],
        "get_monthly_like_trend_service": [],
        "get_monthly_collect_trend_service": [],
    }
    service = SimpleNamespace(
        **{
            name: _recording_mock(method_calls, _trend_payload())
            for name, method_calls in trend_calls.items()
        }
    )

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(
            path,
            params={"user_id": 7},
            headers=router_auth.user_headers(7),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["total"] == 9
    assert body["data"]["daily_trends"][0]["date"] == "2026-12-01"
    assert trend_calls[method_name] == [(7,)]
    others = [name for name in trend_calls if name != method_name and trend_calls[name]]
    assert others == []


def test_get_user_profile_returns_all_metrics(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """用户画像接口返回完整指标字段"""
    _patch_is_admin(monkeypatch, False)
    calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        get_user_profile_service=_recording_mock(calls, _profile_payload())
    )

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(
            "/analyze/user/profile",
            params={"user_id": 7},
            headers=router_auth.user_headers(7),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["user_name"] == "小明"
    assert body["data"]["total_articles"] == 12
    assert calls == [(7,)]


def test_admin_can_query_other_user_profile(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """管理员访问其他用户画像时通过管理员分支放行"""
    checker = _patch_is_admin(monkeypatch, True)
    calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        get_user_profile_service=_recording_mock(calls, _profile_payload())
    )

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(
            "/analyze/user/profile",
            params={"user_id": 7},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["code"] == 200
    checker.assert_awaited_once_with(1)
    assert calls == [(7,)]


def test_non_admin_querying_other_user_returns_403(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """普通用户访问他人数据时返回 403 且不调用统计服务"""
    _patch_is_admin(monkeypatch, False)
    calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(get_new_followers_service=_recording_mock(calls, {}))

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(
            "/analyze/user/new-followers",
            params={"user_id": 7},
            headers=router_auth.user_headers(8),
        )

    assert response.status_code == 403
    assert response.json()["code"] == 403
    assert calls == []


def test_unauthenticated_request_returns_401(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """缺少登录用户上下文时返回 401 且不查询管理员"""
    checker = _patch_is_admin(monkeypatch, False)
    calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(get_user_profile_service=_recording_mock(calls, {}))

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get("/analyze/user/profile", params={"user_id": 7})

    assert response.status_code == 401
    assert response.json()["code"] == 401
    checker.assert_not_awaited()
    assert calls == []


@pytest.mark.parametrize(
    "path,params",
    [
        ("/analyze/user/author-follow-statistics", {"user_id": 0}),
        ("/analyze/user/author-follow-statistics", {"user_id": -1}),
        ("/analyze/user/new-followers", {}),
        ("/analyze/user/profile", {"user_id": "abc"}),
    ],
)
def test_invalid_or_missing_user_id_returns_400(
    router_auth: RouterAuth, path: str, params: dict[str, Any]
) -> None:
    """user_id 非正整数或缺失、非数字时参数校验返回 400"""
    follow_calls: list[tuple[Any, ...]] = []
    follower_calls: list[tuple[Any, ...]] = []
    profile_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        get_author_follow_statistics_service=_recording_mock(follow_calls, {}),
        get_new_followers_service=_recording_mock(follower_calls, {}),
        get_user_profile_service=_recording_mock(profile_calls, {}),
    )

    with router_client(router, overrides={UserServiceDep: service}) as client:
        response = client.get(path, params=params, headers=router_auth.user_headers(7))

    assert response.status_code == 400
    assert response.json()["code"] == 400
    assert follow_calls == []
    assert follower_calls == []
    assert profile_calls == []
