from datetime import date

import strawberry
from strawberry import ID

from app.internal.schemas import (
    ActionTrendResponse,
    AiChatModelMetadata,
    ArticleStatisticsResponse,
    ArticleTop10Response,
    ArticleViewDistributionResponse,
    ArticleViewItem,
    AuthorFollowStatisticsResponse,
    AuthorFollowWeek,
    CategoryArticleCountResponse,
    MonthlyPublishCountResponse,
    UserFollowerResponse,
    UserProfileResponse,
    UserTimelineItem,
)


@strawberry.type
class SiteStatistics:
    total_views: int
    total_articles: int
    total_users: int
    avg_views: float
    total_likes: int
    average_likes: float
    total_collects: int
    average_collects: float

    @classmethod
    def from_dto(cls, item: ArticleStatisticsResponse) -> "SiteStatistics":
        return cls(
            total_views=item.total_views,
            total_articles=item.total_articles,
            total_users=item.active_authors,
            avg_views=item.average_views,
            total_likes=item.total_likes,
            average_likes=item.average_likes,
            total_collects=item.total_collects,
            average_collects=item.average_collects,
        )


@strawberry.type
class TopArticle:
    id: ID
    title: str
    user_id: ID
    username: str | None
    tags: str | None
    views: int
    likes: int | None
    collects: int | None
    create_at: str | None
    update_at: str | None

    @classmethod
    def from_dto(cls, item: ArticleTop10Response, tags: str | None) -> "TopArticle":
        return cls(
            id=ID(str(item.id)),
            title=item.title,
            user_id=ID(str(item.user_id)),
            username=item.username,
            tags=tags,
            views=item.views,
            likes=item.likes,
            collects=item.collects,
            create_at=item.create_at,
            update_at=item.update_at,
        )


@strawberry.type
class CategoryArticleCount:
    id: ID
    name: str
    value: int

    @classmethod
    def from_dto(cls, item: CategoryArticleCountResponse) -> "CategoryArticleCount":
        return cls(
            id=ID(str(item.category_id)),
            name=item.category_name,
            value=item.article_count,
        )


@strawberry.type
class MonthlyPublishCount:
    month: str
    count: int

    @classmethod
    def from_dto(cls, item: MonthlyPublishCountResponse) -> "MonthlyPublishCount":
        return cls(
            month=item.year_month,
            count=item.count,
        )


@strawberry.type
class UserTimeline:
    date: str | None
    month: str | None
    year: str | None
    count: int

    @classmethod
    def from_dto(cls, item: UserTimelineItem) -> "UserTimeline":
        return cls(
            date=item.date,
            month=item.month,
            year=item.year,
            count=item.count,
        )


@strawberry.type
class UserFollowerTrend:
    period: str
    timeline: list[UserTimeline]

    @classmethod
    def from_dto(cls, item: UserFollowerResponse) -> "UserFollowerTrend":
        return cls(
            period=item.period,
            timeline=[UserTimeline.from_dto(value) for value in item.timeline],
        )


@strawberry.type
class ArticleView:
    article_id: ID
    title: str | None
    views: int

    @classmethod
    def from_dto(cls, item: ArticleViewItem) -> "ArticleView":
        return cls(
            article_id=ID(str(item.article_id)),
            title=item.title,
            views=item.views,
        )


@strawberry.type
class ArticleViewDistribution:
    total_views: int
    articles: list[ArticleView]

    @classmethod
    def from_dto(
        cls, item: ArticleViewDistributionResponse
    ) -> "ArticleViewDistribution":
        return cls(
            total_views=item.total_views,
            articles=[ArticleView.from_dto(value) for value in item.articles],
        )


@strawberry.type
class AuthorFollowPeriod:
    start_date: date
    end_date: date
    count: int

    @classmethod
    def from_dto(cls, item: AuthorFollowWeek) -> "AuthorFollowPeriod":
        return cls(
            start_date=item.startDate,
            end_date=item.endDate,
            count=item.count,
        )


@strawberry.type
class AuthorFollowStatistics:
    total_authors: int
    new_active_follows: int
    weekly_new_active_follows: list[AuthorFollowPeriod]

    @classmethod
    def from_dto(cls, item: AuthorFollowStatisticsResponse) -> "AuthorFollowStatistics":
        return cls(
            total_authors=item.totalAuthors,
            new_active_follows=item.newActiveFollows,
            weekly_new_active_follows=[
                AuthorFollowPeriod.from_dto(value)
                for value in item.weeklyNewActiveFollows
            ],
        )


@strawberry.type
class ActionTrend:
    total: int
    daily_trends: list[UserTimeline]

    @classmethod
    def from_dto(cls, item: ActionTrendResponse) -> "ActionTrend":
        return cls(
            total=item.total,
            daily_trends=[UserTimeline.from_dto(value) for value in item.daily_trends],
        )


@strawberry.type
class UserStatsProfile:
    user_id: ID
    user_name: str
    total_articles: int
    total_views_received: int
    total_likes_received: int
    total_collects_received: int
    total_followers: int
    total_likes_given: int
    total_collects_given: int
    total_comments: int
    total_focus: int
    last_active_time: str | None

    @classmethod
    def from_dto(cls, item: UserProfileResponse) -> "UserStatsProfile":
        return cls(
            user_id=ID(str(item.user_id)),
            user_name=item.user_name,
            total_articles=item.total_articles,
            total_views_received=item.total_views_received,
            total_likes_received=item.total_likes_received,
            total_collects_received=item.total_collects_received,
            total_followers=item.total_followers,
            total_likes_given=item.total_likes_given,
            total_collects_given=item.total_collects_given,
            total_comments=item.total_comments,
            total_focus=item.total_focus,
            last_active_time=item.last_active_time,
        )


@strawberry.type
class ChatModelMetadata:
    service_key: str
    user_id: ID
    name: str
    img: str | None

    @classmethod
    def from_dto(cls, item: AiChatModelMetadata) -> "ChatModelMetadata":
        return cls(
            service_key=item.service_key,
            user_id=ID(str(item.user_id)),
            name=item.name,
            img=item.img,
        )
