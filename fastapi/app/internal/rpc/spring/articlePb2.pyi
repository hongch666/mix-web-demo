from google.protobuf import struct_pb2 as _struct_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetPublishedArticlesRequest(_message.Message):
    __slots__ = ()
    PAGE_FIELD_NUMBER: _ClassVar[int]
    SIZE_FIELD_NUMBER: _ClassVar[int]
    page: int
    size: int
    def __init__(self, page: _Optional[int] = ..., size: _Optional[int] = ...) -> None: ...

class GetArticleByIdRequest(_message.Message):
    __slots__ = ()
    ID_FIELD_NUMBER: _ClassVar[int]
    id: int
    def __init__(self, id: _Optional[int] = ...) -> None: ...

class GetArticlesByIdsRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: BatchIdsDTO
    def __init__(self, body: _Optional[_Union[BatchIdsDTO, _Mapping]] = ...) -> None: ...

class GetArticlesByTitleRequest(_message.Message):
    __slots__ = ()
    TITLE_FIELD_NUMBER: _ClassVar[int]
    title: str
    def __init__(self, title: _Optional[str] = ...) -> None: ...

class GetArticleStatsBatchRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: ArticleStatsBatchDTO
    def __init__(self, body: _Optional[_Union[ArticleStatsBatchDTO, _Mapping]] = ...) -> None: ...

class GetTotalViewsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetTotalArticlesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetActiveAuthorsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetAverageViewsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetArticlesForExcelExportRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetTop10ArticlesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetCategoryArticleCountRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetMonthlyPublishCountRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetUserArticleStatsRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    def __init__(self, user_id: _Optional[int] = ...) -> None: ...

class GetNeo4jSyncArticlesRequest(_message.Message):
    __slots__ = ()
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    updated_after: str
    def __init__(self, updated_after: _Optional[str] = ...) -> None: ...

class GetPublishedArticlesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: PageVOArticle
    def __init__(self, data: _Optional[_Union[PageVOArticle, _Mapping]] = ...) -> None: ...

class GetArticleByIdResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: ArticleWithCategoryVO
    def __init__(self, data: _Optional[_Union[ArticleWithCategoryVO, _Mapping]] = ...) -> None: ...

class GetArticlesByIdsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[ArticleWithCategoryVO]
    def __init__(self, data: _Optional[_Iterable[_Union[ArticleWithCategoryVO, _Mapping]]] = ...) -> None: ...

class GetArticlesByTitleResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[ArticleWithCategoryVO]
    def __init__(self, data: _Optional[_Iterable[_Union[ArticleWithCategoryVO, _Mapping]]] = ...) -> None: ...

class GetArticleStatsBatchResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: ArticleStatsBatchVO
    def __init__(self, data: _Optional[_Union[ArticleStatsBatchVO, _Mapping]] = ...) -> None: ...

class GetTotalViewsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetTotalArticlesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetActiveAuthorsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetAverageViewsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: float
    def __init__(self, data: _Optional[float] = ...) -> None: ...

class GetArticlesForExcelExportResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[ArticleExportVO]
    def __init__(self, data: _Optional[_Iterable[_Union[ArticleExportVO, _Mapping]]] = ...) -> None: ...

class GetTop10ArticlesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[ArticleSyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[ArticleSyncVO, _Mapping]]] = ...) -> None: ...

class GetCategoryArticleCountResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[CategoryArticleCountVO]
    def __init__(self, data: _Optional[_Iterable[_Union[CategoryArticleCountVO, _Mapping]]] = ...) -> None: ...

class GetMonthlyPublishCountResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[MonthlyPublishCountVO]
    def __init__(self, data: _Optional[_Iterable[_Union[MonthlyPublishCountVO, _Mapping]]] = ...) -> None: ...

class GetUserArticleStatsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: UserArticleStatsVO
    def __init__(self, data: _Optional[_Union[UserArticleStatsVO, _Mapping]] = ...) -> None: ...

class GetNeo4jSyncArticlesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[ArticleSyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[ArticleSyncVO, _Mapping]]] = ...) -> None: ...

