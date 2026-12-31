import strawberry
from strawberry.types import Info

from app.internal.schemas import (
    ArticleStatisticsResponse,
    ArticleTop10Response,
    CategoryArticleCountResponse,
    MonthlyPublishCountResponse,
)

from .graphqlContext import GraphqlContext
from .graphqlTypes import (
    CategoryArticleCount,
    MonthlyPublishCount,
    SiteStatistics,
    TopArticle,
)


@strawberry.type
class SiteStatsOverview:
    """独立查询统计卡片，每个字段独占一个数据库会话"""

    @strawberry.field
    async def statistics(
        self, info: Info[GraphqlContext, None]
    ) -> SiteStatistics | None:
        async with info.context.session_factory() as db:
            result = await info.context.analyze.get_article_statistics_service_sf(db)
        return SiteStatistics.from_dto(ArticleStatisticsResponse.model_validate(result))

    @strawberry.field
    async def top10(self, info: Info[GraphqlContext, None]) -> list[TopArticle] | None:
        async with info.context.session_factory() as db:
            result = await info.context.analyze.get_top10_articles_service_sf(db)
        return [
            TopArticle.from_dto(
                ArticleTop10Response.model_validate(item), item.get("tags")
            )
            for item in result
        ]

    @strawberry.field
    async def by_category(
        self, info: Info[GraphqlContext, None]
    ) -> list[CategoryArticleCount] | None:
        async with info.context.session_factory() as db:
            result = await info.context.analyze.get_category_article_count_service_sf(
                db
            )
        return [
            CategoryArticleCount.from_dto(
                CategoryArticleCountResponse.model_validate(item)
            )
            for item in result
        ]

    @strawberry.field
    async def monthly(
        self, info: Info[GraphqlContext, None]
    ) -> list[MonthlyPublishCount] | None:
        async with info.context.session_factory() as db:
            result = await info.context.analyze.get_monthly_publish_count_service_sf(db)
        return [
            MonthlyPublishCount.from_dto(
                MonthlyPublishCountResponse.model_validate(item)
            )
            for item in result
        ]


@strawberry.type
class StatsQueries:
    @strawberry.field
    async def site_stats_overview(self) -> SiteStatsOverview:
        return SiteStatsOverview()

    @strawberry.field
    async def word_cloud_query(self, info: Info[GraphqlContext, None]) -> str:
        return await info.context.analyze.get_wordcloud_service_sf()
