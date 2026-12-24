from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.dependencies import AnalyzeServiceDep, DbSession
from app.internal.api.analyze.analyzeRouter import router
from tests.internal.api.router_test_support import RouterAuth, router_client


class _FakeDeps(SimpleNamespace):
    """假依赖容器，禁止被覆盖依赖的默认参数深拷贝替换实例"""

    def __deepcopy__(self, memo: dict[int, object]) -> "_FakeDeps":
        """深拷贝时返回自身以保留内部 AsyncMock 与假会话引用"""
        return self


def _make_service() -> _FakeDeps:
    """构造分析服务假依赖，默认返回满足响应 Schema 的数据"""
    return _FakeDeps(
        get_top10_articles_service_sf=AsyncMock(
            return_value=[
                {
                    "id": 11,
                    "title": "FastAPI 实战",
                    "user_id": 7,
                    "username": "author",
                    "views": 320,
                    "likes": 20,
                    "collects": 5,
                }
            ]
        ),
        get_wordcloud_service_sf=AsyncMock(
            return_value="https://oss.example.com/wordcloud.png"
        ),
        get_current_wordcloud_url=AsyncMock(
            return_value="https://oss.example.com/wordcloud.png"
        ),
        export_and_upload_articles_excel=AsyncMock(
            return_value="https://oss.example.com/articles.xlsx"
        ),
        get_article_statistics_service_sf=AsyncMock(
            return_value={
                "total_views": 1000,
                "total_articles": 50,
                "active_authors": 10,
                "average_views": 20.0,
                "total_likes": 80,
                "average_likes": 1.6,
                "total_collects": 30,
                "average_collects": 0.6,
            }
        ),
        get_category_article_count_service_sf=AsyncMock(
            return_value=[
                {"category_id": 1, "category_name": "后端", "article_count": 30}
            ]
        ),
        get_monthly_publish_count_service_sf=AsyncMock(
            return_value=[{"year_month": "2026-12", "count": 12}]
        ),
    )


def test_get_top10_articles_returns_list_response() -> None:
    """获取阅读量前十文章成功并返回 total 与列表数据"""
    service = _make_service()
    fake_db = _FakeDeps()
    with router_client(
        router, overrides={DbSession: fake_db, AnalyzeServiceDep: service}
    ) as client:
        response = client.get("/analyze/top10")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["total"] == 1
    assert body["data"]["list"][0]["id"] == 11
    assert body["data"]["list"][0]["title"] == "FastAPI 实战"
    service.get_top10_articles_service_sf.assert_awaited_once_with(fake_db)


def test_get_wordcloud_returns_oss_url() -> None:
    """生成词云图成功并返回 OSS 链接字符串"""
    service = _make_service()
    with router_client(router, overrides={AnalyzeServiceDep: service}) as client:
        response = client.post("/analyze/wordcloud")

    assert response.status_code == 200
    assert response.json()["data"] == "https://oss.example.com/wordcloud.png"
    service.get_wordcloud_service_sf.assert_awaited_once_with()


@pytest.mark.parametrize(
    ("cached_url", "expected_data"),
    [
        (
            "https://oss.example.com/wordcloud.png",
            "https://oss.example.com/wordcloud.png",
        ),
        (None, None),
    ],
)
def test_get_current_wordcloud_url_with_token_returns_cached_value(
    router_auth: RouterAuth, cached_url: str | None, expected_data: str | None
) -> None:
    """合法内部令牌查询当前词云链接按缓存情况返回链接或 null"""
    service = _make_service()
    service.get_current_wordcloud_url.return_value = cached_url
    with router_client(router, overrides={AnalyzeServiceDep: service}) as client:
        response = client.get(
            "/analyze/internal/wordcloud-url",
            headers=router_auth.internal_headers(),
        )

    assert response.status_code == 200
    assert response.json()["data"] == expected_data
    service.get_current_wordcloud_url.assert_awaited_once_with()