class Article(_message.Message):
    __slots__ = ()
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    CREATE_AT_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    UPDATE_AT_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    VIEWS_FIELD_NUMBER: _ClassVar[int]
    content: str
    create_at: str
    id: int
    status: int
    sub_category_id: int
    tags: str
    title: str
    update_at: str
    user_id: int
    views: int
    def __init__(self, content: _Optional[str] = ..., create_at: _Optional[str] = ..., id: _Optional[int] = ..., status: _Optional[int] = ..., sub_category_id: _Optional[int] = ..., tags: _Optional[str] = ..., title: _Optional[str] = ..., update_at: _Optional[str] = ..., user_id: _Optional[int] = ..., views: _Optional[int] = ...) -> None: ...

class ArticleCommentScoresVO(_message.Message):
    __slots__ = ()
    class RoleScoresEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    ROLE_SCORES_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    role_scores: _containers.MessageMap[str, _struct_pb2.Value]
    def __init__(self, article_id: _Optional[int] = ..., role_scores: _Optional[_Mapping[str, _struct_pb2.Value]] = ...) -> None: ...

class ArticleExportVO(_message.Message):
    __slots__ = ()
    AUTHOR_FOLLOW_COUNT_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    COLLECT_COUNT_FIELD_NUMBER: _ClassVar[int]
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    CREATE_AT_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    LIKE_COUNT_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    UPDATE_AT_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    USERNAME_FIELD_NUMBER: _ClassVar[int]
    VIEWS_FIELD_NUMBER: _ClassVar[int]
    author_follow_count: int
    category_id: int
    category_name: str
    collect_count: int
    content: str
    create_at: str
    id: int
    like_count: int
    status: int
    sub_category_id: int
    sub_category_name: str
    tags: str
    title: str
    update_at: str
    user_id: int
    username: str
    views: int
    def __init__(self, author_follow_count: _Optional[int] = ..., category_id: _Optional[int] = ..., category_name: _Optional[str] = ..., collect_count: _Optional[int] = ..., content: _Optional[str] = ..., create_at: _Optional[str] = ..., id: _Optional[int] = ..., like_count: _Optional[int] = ..., status: _Optional[int] = ..., sub_category_id: _Optional[int] = ..., sub_category_name: _Optional[str] = ..., tags: _Optional[str] = ..., title: _Optional[str] = ..., update_at: _Optional[str] = ..., user_id: _Optional[int] = ..., username: _Optional[str] = ..., views: _Optional[int] = ...) -> None: ...

class ArticleStatsBatchDTO(_message.Message):
    __slots__ = ()
    AUTHOR_IDS_FIELD_NUMBER: _ClassVar[int]
    IDS_FIELD_NUMBER: _ClassVar[int]
    author_ids: _containers.RepeatedScalarFieldContainer[int]
    ids: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, author_ids: _Optional[_Iterable[int]] = ..., ids: _Optional[_Iterable[int]] = ...) -> None: ...

class ArticleStatsBatchVO(_message.Message):
    __slots__ = ()
    COLLECTS_FIELD_NUMBER: _ClassVar[int]
    COMMENT_SCORES_FIELD_NUMBER: _ClassVar[int]
    FOLLOWS_FIELD_NUMBER: _ClassVar[int]
    LIKES_FIELD_NUMBER: _ClassVar[int]
    VIEWS_FIELD_NUMBER: _ClassVar[int]
    collects: _containers.RepeatedCompositeFieldContainer[IdCountVO]
    comment_scores: _containers.RepeatedCompositeFieldContainer[ArticleCommentScoresVO]
    follows: _containers.RepeatedCompositeFieldContainer[IdCountVO]
    likes: _containers.RepeatedCompositeFieldContainer[IdCountVO]
    views: _containers.RepeatedCompositeFieldContainer[IdCountVO]
    def __init__(self, collects: _Optional[_Iterable[_Union[IdCountVO, _Mapping]]] = ..., comment_scores: _Optional[_Iterable[_Union[ArticleCommentScoresVO, _Mapping]]] = ..., follows: _Optional[_Iterable[_Union[IdCountVO, _Mapping]]] = ..., likes: _Optional[_Iterable[_Union[IdCountVO, _Mapping]]] = ..., views: _Optional[_Iterable[_Union[IdCountVO, _Mapping]]] = ...) -> None: ...

