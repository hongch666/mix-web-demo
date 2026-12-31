import strawberry
from strawberry import ID
from strawberry.types import Info

from app.internal.schemas import (
    ActionTrendResponse,
    ArticleViewDistributionResponse,
    AuthorFollowStatisticsResponse,
    UserFollowerResponse,
    UserProfileResponse,
)

from .graphqlAuth import IsSelfOrAdmin
from .graphqlContext import GraphqlContext
from .graphqlInputs import FollowerTrendInput, UserStatsInput
from .graphqlTypes import (
    ActionTrend,
    ArticleViewDistribution,
    AuthorFollowStatistics,
    UserFollowerTrend,
    UserStatsProfile,
)


@strawberry.type
class UserStatsTrends:
    user_id: strawberry.Private[int]

    @strawberry.field
    async def new_followers(
        self, info: Info[GraphqlContext, None], period: str = "day"
    ) -> UserFollowerTrend | None:
        period = FollowerTrendInput.model_validate({"period": period}).period
        result = await info.context.user.get_new_followers_service(self.user_id, period)
        return UserFollowerTrend.from_dto(UserFollowerResponse.model_validate(result))

    @strawberry.field
    async def article_view_distribution(
        self, info: Info[GraphqlContext, None]
    ) -> ArticleViewDistribution | None:
        result = await info.context.user.get_article_view_distribution_service(
            self.user_id
        )
        return ArticleViewDistribution.from_dto(
            ArticleViewDistributionResponse.model_validate(result)
        )

    @strawberry.field
    async def author_follow_statistics(
        self, info: Info[GraphqlContext, None]
    ) -> AuthorFollowStatistics | None:
        result = await info.context.user.get_author_follow_statistics_service(
            self.user_id
        )
        return AuthorFollowStatistics.from_dto(
            AuthorFollowStatisticsResponse.model_validate(result)
        )

    @strawberry.field
    async def monthly_comment_trend(
        self, info: Info[GraphqlContext, None]
    ) -> ActionTrend | None:
        result = await info.context.user.get_monthly_comment_trend_service(self.user_id)
        return ActionTrend.from_dto(ActionTrendResponse.model_validate(result))

    @strawberry.field
    async def monthly_like_trend(
        self, info: Info[GraphqlContext, None]
    ) -> ActionTrend | None:
        result = await info.context.user.get_monthly_like_trend_service(self.user_id)
        return ActionTrend.from_dto(ActionTrendResponse.model_validate(result))

    @strawberry.field
    async def monthly_collect_trend(
        self, info: Info[GraphqlContext, None]
    ) -> ActionTrend | None:
        result = await info.context.user.get_monthly_collect_trend_service(self.user_id)
        return ActionTrend.from_dto(ActionTrendResponse.model_validate(result))


@strawberry.type
class UserQueries:
    @strawberry.field(permission_classes=[IsSelfOrAdmin])
    async def user_stats_profile(
        self, info: Info[GraphqlContext, None], user_id: ID
    ) -> UserStatsProfile:
        params = UserStatsInput.model_validate({"user_id": user_id})
        result = await info.context.user.get_user_profile_service(params.user_id)
        return UserStatsProfile.from_dto(UserProfileResponse.model_validate(result))

    @strawberry.field(permission_classes=[IsSelfOrAdmin])
    async def user_stats_trends(self, user_id: ID) -> UserStatsTrends:
        params = UserStatsInput.model_validate({"user_id": user_id})
        return UserStatsTrends(user_id=params.user_id)