@pytest.mark.parametrize("auth_kind", ["missing", "invalid"])
def test_get_current_wordcloud_url_without_valid_token_returns_401(
    router_auth: RouterAuth, auth_kind: str
) -> None:
    """查询内部词云链接缺少或伪造令牌时返回 401 且不调用服务"""
    service = _make_service()
    headers = (
        {}
        if auth_kind == "missing"
        else {"X-Internal-Token": "Bearer forged.token.value"}
    )
    with router_client(router, overrides={AnalyzeServiceDep: service}) as client:
        response = client.get("/analyze/internal/wordcloud-url", headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == 401
    service.get_current_wordcloud_url.assert_not_called()


def test_get_excel_as_admin_returns_excel_url(router_auth: RouterAuth) -> None:
    """管理员导出文章 Excel 成功并返回 OSS 链接"""
    service = _make_service()
    fake_db = _FakeDeps()
    with router_client(
        router, overrides={DbSession: fake_db, AnalyzeServiceDep: service}
    ) as client:
        response = client.post("/analyze/excel", headers=router_auth.user_headers())

    assert response.status_code == 200
    assert response.json()["data"] == "https://oss.example.com/articles.xlsx"
    service.export_and_upload_articles_excel.assert_awaited_once_with(fake_db)


@pytest.mark.parametrize("headers", [{}, {"X-User-Id": "not-an-int"}])
def test_get_excel_without_valid_login_returns_401(
    headers: dict[str, str],
) -> None:
    """导出 Excel 未登录或用户头非法时返回 401 且不调用导出服务"""
    service = _make_service()
    with router_client(
        router, overrides={DbSession: _FakeDeps(), AnalyzeServiceDep: service}
    ) as client:
        response = client.post("/analyze/excel", headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == 401
    service.export_and_upload_articles_excel.assert_not_called()


def test_get_excel_for_non_admin_returns_403(router_auth: RouterAuth) -> None:
    """非管理员调用导出 Excel 返回 403 且不调用导出服务"""
    router_auth.set_admin(is_admin=False)
    service = _make_service()
    with router_client(
        router, overrides={DbSession: _FakeDeps(), AnalyzeServiceDep: service}
    ) as client:
        response = client.post("/analyze/excel", headers=router_auth.user_headers())

    assert response.status_code == 403
    assert response.json()["code"] == 403
    service.export_and_upload_articles_excel.assert_not_called()


def test_get_article_statistics_returns_summary_metrics() -> None:
    """获取文章统计信息成功并返回汇总指标"""
    service = _make_service()
    with router_client(
        router,
        overrides={DbSession: _FakeDeps(), AnalyzeServiceDep: service},
    ) as client:
        response = client.get("/analyze/statistics")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["total_views"] == 1000
    assert data["total_articles"] == 50
    assert data["average_views"] == 20.0
    service.get_article_statistics_service_sf.assert_awaited_once()


def test_get_article_count_by_category_returns_list_response() -> None:
    """按分类统计文章数量成功并返回分类分布列表"""
    service = _make_service()
    with router_client(
        router,
        overrides={DbSession: _FakeDeps(), AnalyzeServiceDep: service},
    ) as client:
        response = client.get("/analyze/article-count-by-category")

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["total"] == 1
    assert body["data"]["list"] == [
        {"category_id": 1, "category_name": "后端", "article_count": 30}
    ]
    service.get_category_article_count_service_sf.assert_awaited_once()


def test_get_monthly_publish_count_returns_list_response() -> None:
    """获取月度文章发布统计成功并返回月份计数列表"""
    service = _make_service()
    with router_client(
        router,
        overrides={DbSession: _FakeDeps(), AnalyzeServiceDep: service},
    ) as client:
        response = client.get("/analyze/monthly-publish-count")

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["total"] == 1
    assert body["data"]["list"] == [{"year_month": "2026-12", "count": 12}]
    service.get_monthly_publish_count_service_sf.assert_awaited_once()
