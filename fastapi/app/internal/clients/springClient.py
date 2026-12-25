from functools import lru_cache, partial
from typing import Any, Optional, cast

from google.protobuf.message import Message

from app.core.client import (
    GrpcInternalClient,
    build_request,
    call_remote_service,
    get_grpc_internal_client,
)
from app.core.config import load_config
from app.internal.rpc.spring import (
    articlePb2 as spring_article_pb,
    categoryPb2 as spring_category_pb,
    collectPb2 as spring_collect_pb,
    commentPb2 as spring_comment_pb,
    focusPb2 as spring_focus_pb,
    likePb2 as spring_like_pb,
    sqltoolsPb2 as spring_sqltools_pb,
    userPb2 as spring_user_pb,
    warehousePb2 as spring_warehouse_pb,
)


def _batch_sync_timeout_seconds() -> float:
    """读取 remote_call.timeout（HTTP 兜底未显式传 timeout 时的实际取值，默认 30 秒）作为批量同步 RPC 超时"""
    config: dict[str, Any] = load_config("remote_call") or {}
    return float(config.get("timeout", 30.0))


class SpringClient:
    """Spring 服务客户端，提供业务数据查询和数仓同步能力，支持 gRPC 优先与只读接口 HTTP 回退"""

    SERVICE_NAME: str = "spring"

    def __init__(self, grpc_client: GrpcInternalClient | None = None) -> None:
        """注入可选的 gRPC 内部客户端底座，未注入或关闭开关时保持原纯 HTTP 调用行为"""
        self._grpc_client: Optional[GrpcInternalClient] = grpc_client

    async def sync_warehouse_data(
        self,
        resource: str,
        updated_after: str,
        page: int = 1,
        size: int = 1000,
    ) -> dict[str, Any]:
        """通过 Spring 内部接口分页获取数仓源数据"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.warehouse.WarehouseInternalService/SyncWarehouse",
                build_request(
                    spring_warehouse_pb.SyncWarehouseRequest,
                    {
                        "resource": resource,
                        "updatedAfter": updated_after,
                        "updated_after": updated_after,
                        "page": page,
                        "size": size,
                    },
                ),
                idempotent=True,
                timeout_seconds=_batch_sync_timeout_seconds(),
                fallback_http=partial(
                    self._sync_warehouse_data_http,
                    resource,
                    updated_after,
                    page,
                    size,
                ),
                fallback_path=f"GET /warehouse/internal/sync/{resource}",
            )
        else:
            data = await self._sync_warehouse_data_http(
                resource, updated_after, page, size
            )
        return data or {}

    async def get_articles_by_ids(self, ids: list[int]) -> list[dict[str, Any]]:
        """批量查询文章"""
        if not ids:
            return []
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.article.ArticleInternalService/GetArticlesByIds",
                build_request(
                    spring_article_pb.GetArticlesByIdsRequest, body={"ids": ids}
                ),
                idempotent=True,
                fallback_http=partial(self._get_articles_by_ids_http, ids),
                fallback_path="POST /articles/internal/batch",
            )
        else:
            data = await self._get_articles_by_ids_http(ids)
        return data if data is not None else []

    async def get_users_by_ids(self, ids: list[int]) -> list[dict[str, Any]]:
        """批量查询用户"""
        if not ids:
            return []
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.user.UserInternalService/GetUsersByIds",
                build_request(spring_user_pb.GetUsersByIdsRequest, body={"ids": ids}),
                idempotent=True,
                fallback_http=partial(self._get_users_by_ids_http, ids),
                fallback_path="POST /users/internal/batch",
            )
        else:
            data = await self._get_users_by_ids_http(ids)
        return data if data is not None else []

    async def get_ai_users(self) -> list[dict[str, Any]]:
        """获取 role 为 ai 的用户列表，供 AI 评论按用户名解析评论作者"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.user.UserInternalService/GetAllAiUsers",
                spring_user_pb.GetAllAiUsersRequest(),
                idempotent=True,
                fallback_http=self._get_ai_users_http,
                fallback_path="GET /users/internal/ai",
            )
        else:
            data = await self._get_ai_users_http()
        payload: dict[str, Any] = data if isinstance(data, dict) else {}
        return payload.get("list") or []

    async def create_ai_user(self, profile: dict[str, Any]) -> dict[str, Any]:
        """创建 AI 用户（非幂等写接口，gRPC 失败不自动回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            return await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.user.UserInternalService/CreateAiUser",
                build_request(spring_user_pb.CreateAiUserRequest, body=profile),
                idempotent=False,
            )
        return await self._create_ai_user_http(profile)

    async def update_ai_user(self, user_id: int, profile: dict[str, Any]) -> None:
        """更新 AI 用户资料（非幂等写接口，gRPC 失败不自动回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.user.UserInternalService/UpdateAiUser",
                build_request(
                    spring_user_pb.UpdateAiUserRequest,
                    {"id": user_id, "user_id": user_id},
                    body=profile,
                ),
                idempotent=False,
            )
            return
        await self._update_ai_user_http(user_id, profile)

    async def replace_ai_comments(
        self, article_id: int, comments: list[dict[str, Any]]
    ) -> None:
        """替换文章 AI 评论（非幂等写接口，gRPC 失败不自动回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.comment.CommentInternalService/ReplaceAiComments",
                build_request(
                    spring_comment_pb.ReplaceAiCommentsRequest,
                    {"articleId": article_id, "article_id": article_id},
                    body={"comments": comments},
                ),
                idempotent=False,
            )
            return
        await self._replace_ai_comments_http(article_id, comments)

    async def is_admin_user(self, user_id: int) -> bool:
        """判断指定用户是否为管理员"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.user.UserInternalService/IsAdminUser",
                build_request(
                    spring_user_pb.IsAdminUserRequest,
                    {"id": user_id, "user_id": user_id},
                ),
                idempotent=True,
                fallback_http=partial(self._is_admin_user_http, user_id),
                fallback_path=f"GET /users/internal/is-admin/{user_id}",
            )
        else:
            data = await self._is_admin_user_http(user_id)
        return bool(data)

    async def get_categories_by_ids(self, ids: list[int]) -> list[dict[str, Any]]:
        """批量查询分类"""
        if not ids:
            return []
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.category.CategoryInternalService/GetCategoriesByIds",
                build_request(
                    spring_category_pb.GetCategoriesByIdsRequest, body={"ids": ids}
                ),
                idempotent=True,
                fallback_http=partial(self._get_categories_by_ids_http, ids),
                fallback_path="POST /category/internal/batch",
            )
        else:
            data = await self._get_categories_by_ids_http(ids)
        return data if data is not None else []

    async def get_sub_categories_by_ids(self, ids: list[int]) -> list[dict[str, Any]]:
        """批量查询子分类"""
        if not ids:
            return []
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.category.CategoryInternalService/GetSubCategoriesByIds",
                build_request(
                    spring_category_pb.GetSubCategoriesByIdsRequest, body={"ids": ids}
                ),
                idempotent=True,
                fallback_http=partial(self._get_sub_categories_by_ids_http, ids),
                fallback_path="POST /category/internal/sub/batch",
            )
        else:
            data = await self._get_sub_categories_by_ids_http(ids)
        return data if data is not None else []

    async def get_all_categories(self) -> list[dict[str, Any]]:
        """获取所有分类"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.category.CategoryInternalService/GetAllCategories",
                spring_category_pb.GetAllCategoriesRequest(),
                idempotent=True,
                fallback_http=self._get_all_categories_http,
                fallback_path="GET /category/internal/all",
            )
        else:
            data = await self._get_all_categories_http()
        return data if data is not None else []

    async def get_subcategories_with_parent(self) -> list[dict[str, Any]]:
        """获取所有子分类及对应的父分类信息"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.category.CategoryInternalService/GetSubCategoriesWithParent",
                spring_category_pb.GetSubCategoriesWithParentRequest(),
                idempotent=True,
                fallback_http=self._get_subcategories_with_parent_http,
                fallback_path="GET /category/internal/sub/with-parent",
            )
        else:
            data = await self._get_subcategories_with_parent_http()
        return data if data is not None else []

    async def get_category_reference_by_sub_category_id(
        self, sub_category_id: int
    ) -> Optional[dict[str, Any]]:
        """根据子分类ID获取权威参考文本"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.category.CategoryInternalService/GetCategoryReferenceBySubCategoryId",
                build_request(
                    spring_category_pb.GetCategoryReferenceBySubCategoryIdRequest,
                    {
                        "sub_category_id": sub_category_id,
                        "subCategoryId": sub_category_id,
                    },
                ),
                idempotent=True,
                fallback_http=partial(
                    self._get_category_reference_by_sub_category_id_http,
                    sub_category_id,
                ),
                fallback_path=(
                    f"GET /category/internal/reference/sub/{sub_category_id}"
                ),
            )
        else:
            data = await self._get_category_reference_by_sub_category_id_http(
                sub_category_id
            )
        return data

    async def get_published_articles(
        self, page: int = 1, size: int = 10, timeout: Optional[int] = None
    ) -> dict[str, Any]:
        """分页获取已发布文章列表"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.article.ArticleInternalService/GetPublishedArticles",
                build_request(
                    spring_article_pb.GetPublishedArticlesRequest,
                    {"page": page, "size": size},
                ),
                idempotent=True,
                timeout_seconds=timeout,
                fallback_http=partial(
                    self._get_published_articles_http, page, size, timeout
                ),
                fallback_path="GET /articles/internal/list",
            )
        else:
            data = await self._get_published_articles_http(page, size, timeout)
        payload: dict[str, Any] = data if isinstance(data, dict) else {}
        return {
            "total": int(payload.get("total") or 0),
            "records": payload.get("list") or payload.get("records") or [],
        }

    async def get_total_views(self) -> int:
        """获取所有文章的总阅读量"""
        return await self._call_int_rpc(
            "/spring.article.ArticleInternalService/GetTotalViews",
            self._get_total_views_http,
            "GET /articles/internal/statistics/total-views",
        )

    async def get_total_articles(self) -> int:
        """获取文章总数"""
        return await self._call_int_rpc(
            "/spring.article.ArticleInternalService/GetTotalArticles",
            self._get_total_articles_http,
            "GET /articles/internal/statistics/total",
        )

    async def get_active_authors(self) -> int:
        """获取活跃作者数"""
        return await self._call_int_rpc(
            "/spring.article.ArticleInternalService/GetActiveAuthors",
            self._get_active_authors_http,
            "GET /articles/internal/statistics/active-authors",
        )

    async def get_average_views(self) -> float:
        """获取平均阅读次数"""
        return await self._call_float_rpc(
            "/spring.article.ArticleInternalService/GetAverageViews",
            self._get_average_views_http,
            "GET /articles/internal/statistics/average-views",
        )

    async def get_articles_for_excel_export(self) -> list[dict[str, Any]]:
        """获取导出Excel所需文章数据"""
        return await self._call_list_rpc(
            "/spring.article.ArticleInternalService/GetArticlesForExcelExport",
            self._get_articles_for_excel_export_http,
            "GET /articles/internal/statistics/excel-export",
        )

    async def get_top10_articles(self) -> list[dict[str, Any]]:
        """获取Top10文章（按阅读量降序）"""
        return await self._call_list_rpc(
            "/spring.article.ArticleInternalService/GetTop10Articles",
            self._get_top10_articles_http,
            "GET /articles/internal/statistics/top10",
        )

    async def get_category_article_count(self) -> list[dict[str, Any]]:
        """获取按子分类统计的文章数量"""
        return await self._call_list_rpc(
            "/spring.article.ArticleInternalService/GetCategoryArticleCount",
            self._get_category_article_count_http,
            "GET /articles/internal/statistics/category-count",
        )

    async def get_monthly_publish_count(self) -> list[dict[str, Any]]:
        """获取全部月份文章发布数量统计"""
        return await self._call_list_rpc(
            "/spring.article.ArticleInternalService/GetMonthlyPublishCount",
            self._get_monthly_publish_count_http,
            "GET /articles/internal/statistics/monthly-publish-count",
        )

    async def get_total_likes(self) -> int:
        """获取所有文章的总点赞数"""
        return await self._call_int_rpc(
            "/spring.like.ArticleLikeInternalService/GetTotalLikes",
            self._get_total_likes_http,
            "GET /likes/internal/statistics/total",
        )

    async def get_average_likes(self) -> float:
        """获取每篇文章的平均点赞数"""
        return await self._call_float_rpc(
            "/spring.like.ArticleLikeInternalService/GetAverageLikes",
            self._get_average_likes_http,
            "GET /likes/internal/statistics/average",
        )

    async def get_monthly_like_trend(self, user_id: int) -> dict[str, Any]:
        """获取用户本月点赞的趋势"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.like.ArticleLikeInternalService/GetMonthlyLikeTrend",
                build_request(
                    spring_like_pb.GetMonthlyLikeTrendRequest,
                    {"user_id": user_id, "userId": user_id},
                ),
                idempotent=True,
                fallback_http=partial(self._get_monthly_like_trend_http, user_id),
                fallback_path=(
                    f"GET /likes/internal/statistics/monthly-trend/{user_id}"
                ),
            )
        else:
            data = await self._get_monthly_like_trend_http(user_id)
        return data if isinstance(data, dict) else {"total": 0, "daily_trends": []}

    async def get_total_collects(self) -> int:
        """获取所有文章的总收藏数"""
        return await self._call_int_rpc(
            "/spring.collect.ArticleCollectInternalService/GetTotalCollects",
            self._get_total_collects_http,
            "GET /collects/internal/statistics/total",
        )

    async def get_average_collects(self) -> float:
        """获取每篇文章的平均收藏数"""
        return await self._call_float_rpc(
            "/spring.collect.ArticleCollectInternalService/GetAverageCollects",
            self._get_average_collects_http,
            "GET /collects/internal/statistics/average",
        )

    async def get_monthly_collect_trend(self, user_id: int) -> dict[str, Any]:
        """获取用户本月收藏的趋势"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.collect.ArticleCollectInternalService/GetMonthlyCollectTrend",
                build_request(
                    spring_collect_pb.GetMonthlyCollectTrendRequest,
                    {"user_id": user_id, "userId": user_id},
                ),
                idempotent=True,
                fallback_http=partial(self._get_monthly_collect_trend_http, user_id),
                fallback_path=(
                    f"GET /collects/internal/statistics/monthly-trend/{user_id}"
                ),
            )
        else:
            data = await self._get_monthly_collect_trend_http(user_id)
        return data if isinstance(data, dict) else {"total": 0, "daily_trends": []}

    async def get_followers_in_period(
        self, user_id: int, start_date: str, end_date: str
    ) -> int:
        """获取指定时间段内的新增粉丝数"""
        params = {
            "user_id": user_id,
            "userId": user_id,
            "start_date": start_date,
            "end_date": end_date,
        }
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.focus.FocusInternalService/GetFollowersInPeriod",
                build_request(spring_focus_pb.GetFollowersInPeriodRequest, params),
                idempotent=True,
                fallback_http=partial(
                    self._get_followers_in_period_http,
                    user_id,
                    start_date,
                    end_date,
                ),
                fallback_path=(
                    f"GET /focus/internal/statistics/followers-in-period/{user_id}"
                ),
            )
        else:
            data = await self._get_followers_in_period_http(
                user_id, start_date, end_date
            )
        return int(data or 0)

    async def get_author_follow_statistics(
        self, user_id: int, as_of: str
    ) -> dict[str, Any]:
        """获取用户当前关注总数及截至指定日期的四周关注统计"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.focus.FocusInternalService/GetAuthorFollowStatistics",
                build_request(
                    spring_focus_pb.GetAuthorFollowStatisticsRequest,
                    {"user_id": user_id, "userId": user_id, "as_of": as_of},
                ),
                idempotent=True,
                fallback_http=partial(
                    self._get_author_follow_statistics_http, user_id, as_of
                ),
                fallback_path=(
                    f"GET /focus/internal/statistics/author-follows/{user_id}"
                ),
            )
        else:
            data = await self._get_author_follow_statistics_http(user_id, as_of)
        return data

    async def get_user_article_stats(self, user_id: int) -> dict[str, int]:
        """统计用户已发布文章数与总阅读量"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.article.ArticleInternalService/GetUserArticleStats",
                build_request(
                    spring_article_pb.GetUserArticleStatsRequest,
                    {"user_id": user_id, "userId": user_id},
                ),
                idempotent=True,
                fallback_http=partial(self._get_user_article_stats_http, user_id),
                fallback_path=f"GET /articles/internal/statistics/user/{user_id}",
            )
        else:
            data = await self._get_user_article_stats_http(user_id)
        payload: dict[str, Any] = data if isinstance(data, dict) else {}
        return {
            "total": int(payload.get("total") or 0),
            "total_views": int(payload.get("total_views") or 0),
        }

    async def get_user_total_likes(self, user_id: int) -> int:
        """获取用户的点赞记录总数"""
        return await self._call_user_int_rpc(
            "/spring.like.ArticleLikeInternalService/GetUserTotalLikes",
            spring_like_pb.GetUserTotalLikesRequest,
            user_id,
            partial(self._get_user_total_likes_http, user_id),
            f"GET /likes/internal/statistics/user/{user_id}",
        )

    async def get_user_received_likes(self, user_id: int) -> int:
        """获取用户已发布文章收到的点赞总数"""
        return await self._call_user_int_rpc(
            "/spring.like.ArticleLikeInternalService/GetAuthorReceivedLikes",
            spring_like_pb.GetAuthorReceivedLikesRequest,
            user_id,
            partial(self._get_user_received_likes_http, user_id),
            f"GET /likes/internal/statistics/author/{user_id}",
        )

    async def get_user_total_collects(self, user_id: int) -> int:
        """获取用户的收藏记录总数"""
        return await self._call_user_int_rpc(
            "/spring.collect.ArticleCollectInternalService/GetUserTotalCollects",
            spring_collect_pb.GetUserTotalCollectsRequest,
            user_id,
            partial(self._get_user_total_collects_http, user_id),
            f"GET /collects/internal/statistics/user/{user_id}",
        )

    async def get_user_received_collects(self, user_id: int) -> int:
        """获取用户已发布文章收到的收藏总数"""
        return await self._call_user_int_rpc(
            "/spring.collect.ArticleCollectInternalService/GetAuthorReceivedCollects",
            spring_collect_pb.GetAuthorReceivedCollectsRequest,
            user_id,
            partial(self._get_user_received_collects_http, user_id),
            f"GET /collects/internal/statistics/author/{user_id}",
        )

    async def get_user_total_comments(self, user_id: int) -> int:
        """获取用户发表的评论总数"""
        return await self._call_user_int_rpc(
            "/spring.comment.CommentInternalService/GetUserTotalComments",
            spring_comment_pb.GetUserTotalCommentsRequest,
            user_id,
            partial(self._get_user_total_comments_http, user_id),
            f"GET /comments/internal/statistics/user/{user_id}",
        )

    async def get_user_total_followers(self, user_id: int) -> int:
        """获取用户的粉丝数"""
        return await self._call_user_int_rpc(
            "/spring.focus.FocusInternalService/GetUserFollowerCount",
            spring_focus_pb.GetUserFollowerCountRequest,
            user_id,
            partial(self._get_user_total_followers_http, user_id),
            f"GET /focus/internal/statistics/follower/{user_id}",
        )

    async def get_ai_comments_num_by_article_id(self, article_id: int) -> int:
        """获取文章的AI评论数"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.comment.CommentInternalService/GetAiCommentCount",
                build_request(
                    spring_comment_pb.GetAiCommentCountRequest,
                    {"article_id": article_id, "articleId": article_id},
                ),
                idempotent=True,
                fallback_http=partial(
                    self._get_ai_comments_num_by_article_id_http, article_id
                ),
                fallback_path=(
                    f"GET /comments/internal/statistics/ai-count/{article_id}"
                ),
            )
        else:
            data = await self._get_ai_comments_num_by_article_id_http(article_id)
        return int(data if data is not None else 0)

    async def delete_ai_comments_by_article_id(self, article_id: int) -> None:
        """删除文章的AI评论（写接口，gRPC 失败不回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.comment.CommentInternalService/DeleteAiComments",
                build_request(
                    spring_comment_pb.DeleteAiCommentsRequest,
                    {"article_id": article_id, "articleId": article_id},
                ),
                idempotent=False,
            )
            return
        await self._delete_ai_comments_by_article_id_http(article_id)

    async def get_monthly_comment_trend(self, user_id: int) -> dict[str, Any]:
        """获取用户本月评论的趋势"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.comment.CommentInternalService/GetMonthlyCommentTrend",
                build_request(
                    spring_comment_pb.GetMonthlyCommentTrendRequest,
                    {"user_id": user_id, "userId": user_id},
                ),
                idempotent=True,
                fallback_http=partial(self._get_monthly_comment_trend_http, user_id),
                fallback_path=(
                    f"GET /comments/internal/statistics/monthly-trend/{user_id}"
                ),
            )
        else:
            data = await self._get_monthly_comment_trend_http(user_id)
        return data if isinstance(data, dict) else {"total": 0, "daily_trends": []}

    async def create_comment(self, comment_data: dict[str, Any]) -> dict[str, Any]:
        """创建评论（非幂等写接口，gRPC 失败不回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.comment.CommentInternalService/CreateComment",
                build_request(
                    spring_comment_pb.CreateCommentRequest, body=comment_data
                ),
                idempotent=False,
            )
        else:
            data = await self._create_comment_http(comment_data)
        return data if isinstance(data, dict) else {}

    async def get_comments_by_ids(self, ids: list[int]) -> list[dict[str, Any]]:
        """批量查询评论关联关系，供精确同步使用"""
        if not ids:
            return []
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.comment.CommentInternalService/GetCommentsByIds",
                build_request(
                    spring_comment_pb.GetCommentsByIdsRequest, body={"ids": ids}
                ),
                idempotent=True,
                fallback_http=partial(self._get_comments_by_ids_http, ids),
                fallback_path="POST /comments/internal/batch",
            )
        else:
            data = await self._get_comments_by_ids_http(ids)
        return data if data is not None else []

    async def get_neo4j_sync_users(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取用户表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.user.UserInternalService/GetNeo4jSyncUsers",
            spring_user_pb.GetNeo4jSyncUsersRequest,
            updated_after,
            timeout,
            partial(self._get_neo4j_sync_users_http, updated_after, timeout),
            "GET /users/internal/neo4j-sync",
        )

    async def get_neo4j_sync_categories(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取分类表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.category.CategoryInternalService/GetNeo4jSyncCategories",
            spring_category_pb.GetNeo4jSyncCategoriesRequest,
            updated_after,
            timeout,
            partial(self._get_neo4j_sync_categories_http, updated_after, timeout),
            "GET /category/internal/neo4j-sync",
        )

    async def get_neo4j_sync_sub_categories(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取子分类表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.category.CategoryInternalService/GetNeo4jSyncSubCategories",
            spring_category_pb.GetNeo4jSyncSubCategoriesRequest,
            updated_after,
            timeout,
            partial(
                self._get_neo4j_sync_sub_categories_http,
                updated_after,
                timeout,
            ),
            "GET /category/internal/sub/neo4j-sync",
        )

    async def get_neo4j_sync_articles(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取文章表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.article.ArticleInternalService/GetNeo4jSyncArticles",
            spring_article_pb.GetNeo4jSyncArticlesRequest,
            updated_after,
            timeout,
            partial(self._get_neo4j_sync_articles_http, updated_after, timeout),
            "GET /articles/internal/neo4j-sync",
        )

    async def get_neo4j_sync_likes(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取点赞表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.like.ArticleLikeInternalService/GetNeo4jSyncLikes",
            spring_like_pb.GetNeo4jSyncLikesRequest,
            updated_after,
            timeout,
            partial(self._get_neo4j_sync_likes_http, updated_after, timeout),
            "GET /likes/internal/neo4j-sync",
        )

    async def get_neo4j_sync_collects(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取收藏表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.collect.ArticleCollectInternalService/GetNeo4jSyncCollects",
            spring_collect_pb.GetNeo4jSyncCollectsRequest,
            updated_after,
            timeout,
            partial(self._get_neo4j_sync_collects_http, updated_after, timeout),
            "GET /collects/internal/neo4j-sync",
        )

    async def get_neo4j_sync_comments(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取评论表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.comment.CommentInternalService/GetNeo4jSyncComments",
            spring_comment_pb.GetNeo4jSyncCommentsRequest,
            updated_after,
            timeout,
            partial(self._get_neo4j_sync_comments_http, updated_after, timeout),
            "GET /comments/internal/neo4j-sync",
        )

    async def get_neo4j_sync_focus(
        self, updated_after: Optional[str] = None, timeout: Optional[int] = None
    ) -> list[dict[str, Any]]:
        """获取关注表数据用于Neo4j同步"""
        return await self._call_neo4j_rpc(
            "/spring.focus.FocusInternalService/GetNeo4jSyncFocus",
            spring_focus_pb.GetNeo4jSyncFocusRequest,
            updated_after,
            timeout,
            partial(self._get_neo4j_sync_focus_http, updated_after, timeout),
            "GET /focus/internal/neo4j-sync",
        )

    async def get_tables(self, table: Optional[str] = None) -> list[dict[str, Any]]:
        """获取 MySQL 表结构信息"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.sqltools.SqlToolsInternalService/GetTables",
                build_request(
                    spring_sqltools_pb.GetTablesRequest,
                    {"table": table} if table else None,
                ),
                idempotent=True,
                fallback_http=partial(self._get_tables_http, table),
                fallback_path="GET /sql-tools/internal/tables",
            )
        else:
            data = await self._get_tables_http(table)
        return data if data is not None else []

    async def execute_query(
        self, query: str, params: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        """执行只读参数化 SQL 查询（服务端只读白名单校验，瞬时故障允许回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/spring.sqltools.SqlToolsInternalService/ExecuteQuery",
                build_request(
                    spring_sqltools_pb.ExecuteQueryRequest,
                    body={"query": query, "params": params or {}},
                ),
                idempotent=True,
                fallback_http=partial(self._execute_query_http, query, params),
                fallback_path="POST /sql-tools/internal/query",
            )
        else:
            data = await self._execute_query_http(query, params)
        return data if isinstance(data, dict) else {}

    async def _call_list_rpc(
        self,
        full_method: str,
        http_loader: Any,
        fallback_path: str,
    ) -> list[dict[str, Any]]:
        """复用无参列表类 RPC 的 gRPC 优先分支与 HTTP 兜底"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            req_cls: type[Message] = self._request_cls_for(full_method)
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                full_method,
                req_cls(),
                idempotent=True,
                fallback_http=http_loader,
                fallback_path=fallback_path,
            )
        else:
            data = await http_loader()
        return data if data is not None else []

    async def _call_int_rpc(
        self,
        full_method: str,
        http_loader: Any,
        fallback_path: str,
    ) -> int:
        """复用无参整数统计类 RPC 的 gRPC 优先分支与 HTTP 兜底"""
        data: Any = await self._call_scalar_rpc(full_method, http_loader, fallback_path)
        return int(data if data is not None else 0)

    async def _call_float_rpc(
        self,
        full_method: str,
        http_loader: Any,
        fallback_path: str,
    ) -> float:
        """复用无参浮点均值类 RPC 的 gRPC 优先分支与 HTTP 兜底"""
        data: Any = await self._call_scalar_rpc(full_method, http_loader, fallback_path)
        return float(data if data is not None else 0.0)

    async def _call_scalar_rpc(
        self,
        full_method: str,
        http_loader: Any,
        fallback_path: str,
    ) -> Any:
        """复用无参标量类 RPC 的 gRPC 优先调用"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            req_cls: type[Message] = self._request_cls_for(full_method)
            return await self._grpc_client.call(
                self.SERVICE_NAME,
                full_method,
                req_cls(),
                idempotent=True,
                fallback_http=http_loader,
                fallback_path=fallback_path,
            )
        return await http_loader()

    async def _call_user_int_rpc(
        self,
        full_method: str,
        req_cls: type[Message],
        user_id: int,
        http_loader: Any,
        fallback_path: str,
    ) -> int:
        """复用按 user_id 查询整数统计类 RPC 的 gRPC 优先分支与 HTTP 兜底"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                full_method,
                build_request(req_cls, {"user_id": user_id, "userId": user_id}),
                idempotent=True,
                fallback_http=http_loader,
                fallback_path=fallback_path,
            )
        else:
            data = await http_loader()
        return int(data or 0)

    async def _call_neo4j_rpc(
        self,
        full_method: str,
        req_cls: type[Message],
        updated_after: Optional[str],
        timeout: Optional[int],
        http_loader: Any,
        fallback_path: str,
    ) -> list[dict[str, Any]]:
        """复用 Neo4j 增量游标同步查询 RPC 的 gRPC 优先分支与超时透传"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            params = {"updated_after": updated_after} if updated_after else {}
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                full_method,
                build_request(req_cls, params),
                idempotent=True,
                timeout_seconds=timeout,
                fallback_http=http_loader,
                fallback_path=fallback_path,
            )
        else:
            data = await http_loader()
        return data if data is not None else []

    @staticmethod
    def _request_cls_for(full_method: str) -> type[Message]:
        """按 RPC 全路径在已导入的 Spring pb 模块中查找对应 Request 消息类"""
        service_part: str = full_method.split("/", 2)[1]
        domain: str = service_part.split(".", 2)[1]
        rpc_name: str = full_method.rsplit("/", 1)[1]
        module_map: dict[str, Any] = {
            "article": spring_article_pb,
            "user": spring_user_pb,
            "category": spring_category_pb,
            "like": spring_like_pb,
            "collect": spring_collect_pb,
        }
        return cast(type[Message], getattr(module_map[domain], f"{rpc_name}Request"))

    async def _sync_warehouse_data_http(
        self, resource: str, updated_after: str, page: int, size: int
    ) -> Any:
        """通过原 HTTP 接口分页查询数仓源数据并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/warehouse/internal/sync/{resource}",
            method="GET",
            params={
                "updatedAfter": updated_after,
                "page": page,
                "size": size,
            },
        )
        return result.get("data")

    async def _get_articles_by_ids_http(self, ids: list[int]) -> Any:
        """通过原 HTTP 接口批量查询文章并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/batch",
            method="POST",
            json={"ids": ids},
        )
        return result.get("data", [])

    async def _get_users_by_ids_http(self, ids: list[int]) -> Any:
        """通过原 HTTP 接口批量查询用户并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/users/internal/batch",
            method="POST",
            json={"ids": ids},
        )
        return result.get("data", [])

    async def _get_ai_users_http(self) -> Any:
        """通过原 HTTP 接口查询 AI 用户并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/users/internal/ai",
            method="GET",
        )
        return result.get("data")

    async def _create_ai_user_http(self, profile: dict[str, Any]) -> Any:
        """通过原 HTTP 接口创建 AI 用户并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/users/internal/ai",
            method="POST",
            json=profile,
        )
        return result["data"]

    async def _update_ai_user_http(self, user_id: int, profile: dict[str, Any]) -> None:
        """通过原 HTTP 接口更新 AI 用户资料"""
        await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/users/internal/ai/{user_id}",
            method="PUT",
            json=profile,
        )

    async def _replace_ai_comments_http(
        self, article_id: int, comments: list[dict[str, Any]]
    ) -> None:
        """通过原 HTTP 接口替换文章 AI 评论"""
        await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/comments/internal/ai/replace/{article_id}",
            method="POST",
            json={"comments": comments},
        )

    async def _is_admin_user_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口判断管理员并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/users/internal/is-admin/{user_id}",
            method="GET",
        )
        return result.get("data", False)

    async def _get_categories_by_ids_http(self, ids: list[int]) -> Any:
        """通过原 HTTP 接口批量查询分类并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/category/internal/batch",
            method="POST",
            json={"ids": ids},
        )
        return result.get("data", [])

    async def _get_sub_categories_by_ids_http(self, ids: list[int]) -> Any:
        """通过原 HTTP 接口批量查询子分类并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/category/internal/sub/batch",
            method="POST",
            json={"ids": ids},
        )
        return result.get("data", [])

    async def _get_all_categories_http(self) -> Any:
        """通过原 HTTP 接口获取全部分类并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/category/internal/all",
            method="GET",
        )
        return result.get("data", [])

    async def _get_subcategories_with_parent_http(self) -> Any:
        """通过原 HTTP 接口获取带子分类父分类信息列表并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/category/internal/sub/with-parent",
            method="GET",
        )
        return result.get("data", [])

    async def _get_category_reference_by_sub_category_id_http(
        self, sub_category_id: int
    ) -> Any:
        """通过原 HTTP 接口查询子分类权威参考文本并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/category/internal/reference/sub/{sub_category_id}",
            method="GET",
        )
        return result.get("data")

    async def _get_published_articles_http(
        self, page: int, size: int, timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口分页查询已发布文章并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/list",
            method="GET",
            params={"page": page, "size": size},
            timeout=timeout,
        )
        return result.get("data")

    async def _get_total_views_http(self) -> Any:
        """通过原 HTTP 接口获取总阅读量并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/total-views",
            method="GET",
        )
        return result.get("data", 0)

    async def _get_total_articles_http(self) -> Any:
        """通过原 HTTP 接口获取文章总数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/total",
            method="GET",
        )
        return result.get("data", 0)

    async def _get_active_authors_http(self) -> Any:
        """通过原 HTTP 接口获取活跃作者数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/active-authors",
            method="GET",
        )
        return result.get("data", 0)

    async def _get_average_views_http(self) -> Any:
        """通过原 HTTP 接口获取平均阅读数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/average-views",
            method="GET",
        )
        return result.get("data", 0.0)

    async def _get_articles_for_excel_export_http(self) -> Any:
        """通过原 HTTP 接口获取导出文章数据并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/excel-export",
            method="GET",
        )
        return result.get("data", [])

    async def _get_top10_articles_http(self) -> Any:
        """通过原 HTTP 接口获取 Top10 文章并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/top10",
            method="GET",
        )
        return result.get("data", [])

    async def _get_category_article_count_http(self) -> Any:
        """通过原 HTTP 接口获取分类文章数统计并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/category-count",
            method="GET",
        )
        return result.get("data", [])

    async def _get_monthly_publish_count_http(self) -> Any:
        """通过原 HTTP 接口获取月度发文统计并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/statistics/monthly-publish-count",
            method="GET",
        )
        return result.get("data", [])

    async def _get_total_likes_http(self) -> Any:
        """通过原 HTTP 接口获取总点赞数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/likes/internal/statistics/total",
            method="GET",
        )
        return result.get("data", 0)

    async def _get_average_likes_http(self) -> Any:
        """通过原 HTTP 接口获取平均点赞数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/likes/internal/statistics/average",
            method="GET",
        )
        return result.get("data", 0.0)

    async def _get_monthly_like_trend_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取月度点赞趋势并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/likes/internal/statistics/monthly-trend/{user_id}",
            method="GET",
        )
        return result.get("data", {"total": 0, "daily_trends": []})

    async def _get_total_collects_http(self) -> Any:
        """通过原 HTTP 接口获取总收藏数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/collects/internal/statistics/total",
            method="GET",
        )
        return result.get("data", 0)

    async def _get_average_collects_http(self) -> Any:
        """通过原 HTTP 接口获取平均收藏数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/collects/internal/statistics/average",
            method="GET",
        )
        return result.get("data", 0.0)

    async def _get_monthly_collect_trend_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取月度收藏趋势并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/collects/internal/statistics/monthly-trend/{user_id}",
            method="GET",
        )
        return result.get("data", {"total": 0, "daily_trends": []})

    async def _get_followers_in_period_http(
        self, user_id: int, start_date: str, end_date: str
    ) -> Any:
        """通过原 HTTP 接口获取周期新增粉丝数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/focus/internal/statistics/followers-in-period/{user_id}",
            method="GET",
            params={"start_date": start_date, "end_date": end_date},
        )
        return result.get("data", 0)

    async def _get_author_follow_statistics_http(self, user_id: int, as_of: str) -> Any:
        """通过原 HTTP 接口获取作者关注统计并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/focus/internal/statistics/author-follows/{user_id}",
            method="GET",
            params={"as_of": as_of},
        )
        return result["data"]

    async def _get_user_article_stats_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户文章统计并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/articles/internal/statistics/user/{user_id}",
            method="GET",
        )
        return result.get("data")

    async def _get_user_total_likes_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户点赞总数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/likes/internal/statistics/user/{user_id}",
            method="GET",
        )
        return result.get("data") or 0

    async def _get_user_received_likes_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户收到点赞数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/likes/internal/statistics/author/{user_id}",
            method="GET",
        )
        return result.get("data") or 0

    async def _get_user_total_collects_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户收藏总数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/collects/internal/statistics/user/{user_id}",
            method="GET",
        )
        return result.get("data") or 0

    async def _get_user_received_collects_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户收到收藏数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/collects/internal/statistics/author/{user_id}",
            method="GET",
        )
        return result.get("data") or 0

    async def _get_user_total_comments_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户评论总数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/comments/internal/statistics/user/{user_id}",
            method="GET",
        )
        return result.get("data") or 0

    async def _get_user_total_followers_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户粉丝总数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/focus/internal/statistics/follower/{user_id}",
            method="GET",
        )
        return result.get("data") or 0

    async def _get_ai_comments_num_by_article_id_http(self, article_id: int) -> Any:
        """通过原 HTTP 接口获取文章 AI 评论数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/comments/internal/statistics/ai-count/{article_id}",
            method="GET",
        )
        return result.get("data", 0)

    async def _delete_ai_comments_by_article_id_http(self, article_id: int) -> None:
        """通过原 HTTP 接口删除文章 AI 评论"""
        await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/comments/internal/statistics/delete-ai/{article_id}",
            method="POST",
        )

    async def _get_monthly_comment_trend_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取月度评论趋势并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/comments/internal/statistics/monthly-trend/{user_id}",
            method="GET",
        )
        return result.get("data", {"total": 0, "daily_trends": []})

    async def _create_comment_http(self, comment_data: dict[str, Any]) -> Any:
        """通过原 HTTP 接口创建评论并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/comments/internal/create",
            method="POST",
            json=comment_data,
        )
        return result.get("data", {})

    async def _get_comments_by_ids_http(self, ids: list[int]) -> Any:
        """通过原 HTTP 接口批量查询评论并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/comments/internal/batch",
            method="POST",
            json={"ids": ids},
        )
        return result.get("data", [])

    async def _get_neo4j_sync_users_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 用户同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/users/internal/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_neo4j_sync_categories_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 分类同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/category/internal/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_neo4j_sync_sub_categories_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 子分类同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/category/internal/sub/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_neo4j_sync_articles_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 文章同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/articles/internal/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_neo4j_sync_likes_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 点赞同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/likes/internal/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_neo4j_sync_collects_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 收藏同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/collects/internal/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_neo4j_sync_comments_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 评论同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/comments/internal/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_neo4j_sync_focus_http(
        self, updated_after: Optional[str], timeout: Optional[int]
    ) -> Any:
        """通过原 HTTP 接口获取 Neo4j 关注同步数据并返回 data 字段"""
        params = {"updated_after": updated_after} if updated_after else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/focus/internal/neo4j-sync",
            method="GET",
            params=params,
            timeout=timeout,
        )
        return result.get("data", [])

    async def _get_tables_http(self, table: Optional[str]) -> Any:
        """通过原 HTTP 接口获取 MySQL 表列表并返回 data 字段"""
        params = {"table": table} if table else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/sql-tools/internal/tables",
            method="GET",
            params=params,
        )
        return result.get("data", [])

    async def _execute_query_http(
        self, query: str, params: Optional[dict[str, Any]]
    ) -> Any:
        """通过原 HTTP 接口执行只读 SQL 查询并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/sql-tools/internal/query",
            method="POST",
            json={"query": query, "params": params or {}},
        )
        return result.get("data", {})


@lru_cache
def get_spring_client() -> SpringClient:
    """获取装配了 gRPC 客户端底座的 Spring 客户端单例"""
    return SpringClient(grpc_client=get_grpc_internal_client())
