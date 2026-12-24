from google.protobuf import struct_pb2 as _struct_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class SyncApiLogsRequest(_message.Message):
    __slots__ = ()
    CURSOR_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    cursor: str
    limit: str
    def __init__(self, cursor: _Optional[str] = ..., limit: _Optional[str] = ...) -> None: ...

class GetApiAverageSpeedRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetCalledCountRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class SyncArticleLogsRequest(_message.Message):
    __slots__ = ()
    CURSOR_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    cursor: str
    limit: str
    def __init__(self, cursor: _Optional[str] = ..., limit: _Optional[str] = ...) -> None: ...

class GetSearchHistoryRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: str
    def __init__(self, user_id: _Optional[str] = ...) -> None: ...

class GetArticleViewDistributionRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: str
    def __init__(self, user_id: _Optional[str] = ...) -> None: ...

class GetSearchKeywordsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class SyncLogDeletionsRequest(_message.Message):
    __slots__ = ()
    CURSOR_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    cursor: str
    limit: str
    def __init__(self, cursor: _Optional[str] = ..., limit: _Optional[str] = ...) -> None: ...

class SyncApiLogsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: SyncApiLogsData
    def __init__(self, data: _Optional[_Union[SyncApiLogsData, _Mapping]] = ...) -> None: ...

class GetApiAverageSpeedResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[GetApiAverageSpeedDataItem]
    def __init__(self, data: _Optional[_Iterable[_Union[GetApiAverageSpeedDataItem, _Mapping]]] = ...) -> None: ...

class GetCalledCountResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[GetCalledCountDataItem]
    def __init__(self, data: _Optional[_Iterable[_Union[GetCalledCountDataItem, _Mapping]]] = ...) -> None: ...

class SyncArticleLogsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: SyncArticleLogsData
    def __init__(self, data: _Optional[_Union[SyncArticleLogsData, _Mapping]] = ...) -> None: ...

class GetSearchHistoryResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: GetSearchHistoryData
    def __init__(self, data: _Optional[_Union[GetSearchHistoryData, _Mapping]] = ...) -> None: ...

class GetArticleViewDistributionResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: GetArticleViewDistributionData
    def __init__(self, data: _Optional[_Union[GetArticleViewDistributionData, _Mapping]] = ...) -> None: ...

class GetSearchKeywordsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[GetSearchKeywordsDataItem]
    def __init__(self, data: _Optional[_Iterable[_Union[GetSearchKeywordsDataItem, _Mapping]]] = ...) -> None: ...

class SyncLogDeletionsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: SyncLogDeletionsData
    def __init__(self, data: _Optional[_Union[SyncLogDeletionsData, _Mapping]] = ...) -> None: ...

class GetApiAverageSpeedDataItem(_message.Message):
    __slots__ = ()
    API_DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    API_METHOD_FIELD_NUMBER: _ClassVar[int]
    API_PATH_FIELD_NUMBER: _ClassVar[int]
    AVG_RESPONSE_TIME_FIELD_NUMBER: _ClassVar[int]
    COUNT_FIELD_NUMBER: _ClassVar[int]
    api_description: str
    api_method: str
    api_path: str
    avg_response_time: float
    count: float
    def __init__(self, api_description: _Optional[str] = ..., api_method: _Optional[str] = ..., api_path: _Optional[str] = ..., avg_response_time: _Optional[float] = ..., count: _Optional[float] = ...) -> None: ...

class GetArticleViewDistributionData(_message.Message):
    __slots__ = ()
    ARTICLES_FIELD_NUMBER: _ClassVar[int]
    TOTAL_VIEWS_FIELD_NUMBER: _ClassVar[int]
    articles: _containers.RepeatedCompositeFieldContainer[GetArticleViewDistributionDataArticlesItem]
    total_views: float
    def __init__(self, articles: _Optional[_Iterable[_Union[GetArticleViewDistributionDataArticlesItem, _Mapping]]] = ..., total_views: _Optional[float] = ...) -> None: ...

class GetArticleViewDistributionDataArticlesItem(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    VIEWS_FIELD_NUMBER: _ClassVar[int]
    article_id: float
    title: str
    views: float
    def __init__(self, article_id: _Optional[float] = ..., title: _Optional[str] = ..., views: _Optional[float] = ...) -> None: ...

class GetCalledCountDataItem(_message.Message):
    __slots__ = ()
    API_DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    API_METHOD_FIELD_NUMBER: _ClassVar[int]
    API_PATH_FIELD_NUMBER: _ClassVar[int]
    AVG_RESPONSE_TIME_FIELD_NUMBER: _ClassVar[int]
    CALL_COUNT_FIELD_NUMBER: _ClassVar[int]
    api_description: str
    api_method: str
    api_path: str
    avg_response_time: float
    call_count: float
    def __init__(self, api_description: _Optional[str] = ..., api_method: _Optional[str] = ..., api_path: _Optional[str] = ..., avg_response_time: _Optional[float] = ..., call_count: _Optional[float] = ...) -> None: ...

class GetSearchHistoryData(_message.Message):
    __slots__ = ()
    KEYWORDS_FIELD_NUMBER: _ClassVar[int]
    keywords: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, keywords: _Optional[_Iterable[str]] = ...) -> None: ...

class GetSearchKeywordsDataItem(_message.Message):
    __slots__ = ()
    COUNT_FIELD_NUMBER: _ClassVar[int]
    KEYWORD_FIELD_NUMBER: _ClassVar[int]
    count: int
    keyword: str
    def __init__(self, count: _Optional[int] = ..., keyword: _Optional[str] = ...) -> None: ...

