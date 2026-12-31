import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.constants import Messages
from app.internal.graphql import schema


class FakeUserService:
    """用户统计字段依赖的服务替身，记录调用参数"""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    async def get_user_profile_service(self, user_id: int) -> dict[str, Any]:
        """返回用户画像概览"""
        self.calls.append(("profile", user_id))
        return {
            "user_id": user_id,
            "user_name": "测试用户",
            "total_articles": 3,
            "total_views_received": 30,
            "total_likes_received": 6,
            "total_collects_received": 4,
            "total_followers": 5,
            "total_likes_given": 7,
            "total_collects_given": 2,
            "total_comments": 8,
            "total_focus": 1,
            "last_active_time": "2026-01-02 10:00:00",
        }

    async def get_new_followers_service(
        self, user_id: int, period: str
    ) -> dict[str, Any]:
        """返回新增粉丝趋势"""
        self.calls.append(("new_followers", user_id, period))
        return {
            "period": period,
            "timeline": [
                {"date": "2026-01-01", "month": "2026-01", "year": "2026", "count": 3}
            ],
        }

    async def get_article_view_distribution_service(
        self, user_id: int
    ) -> dict[str, Any]:
        """返回文章浏览分布"""
        self.calls.append(("view_distribution", user_id))
        return {
            "total_views": 90,
            "articles": [
                {"article_id": 11, "title": "GraphQL 文章", "views": 60},
                {"article_id": 0, "title": "其他", "views": 30},
            ],
        }

    async def get_author_follow_statistics_service(
        self, user_id: int
    ) -> dict[str, Any]:
        """返回关注作者统计"""
        self.calls.append(("author_follow", user_id))
        return {
            "totalAuthors": 9,
            "newActiveFollows": 4,
            "weeklyNewActiveFollows": [
                {
                    "startDate": f"2026-01-{index * 7 + 1:02d}",
                    "endDate": f"2026-01-{index * 7 + 7:02d}",
                    "count": index,
                }
                for index in range(4)
            ],
        }

    async def get_monthly_comment_trend_service(self, user_id: int) -> dict[str, Any]:
        """返回本月评论趋势"""
        self.calls.append(("monthly_comment", user_id))
        return {"total": 12, "daily_trends": [{"date": "2026-01-01", "count": 2}]}

    async def get_monthly_like_trend_service(self, user_id: int) -> dict[str, Any]:
        """返回本月点赞趋势"""
        self.calls.append(("monthly_like", user_id))
        return {"total": 13, "daily_trends": [{"date": "2026-01-01", "count": 3}]}

    async def get_monthly_collect_trend_service(self, user_id: int) -> dict[str, Any]:
        """返回本月收藏趋势"""
        self.calls.append(("monthly_collect", user_id))
        return {"total": 14, "daily_trends": [{"date": "2026-01-01", "count": 4}]}


def build_context(
    user_service: FakeUserService,
    user_id: int | None = 1,
    admin_ids: set[int] | None = None,
) -> SimpleNamespace:
    """构造用户统计查询上下文，管理员判断可配置"""
    admin_calls: list[int] = []
    admin_ids = admin_ids or set()

    async def is_admin(target_user_id: int) -> bool:
        """记录并返回管理员判断结果"""
        admin_calls.append(target_user_id)
        return target_user_id in admin_ids

    context = SimpleNamespace(
        user_id=user_id,
        session_factory=SimpleNamespace(),
        analyze=SimpleNamespace(),
        user=user_service,
        chat=SimpleNamespace(),
        is_admin=is_admin,
        admin_calls=admin_calls,
    )
    return context


def execute(query: str, context: SimpleNamespace) -> Any:
    """同步执行 GraphQL 查询并返回执行结果"""
    return asyncio.run(schema.execute(query, context_value=context))


