import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any, Optional

from dateutil.relativedelta import relativedelta

from app.core.base import LoggerProtocol, collapse_top_slices
from app.core.constants import Defaults, Messages
from app.internal.cache import (
    KeyedVersionedCache,
    UserDayCache,
    UserStatsCache,
    UserViewCache,
)
from app.internal.clients import NestjsClient, SpringClient
from app.internal.crud import UserMapper


def _build_view_other_slice(tail: list[dict[str, Any]]) -> dict[str, Any]:
    """把尾部文章的阅读量求和，生成饼图的「其他」扇区"""
    return {
        "article_id": Defaults.PIE_OTHER_ID,
        "title": Messages.PIE_OTHER_SLICE,
        "views": sum(int(item.get("views") or 0) for item in tail),
    }


class UserService:
    """用户数据分析 Service"""

    def __init__(
        self,
        spring_client: SpringClient,
        nestjs_client: NestjsClient,
        user_mapper: UserMapper,
        logger: LoggerProtocol,
        day_cache: UserDayCache,
        stats_cache: UserStatsCache,
        view_cache: UserViewCache,
    ) -> None:
        """注入客户端、Mapper、日志器与三类按键分片的分析缓存"""
        self._spring_client: SpringClient = spring_client
        self._nestjs_client: NestjsClient = nestjs_client
        self._user_mapper: UserMapper = user_mapper
        self._logger: LoggerProtocol = logger
        self._day_cache: UserDayCache = day_cache
        self._stats_cache: UserStatsCache = stats_cache
        self._view_cache: UserViewCache = view_cache

    async def _cached(
        self,
        cache: KeyedVersionedCache,
        key: str,
        loader: Callable[[], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        """优先读取两级缓存，未命中时由缓存模板合并同 key 并发回源并回填"""
        result: Optional[dict[str, Any]] = await cache.get_entry_or_load(key, loader)
        return result or {}

    @staticmethod
    def _period_dates(period: str) -> tuple[datetime, datetime, int, str]:
        """按 day、month 或 year 周期返回起始时间、结束时间、时间轴点数与粒度标识"""
        now = datetime.now()
        if period == "day":
            start = (now - timedelta(days=6)).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            return start, now + timedelta(days=1), 7, "date"
        if period == "month":
            start = (now - relativedelta(months=5)).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            return start, now + relativedelta(months=1), 6, "month"
        start = now.replace(
            month=1, day=1, hour=0, minute=0, second=0, microsecond=0
        ) - relativedelta(years=2)
        return (
            start,
            now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
            + relativedelta(years=1),
            3,
            "year",
        )

    @staticmethod
    def _build_period_timeline(
        period: str, start: datetime, count: int, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """将查询结果按时间轴逐点对齐补零，生成完整的日、月或年趋势序列"""
        values = {str(row["date"]): int(row["count"]) for row in rows}
        timeline: list[dict[str, Any]] = []
        for index in range(count - 1, -1, -1):
            if period == "day":
                date = start + timedelta(days=index)
                key = date.strftime("%Y-%m-%d")
                timeline.append({"date": key, "count": values.get(key, 0)})
            elif period == "month":
                date = start + relativedelta(months=index)
                key = date.strftime("%Y-%m")
                timeline.append({"month": key, "count": values.get(key, 0)})
            else:
                date = start + relativedelta(years=index)
                key = date.strftime("%Y")
                timeline.append({"year": key, "count": values.get(key, 0)})
        return timeline

    @staticmethod
    def _fill_daily_follows(
        start: datetime, count: int, rows: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """把缺失日期的关注数补 0，按日期升序返回完整窗口序列"""
        timeline = UserService._build_period_timeline("day", start, count, rows)
        return list(reversed(timeline))

    async def get_new_followers_service(
        self, user_id: int, period: str = "day"
    ) -> dict[str, Any]:
        """获取新增粉丝数统计，优先读取两级缓存"""
        return await self._cached(
            self._day_cache,
            f"{user_id}:new_followers:{period}",
            lambda: self._load_new_followers(user_id, period),
        )

    async def _load_new_followers(
        self, user_id: int, period: str = "day"
    ) -> dict[str, Any]:
        """
        回源获取新增粉丝数统计
        period: "day" 前7天, "month" 前6个月, "year" 前3年
        """
        try:
            start, end, count, _ = self._period_dates(period)
            rows = await self._user_mapper.get_new_followers_by_day(user_id, start, end)
            if period != "day":
                for row in rows:
                    value = row["date"]
                    row["date"] = value.strftime("%Y-%m" if period == "month" else "%Y")
                grouped: dict[str, int] = {}
                for row in rows:
                    grouped[str(row["date"])] = grouped.get(str(row["date"]), 0) + int(
                        row["count"]
                    )
                rows = [{"date": key, "count": value} for key, value in grouped.items()]
            return {
                "period": period,
                "timeline": self._build_period_timeline(period, start, count, rows),
            }
        except Exception as ch_error:
            self._logger.warning(
                Messages.SERVICE_CLICKHOUSE_DEGRADE_TO_DB(
                    "get_new_followers_service", ch_error
                )
            )
        try:
            timeline: list[dict[str, Any]] = []

            if period == "day":
                # 7个独立时间窗口查询改为 asyncio.gather 并行
                async def _one_day(days_ago: int) -> dict[str, Any]:
                    """远程查询指定某天用户的新增粉丝数，返回日期与数量的字典"""
                    date: datetime = datetime.now() - timedelta(days=days_ago)
                    start_date: datetime = date.replace(
                        hour=0, minute=0, second=0, microsecond=0
                    )
                    end_date: datetime = date.replace(
                        hour=23, minute=59, second=59, microsecond=999999
                    )
                    count: int = await self._spring_client.get_followers_in_period(
                        user_id, start_date.isoformat(), end_date.isoformat()
                    )
                    return {"date": date.strftime("%Y-%m-%d"), "count": count}

                timeline = await asyncio.gather(
                    *[_one_day(i) for i in range(6, -1, -1)]
                )
            elif period == "month":
                # 6个独立月份窗口查询改为 asyncio.gather 并行
                async def _one_month(months_ago: int) -> dict[str, Any]:
                    """远程查询指定某月用户的新增粉丝数，返回月份与数量的字典"""
                    date = datetime.now() - relativedelta(months=months_ago)
                    start_date = date.replace(
                        day=1, hour=0, minute=0, second=0, microsecond=0
                    )
                    end_date = (date.replace(day=1) + relativedelta(months=1)).replace(
                        hour=0, minute=0, second=0, microsecond=0
                    ) - timedelta(seconds=1)
                    count: int = await self._spring_client.get_followers_in_period(
                        user_id, start_date.isoformat(), end_date.isoformat()
                    )
                    return {"month": date.strftime("%Y-%m"), "count": count}

                timeline = await asyncio.gather(
                    *[_one_month(i) for i in range(5, -1, -1)]
                )
            elif period == "year":
                # 3个独立年份窗口查询改为 asyncio.gather 并行
                async def _one_year(years_ago: int) -> dict[str, Any]:
                    """远程查询指定某年用户的新增粉丝数，返回年份与数量的字典"""
                    date = datetime.now() - relativedelta(years=years_ago)
                    start_date = date.replace(
                        month=1, day=1, hour=0, minute=0, second=0, microsecond=0
                    )
                    end_date = date.replace(
                        month=12,
                        day=31,
                        hour=23,
                        minute=59,
                        second=59,
                        microsecond=999999,
                    )
                    count: int = await self._spring_client.get_followers_in_period(
                        user_id, start_date.isoformat(), end_date.isoformat()
                    )
                    return {"year": date.strftime("%Y"), "count": count}

                timeline = await asyncio.gather(
                    *[_one_year(i) for i in range(2, -1, -1)]
                )

            return {"period": period, "timeline": timeline}
        except Exception as e:
            self._logger.error(Messages.USER_NEW_FOLLOWER_COUNT_FAILED(e))
            return {"period": period, "timeline": []}

    async def get_article_view_distribution_service(
        self, user_id: int
    ) -> dict[str, Any]:
        """获取用户的文章浏览分布，优先读取两级缓存"""
        return await self._cached(
            self._view_cache,
            str(user_id),
            lambda: self._load_article_view_distribution(user_id),
        )

    async def _load_article_view_distribution(self, user_id: int) -> dict[str, Any]:
        """回源获取用户的文章浏览分布，并把尾部小占比文章合并为「其他」"""
        try:
            distribution: dict[
                str, Any
            ] = await self._user_mapper.get_article_view_distribution(user_id)
        except Exception as ch_error:
            self._logger.warning(
                Messages.SERVICE_CLICKHOUSE_DEGRADE_TO_DB(
                    "get_article_view_distribution_service", ch_error
                )
            )
            try:
                distribution = await self._nestjs_client.get_article_view_distribution(
                    user_id
                )
            except Exception as e:
                # 项目 Logger 只接收消息，异常内容已由消息模板带上，不能再传 exc_info
                self._logger.error(Messages.ARTICLE_VIEW_DISTRIBUTION_FAILED(e))
                return {"total_views": 0, "articles": []}
        articles: list[dict[str, Any]] = list(distribution.get("articles") or [])
        return {
            "total_views": int(distribution.get("total_views") or 0),
            "articles": collapse_top_slices(articles, "views", _build_view_other_slice),
        }

    async def get_author_follow_statistics_service(
        self, user_id: int
    ) -> dict[str, Any]:
        """获取用户关注作者的统计，优先读取两级缓存"""
        return await self._cached(
            self._day_cache,
            f"{user_id}:author_follow",
            lambda: self._load_author_follow_statistics(user_id),
        )

    async def _load_author_follow_statistics(self, user_id: int) -> dict[str, Any]:
        """回源获取用户关注作者的统计，作者总数以关注关系表为准，日趋势取数仓日汇总"""
        try:
            start, end, count, _ = self._period_dates("day")
            statistics = await self._user_mapper.get_author_follow_statistics(
                user_id, start, end
            )
        except Exception as ch_error:
            self._logger.warning(
                Messages.SERVICE_CLICKHOUSE_DEGRADE_TO_DB(
                    "get_author_follow_statistics_service", ch_error
                )
            )
            return await self._load_author_follow_statistics_from_remote(user_id)

        statistics["daily_follows"] = self._fill_daily_follows(
            start, count, statistics.get("daily_follows") or []
        )
        # 数仓 ods_focus 不做删除传播，取消关注后旧关系仍留在 ODS，作者总数必须回关注关系表取权威值
        try:
            statistics["total_authors"] = await self._spring_client.get_total_follows(
                user_id
            )
        except Exception as remote_error:
            self._logger.warning(
                Messages.USER_AUTHOR_FOLLOW_TOTAL_DEGRADE(remote_error)
            )
        return statistics

    async def _load_author_follow_statistics_from_remote(
        self, user_id: int
    ) -> dict[str, Any]:
        """数仓不可用时改用远端总数与逐日关注窗口统计"""
        try:
            # 总数查询与7天循环查询相互独立，gather 并行降低延迟
            async def _one_day_follow(days_ago: int) -> dict[str, Any]:
                """远程查询指定某天用户关注作者数，返回日期与数量的字典"""
                date = datetime.now() - timedelta(days=days_ago)
                start_date = date.replace(hour=0, minute=0, second=0, microsecond=0)
                end_date = date.replace(
                    hour=23, minute=59, second=59, microsecond=999999
                )
                result = await self._spring_client.get_daily_follows(
                    user_id, start_date.isoformat(), end_date.isoformat()
                )
                daily_follows_list = result.get("daily_follows", [])
                count = (
                    daily_follows_list[0].get("count", 0) if daily_follows_list else 0
                )
                return {"date": date.strftime("%Y-%m-%d"), "count": count}

            async def _total_follows() -> int:
                """远程查询用户关注作者的总数"""
                return await self._spring_client.get_total_follows(user_id)

            total_authors, *daily_follows = await asyncio.gather(
                _total_follows(),
                *[_one_day_follow(i) for i in range(6, -1, -1)],
            )

            return {"total_authors": total_authors, "daily_follows": daily_follows}
        except Exception as e:
            self._logger.error(Messages.USER_AUTHOR_FOLLOW_STATS_FAILED(e))
            return {"total_authors": 0, "daily_follows": []}

    async def get_monthly_comment_trend_service(self, user_id: int) -> dict[str, Any]:
        """获取用户本月评论的趋势，优先读取两级缓存"""
        return await self._cached(
            self._day_cache,
            f"{user_id}:comment",
            lambda: self._load_monthly_comment_trend(user_id),
        )

    async def _load_monthly_comment_trend(self, user_id: int) -> dict[str, Any]:
        """回源获取用户本月评论的趋势"""
        try:
            return await self._user_mapper.get_monthly_action_trend(
                user_id,
                "comment_count",
                datetime.now().replace(
                    day=1, hour=0, minute=0, second=0, microsecond=0
                ),
                datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
                + relativedelta(months=1),
            )
        except Exception as ch_error:
            self._logger.warning(
                Messages.SERVICE_CLICKHOUSE_DEGRADE_TO_DB(
                    "get_monthly_comment_trend_service", ch_error
                )
            )
        try:
            return await self._spring_client.get_monthly_comment_trend(user_id)
        except Exception as e:
            self._logger.error(Messages.USER_COMMENT_TREND_FAILED(e))
            return {"total": 0, "daily_trends": []}

    async def get_monthly_like_trend_service(self, user_id: int) -> dict[str, Any]:
        """获取用户本月点赞的趋势，优先读取两级缓存"""
        return await self._cached(
            self._day_cache,
            f"{user_id}:like",
            lambda: self._load_monthly_like_trend(user_id),
        )

    async def _load_monthly_like_trend(self, user_id: int) -> dict[str, Any]:
        """回源获取用户本月点赞的趋势"""
        try:
            start = datetime.now().replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            return await self._user_mapper.get_monthly_action_trend(
                user_id, "like_count", start, start + relativedelta(months=1)
            )
        except Exception as ch_error:
            self._logger.warning(
                Messages.SERVICE_CLICKHOUSE_DEGRADE_TO_DB(
                    "get_monthly_like_trend_service", ch_error
                )
            )
        try:
            return await self._spring_client.get_monthly_like_trend(user_id)
        except Exception as e:
            self._logger.error(Messages.USER_LIKE_TREND_FAILED(e))
            return {"total": 0, "daily_trends": []}

    async def get_monthly_collect_trend_service(self, user_id: int) -> dict[str, Any]:
        """获取用户本月收藏的趋势，优先读取两级缓存"""
        return await self._cached(
            self._day_cache,
            f"{user_id}:collect",
            lambda: self._load_monthly_collect_trend(user_id),
        )

    async def _load_monthly_collect_trend(self, user_id: int) -> dict[str, Any]:
        """回源获取用户本月收藏的趋势"""
        try:
            start = datetime.now().replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            return await self._user_mapper.get_monthly_action_trend(
                user_id, "collect_count", start, start + relativedelta(months=1)
            )
        except Exception as ch_error:
            self._logger.warning(
                Messages.SERVICE_CLICKHOUSE_DEGRADE_TO_DB(
                    "get_monthly_collect_trend_service", ch_error
                )
            )
        try:
            return await self._spring_client.get_monthly_collect_trend(user_id)
        except Exception as e:
            self._logger.error(Messages.USER_COLLECT_TREND_FAILED(e))
            return {"total": 0, "daily_trends": []}

    async def get_user_profile_service(self, user_id: int) -> dict[str, Any]:
        """获取用户画像总览，优先读取两级缓存"""
        return await self._cached(
            self._stats_cache,
            str(user_id),
            lambda: self._load_user_profile(user_id),
        )

    async def _load_user_profile(self, user_id: int) -> dict[str, Any]:
        """回源获取用户画像总览（优先 ClickHouse ADS，降级为远程组装）"""
        try:
            return await self._user_mapper.get_user_profile(user_id)
        except Exception as ch_error:
            self._logger.warning(
                Messages.SERVICE_CLICKHOUSE_DEGRADE_TO_DB(
                    "get_user_profile_service", ch_error
                )
            )
        # 降级：并行调用 Spring 内部统计接口组装画像数据，文章数与总阅读量由同一接口返回
        (
            article_stats,
            total_likes_received,
            total_collects_received,
            total_followers,
        ) = await asyncio.gather(
            self._spring_client.get_user_article_stats(user_id),
            self._spring_client.get_user_total_likes(user_id),
            self._spring_client.get_user_total_collects(user_id),
            self._spring_client.get_user_total_followers(user_id),
        )
        stats: dict[str, int] = article_stats if isinstance(article_stats, dict) else {}
        return {
            "user_id": user_id,
            "user_name": "",
            "total_articles": int(stats.get("total") or 0),
            "total_views_received": int(stats.get("total_views") or 0),
            "total_likes_received": int(total_likes_received or 0),
            "total_collects_received": int(total_collects_received or 0),
            "total_followers": int(total_followers or 0),
            "total_likes_given": 0,
            "total_collects_given": 0,
            "total_comments": 0,
            "total_focus": 0,
            "last_active_time": None,
        }


@lru_cache
def get_user_service(
    spring_client: SpringClient,
    nestjs_client: NestjsClient,
    user_mapper: UserMapper,
    logger: LoggerProtocol,
    day_cache: UserDayCache,
    stats_cache: UserStatsCache,
    view_cache: UserViewCache,
) -> UserService:
    """获取 UserService 单例实例"""
    return UserService(
        spring_client,
        nestjs_client,
        user_mapper,
        logger,
        day_cache,
        stats_cache,
        view_cache,
    )