class SyncApiLogsData(_message.Message):
    __slots__ = ()
    LIST_FIELD_NUMBER: _ClassVar[int]
    NEXT_CURSOR_FIELD_NUMBER: _ClassVar[int]
    list: _containers.RepeatedCompositeFieldContainer[SyncApiLogsDataListItem]
    next_cursor: str
    def __init__(self, list: _Optional[_Iterable[_Union[SyncApiLogsDataListItem, _Mapping]]] = ..., next_cursor: _Optional[str] = ...) -> None: ...

class SyncApiLogsDataListItem(_message.Message):
    __slots__ = ()
    class PathParamsEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    class QueryParamsEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    class RequestBodyEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    API_DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    API_METHOD_FIELD_NUMBER: _ClassVar[int]
    API_PATH_FIELD_NUMBER: _ClassVar[int]
    CREATED_AT_FIELD_NUMBER: _ClassVar[int]
    MONGO_ID_FIELD_NUMBER: _ClassVar[int]
    PATH_PARAMS_FIELD_NUMBER: _ClassVar[int]
    QUERY_PARAMS_FIELD_NUMBER: _ClassVar[int]
    REQUEST_BODY_FIELD_NUMBER: _ClassVar[int]
    RESPONSE_TIME_FIELD_NUMBER: _ClassVar[int]
    UPDATED_AT_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    USERNAME_FIELD_NUMBER: _ClassVar[int]
    api_description: str
    api_method: str
    api_path: str
    created_at: str
    mongo_id: str
    path_params: _containers.MessageMap[str, _struct_pb2.Value]
    query_params: _containers.MessageMap[str, _struct_pb2.Value]
    request_body: _containers.MessageMap[str, _struct_pb2.Value]
    response_time: float
    updated_at: str
    user_id: float
    username: str
    def __init__(self, api_description: _Optional[str] = ..., api_method: _Optional[str] = ..., api_path: _Optional[str] = ..., created_at: _Optional[str] = ..., mongo_id: _Optional[str] = ..., path_params: _Optional[_Mapping[str, _struct_pb2.Value]] = ..., query_params: _Optional[_Mapping[str, _struct_pb2.Value]] = ..., request_body: _Optional[_Mapping[str, _struct_pb2.Value]] = ..., response_time: _Optional[float] = ..., updated_at: _Optional[str] = ..., user_id: _Optional[float] = ..., username: _Optional[str] = ...) -> None: ...

class SyncArticleLogsData(_message.Message):
    __slots__ = ()
    LIST_FIELD_NUMBER: _ClassVar[int]
    NEXT_CURSOR_FIELD_NUMBER: _ClassVar[int]
    list: _containers.RepeatedCompositeFieldContainer[SyncArticleLogsDataListItem]
    next_cursor: str
    def __init__(self, list: _Optional[_Iterable[_Union[SyncArticleLogsDataListItem, _Mapping]]] = ..., next_cursor: _Optional[str] = ...) -> None: ...

class SyncArticleLogsDataListItem(_message.Message):
    __slots__ = ()
    class ContentEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    ACTION_FIELD_NUMBER: _ClassVar[int]
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    ARTICLE_TITLE_FIELD_NUMBER: _ClassVar[int]
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    CREATED_AT_FIELD_NUMBER: _ClassVar[int]
    MONGO_ID_FIELD_NUMBER: _ClassVar[int]
    MSG_FIELD_NUMBER: _ClassVar[int]
    UPDATED_AT_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    USERNAME_FIELD_NUMBER: _ClassVar[int]
    action: str
    article_id: float
    article_title: str
    content: _containers.MessageMap[str, _struct_pb2.Value]
    created_at: str
    mongo_id: str
    msg: str
    updated_at: str
    user_id: float
    username: str
    def __init__(self, action: _Optional[str] = ..., article_id: _Optional[float] = ..., article_title: _Optional[str] = ..., content: _Optional[_Mapping[str, _struct_pb2.Value]] = ..., created_at: _Optional[str] = ..., mongo_id: _Optional[str] = ..., msg: _Optional[str] = ..., updated_at: _Optional[str] = ..., user_id: _Optional[float] = ..., username: _Optional[str] = ...) -> None: ...

class SyncLogDeletionsData(_message.Message):
    __slots__ = ()
    LIST_FIELD_NUMBER: _ClassVar[int]
    NEXT_CURSOR_FIELD_NUMBER: _ClassVar[int]
    list: _containers.RepeatedCompositeFieldContainer[SyncLogDeletionsDataListItem]
    next_cursor: str
    def __init__(self, list: _Optional[_Iterable[_Union[SyncLogDeletionsDataListItem, _Mapping]]] = ..., next_cursor: _Optional[str] = ...) -> None: ...

class SyncLogDeletionsDataListItem(_message.Message):
    __slots__ = ()
    EVENT_ID_FIELD_NUMBER: _ClassVar[int]
    LOG_CREATED_AT_FIELD_NUMBER: _ClassVar[int]
    LOG_TYPE_FIELD_NUMBER: _ClassVar[int]
    MONGO_ID_FIELD_NUMBER: _ClassVar[int]
    event_id: str
    log_created_at: str
    log_type: str
    mongo_id: str
    def __init__(self, event_id: _Optional[str] = ..., log_created_at: _Optional[str] = ..., log_type: _Optional[str] = ..., mongo_id: _Optional[str] = ...) -> None: ...