def test_user_stats_profile_and_all_trends_map_service_results() -> None:
    """本人查询画像与全部趋势字段时按服务结果映射并透传统计周期"""
    service = FakeUserService()
    context = build_context(service)
    result = execute(
        """
        query {
          userStatsProfile(userId: "1") {
            userId userName totalArticles totalViewsReceived totalLikesReceived
            totalCollectsReceived totalFollowers totalLikesGiven totalCollectsGiven
            totalComments totalFocus lastActiveTime
          }
          userStatsTrends(userId: "1") {
            newFollowers(period: "month") { period timeline { date month year count } }
            articleViewDistribution { totalViews articles { articleId title views } }
            authorFollowStatistics { totalAuthors newActiveFollows weeklyNewActiveFollows { startDate endDate count } }
            monthlyCommentTrend { total dailyTrends { date count } }
            monthlyLikeTrend { total }
            monthlyCollectTrend { total }
          }
        }
        """,
        context,
    )

    assert result.errors is None
    assert result.data["userStatsProfile"] == {
        "userId": "1",
        "userName": "测试用户",
        "totalArticles": 3,
        "totalViewsReceived": 30,
        "totalLikesReceived": 6,
        "totalCollectsReceived": 4,
        "totalFollowers": 5,
        "totalLikesGiven": 7,
        "totalCollectsGiven": 2,
        "totalComments": 8,
        "totalFocus": 1,
        "lastActiveTime": "2026-01-02 10:00:00",
    }
    trends = result.data["userStatsTrends"]
    assert trends["newFollowers"] == {
        "period": "month",
        "timeline": [
            {"date": "2026-01-01", "month": "2026-01", "year": "2026", "count": 3}
        ],
    }
    assert trends["articleViewDistribution"] == {
        "totalViews": 90,
        "articles": [
            {"articleId": "11", "title": "GraphQL 文章", "views": 60},
            {"articleId": "0", "title": "其他", "views": 30},
        ],
    }
    assert trends["authorFollowStatistics"]["totalAuthors"] == 9
    assert trends["authorFollowStatistics"]["newActiveFollows"] == 4
    assert len(trends["authorFollowStatistics"]["weeklyNewActiveFollows"]) == 4
    assert trends["monthlyCommentTrend"] == {
        "total": 12,
        "dailyTrends": [{"date": "2026-01-01", "count": 2}],
    }
    assert trends["monthlyLikeTrend"] == {"total": 13}
    assert trends["monthlyCollectTrend"] == {"total": 14}
    assert context.admin_calls == []
    assert ("profile", 1) in service.calls
    assert ("new_followers", 1, "month") in service.calls


def test_user_stats_profile_allows_admin_querying_other_user() -> None:
    """管理员可查询其他用户画像并触发管理员校验"""
    service = FakeUserService()
    context = build_context(service, user_id=99, admin_ids={99})
    result = execute('{ userStatsProfile(userId: "1") { userId } }', context)

    assert result.errors is None
    assert result.data == {"userStatsProfile": {"userId": "1"}}
    assert context.admin_calls == [99]
    assert ("profile", 1) in service.calls


def test_user_stats_rejects_other_user_with_forbidden() -> None:
    """普通用户查询他人画像返回 403 权限错误"""
    service = FakeUserService()
    context = build_context(service, user_id=2)
    result = execute('{ userStatsProfile(userId: "1") { userId } }', context)

    assert result.data is None
    assert result.errors is not None
    assert result.errors[0].message == Messages.USER_SCOPE_FORBIDDEN_MESSAGE
    assert context.admin_calls == [2]
    assert service.calls == []


def test_user_stats_rejects_anonymous_viewer() -> None:
    """未登录用户查询用户画像返回未登录错误"""
    service = FakeUserService()
    context = build_context(service, user_id=None)
    result = execute('{ userStatsProfile(userId: "1") { userId } }', context)

    assert result.data is None
    assert result.errors is not None
    assert result.errors[0].message == Messages.USER_NOT_LOGGED_IN_MESSAGE
    assert service.calls == []


@pytest.mark.parametrize("user_id", ["0", "-1", "abc"])
def test_user_stats_rejects_invalid_user_id(user_id: str) -> None:
    """非法用户 ID 在输入校验阶段被拒绝"""
    service = FakeUserService()
    context = build_context(service, user_id=1)
    result = execute(
        f'{{ userStatsProfile(userId: "{user_id}") {{ userId }} }}', context
    )

    assert result.data is None
    assert result.errors is not None
    assert service.calls == []