class ArticleSyncVO(_message.Message):
    __slots__ = ()
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    CREATE_AT_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    UPDATE_AT_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    VIEWS_FIELD_NUMBER: _ClassVar[int]
    content: str
    create_at: str
    id: int
    status: int
    sub_category_id: int
    tags: str
    title: str
    update_at: str
    user_id: int
    views: int
    def __init__(self, content: _Optional[str] = ..., create_at: _Optional[str] = ..., id: _Optional[int] = ..., status: _Optional[int] = ..., sub_category_id: _Optional[int] = ..., tags: _Optional[str] = ..., title: _Optional[str] = ..., update_at: _Optional[str] = ..., user_id: _Optional[int] = ..., views: _Optional[int] = ...) -> None: ...

class ArticleWithCategoryVO(_message.Message):
    __slots__ = ()
    CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    CREATE_AT_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    UPDATE_AT_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    USERNAME_FIELD_NUMBER: _ClassVar[int]
    VIEWS_FIELD_NUMBER: _ClassVar[int]
    category_id: int
    category_name: str
    content: str
    create_at: str
    id: int
    status: int
    sub_category_id: int
    sub_category_name: str
    tags: str
    title: str
    update_at: str
    user_id: int
    username: str
    views: int
    def __init__(self, category_id: _Optional[int] = ..., category_name: _Optional[str] = ..., content: _Optional[str] = ..., create_at: _Optional[str] = ..., id: _Optional[int] = ..., status: _Optional[int] = ..., sub_category_id: _Optional[int] = ..., sub_category_name: _Optional[str] = ..., tags: _Optional[str] = ..., title: _Optional[str] = ..., update_at: _Optional[str] = ..., user_id: _Optional[int] = ..., username: _Optional[str] = ..., views: _Optional[int] = ...) -> None: ...

class BatchIdsDTO(_message.Message):
    __slots__ = ()
    IDS_FIELD_NUMBER: _ClassVar[int]
    ids: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, ids: _Optional[_Iterable[int]] = ...) -> None: ...

class CategoryArticleCountVO(_message.Message):
    __slots__ = ()
    COUNT_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    count: int
    sub_category_id: int
    def __init__(self, count: _Optional[int] = ..., sub_category_id: _Optional[int] = ...) -> None: ...

class IdCountVO(_message.Message):
    __slots__ = ()
    COUNT_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    count: int
    id: int
    def __init__(self, count: _Optional[int] = ..., id: _Optional[int] = ...) -> None: ...

class MonthlyPublishCountVO(_message.Message):
    __slots__ = ()
    COUNT_FIELD_NUMBER: _ClassVar[int]
    YEAR_MONTH_FIELD_NUMBER: _ClassVar[int]
    count: int
    year_month: str
    def __init__(self, count: _Optional[int] = ..., year_month: _Optional[str] = ...) -> None: ...

class PageVOArticle(_message.Message):
    __slots__ = ()
    LIST_FIELD_NUMBER: _ClassVar[int]
    TOTAL_FIELD_NUMBER: _ClassVar[int]
    list: _containers.RepeatedCompositeFieldContainer[Article]
    total: int
    def __init__(self, list: _Optional[_Iterable[_Union[Article, _Mapping]]] = ..., total: _Optional[int] = ...) -> None: ...

class UserArticleStatsVO(_message.Message):
    __slots__ = ()
    TOTAL_FIELD_NUMBER: _ClassVar[int]
    TOTAL_VIEWS_FIELD_NUMBER: _ClassVar[int]
    total: int
    total_views: int
    def __init__(self, total: _Optional[int] = ..., total_views: _Optional[int] = ...) -> None: ...
