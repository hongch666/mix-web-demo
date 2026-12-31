import asyncio
from types import SimpleNamespace
from typing import Any

from app.internal.graphql import schema


class FakeSession:
    """模拟异步数据库会话上下文，返回唯一会话标识"""

    def __init__(self, session_id: str) -> None:
        self.session_id = session_id

    async def __aenter__(self) -> str:
        """进入会话上下文返回当前会话标识"""
        return self.session_id

    async def __aexit__(self, *args: object) -> bool:
        """退出会话上下文不抑制异常"""
        return False


class FakeSessionFactory:
    """每次调用创建独立数据库会话并记录打开次数"""

    def __init__(self) -> None:
        self.opened = 0
        self.sessions: list[str] = []

    def __call__(self) -> FakeSession:
        """创建新会话上下文"""
        self.opened += 1
        session_id = f"session-{self.opened}"
        self.sessions.append(session_id)
        return FakeSession(session_id)


class FakeAnalyzeService:
    """统计类 GraphQL 字段依赖的分析服务替身"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.fail_top10 = False

    async def get_article_statistics_service_sf(self, db: str) -> dict[str, Any]:
        """返回文章总览统计"""
        self.calls.append(("statistics", db))
        return {
            "total_views": 100,
            "total_articles": 8,
            "active_authors": 3,
            "average_views": 12.5,
            "total_likes": 20,
            "average_likes": 2.5,
            "total_collects": 10,
            "average_collects": 1.25,
        }

    async def get_top10_articles_service_sf(self, db: str) -> list[dict[str, Any]]:
        """返回阅读量前十文章列表，可配置抛错模拟单卡片失败"""
        self.calls.append(("top10", db))
        if self.fail_top10:
            raise RuntimeError("top10 query failed")
        return [
            {
                "id": 11,
                "title": "GraphQL 文章",
                "user_id": 5,
                "username": "作者",
                "views": 60,
                "likes": 6,
                "collects": 3,
                "create_at": "2026-01-01 10:00:00",
                "update_at": "2026-01-02 10:00:00",
                "tags": "GraphQL,测试",
            }
        ]

    async def get_category_article_count_service_sf(
        self, db: str
    ) -> list[dict[str, Any]]:
        """返回按分类文章数量统计"""
        self.calls.append(("by_category", db))
        return [{"category_id": 2, "category_name": "后端", "article_count": 5}]

    async def get_monthly_publish_count_service_sf(
        self, db: str
    ) -> list[dict[str, Any]]:
        """返回月度文章发布统计"""
        self.calls.append(("monthly", db))
        return [{"year_month": "2026-01", "count": 4}]

    async def get_wordcloud_service_sf(self) -> str:
        """返回词云图片地址"""
        self.calls.append(("wordcloud", "none"))
        return "https://oss.example.com/wordcloud.png"


def build_context(analyze: FakeAnalyzeService) -> SimpleNamespace:
    """构造统计查询所需的 GraphQL 上下文替身"""
    return SimpleNamespace(
        user_id=1,
        session_factory=FakeSessionFactory(),
        analyze=analyze,
        user=SimpleNamespace(),
        chat=SimpleNamespace(),
        is_admin=lambda user_id: asyncio.sleep(0, result=False),
    )


def execute(query: str, context: SimpleNamespace) -> Any:
    """同步执行 GraphQL 查询并返回执行结果"""
    return asyncio.run(schema.execute(query, context_value=context))


def test_site_stats_overview_queries_each_card_with_independent_session() -> None:
    """统计概览四个卡片分别使用独立数据库会话并正确映射字段"""
    analyze = FakeAnalyzeService()
    context = build_context(analyze)
    result = execute(
        """
        query {
          siteStatsOverview {
            statistics { totalViews totalArticles totalUsers avgViews totalLikes averageLikes totalCollects averageCollects }
            top10 { id title username views tags createAt }
            byCategory { id name value }
            monthly { month count }
          }
        }
        """,
        context,
    )

    assert result.errors is None
    overview = result.data["siteStatsOverview"]
    assert overview["statistics"] == {
        "totalViews": 100,
        "totalArticles": 8,
        "totalUsers": 3,
        "avgViews": 12.5,
        "totalLikes": 20,
        "averageLikes": 2.5,
        "totalCollects": 10,
        "averageCollects": 1.25,
    }
    assert overview["top10"] == [
        {
            "id": "11",
            "title": "GraphQL 文章",
            "username": "作者",
            "views": 60,
            "tags": "GraphQL,测试",
            "createAt": "2026-01-01 10:00:00",
        }
    ]
    assert overview["byCategory"] == [{"id": "2", "name": "后端", "value": 5}]
    assert overview["monthly"] == [{"month": "2026-01", "count": 4}]
    assert context.session_factory.opened == 4
    assert len(set(context.session_factory.sessions)) == 4
    assert [name for name, _ in analyze.calls] == [
        "statistics",
        "top10",
        "by_category",
        "monthly",
    ]


def test_site_stats_overview_keeps_successful_cards_when_single_card_fails() -> None:
    """单个统计卡片异常时仅该字段为空并返回 errors，其余卡片仍返回数据"""
    analyze = FakeAnalyzeService()
    analyze.fail_top10 = True
    context = build_context(analyze)
    result = execute(
        """
        query {
          siteStatsOverview {
            statistics { totalViews }
            top10 { id }
          }
        }
        """,
        context,
    )

    assert result.errors is not None
    assert len(result.errors) == 1
    assert list(result.errors[0].path or []) == ["siteStatsOverview", "top10"]
    assert result.data["siteStatsOverview"]["statistics"]["totalViews"] == 100
    assert result.data["siteStatsOverview"]["top10"] is None


def test_word_cloud_query_returns_cached_url() -> None:
    """词云查询返回分析服务生成的只读地址"""
    analyze = FakeAnalyzeService()
    context = build_context(analyze)
    result = execute("{ wordCloudQuery }", context)

    assert result.errors is None
    assert result.data == {"wordCloudQuery": "https://oss.example.com/wordcloud.png"}
    assert ("wordcloud", "none") in analyze.calls
