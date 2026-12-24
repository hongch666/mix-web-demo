from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetFollowerIdsRequest(_message.Message):
    __slots__ = ()
    AFTER_ID_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    after_id: int
    limit: int
    user_id: int
    def __init__(self, after_id: _Optional[int] = ..., limit: _Optional[int] = ..., user_id: _Optional[int] = ...) -> None: ...

class GetUserFollowerCountRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    def __init__(self, user_id: _Optional[int] = ...) -> None: ...

class GetFollowersInPeriodRequest(_message.Message):
    __slots__ = ()
    END_DATE_FIELD_NUMBER: _ClassVar[int]
    START_DATE_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    end_date: str
    start_date: str
    user_id: int
    def __init__(self, end_date: _Optional[str] = ..., start_date: _Optional[str] = ..., user_id: _Optional[int] = ...) -> None: ...

class GetAuthorFollowStatisticsRequest(_message.Message):
    __slots__ = ()
    AS_OF_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    as_of: str
    user_id: int
    def __init__(self, as_of: _Optional[str] = ..., user_id: _Optional[int] = ...) -> None: ...

class GetNeo4jSyncFocusRequest(_message.Message):
    __slots__ = ()
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    updated_after: str
    def __init__(self, updated_after: _Optional[str] = ...) -> None: ...

class GetFollowerIdsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: FocusFollowerIdsVO
    def __init__(self, data: _Optional[_Union[FocusFollowerIdsVO, _Mapping]] = ...) -> None: ...

class GetUserFollowerCountResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetFollowersInPeriodResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetAuthorFollowStatisticsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: AuthorFollowStatisticsVO
    def __init__(self, data: _Optional[_Union[AuthorFollowStatisticsVO, _Mapping]] = ...) -> None: ...

class GetNeo4jSyncFocusResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[FocusSyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[FocusSyncVO, _Mapping]]] = ...) -> None: ...

class AuthorFollowStatisticsVO(_message.Message):
    __slots__ = ()
    NEW_ACTIVE_FOLLOWS_FIELD_NUMBER: _ClassVar[int]
    TOTAL_AUTHORS_FIELD_NUMBER: _ClassVar[int]
    WEEKLY_NEW_ACTIVE_FOLLOWS_FIELD_NUMBER: _ClassVar[int]
    new_active_follows: int
    total_authors: int
    weekly_new_active_follows: _containers.RepeatedCompositeFieldContainer[Week]
    def __init__(self, new_active_follows: _Optional[int] = ..., total_authors: _Optional[int] = ..., weekly_new_active_follows: _Optional[_Iterable[_Union[Week, _Mapping]]] = ...) -> None: ...

class FocusFollowerIdsVO(_message.Message):
    __slots__ = ()
    HAS_MORE_FIELD_NUMBER: _ClassVar[int]
    IDS_FIELD_NUMBER: _ClassVar[int]
    NEXT_CURSOR_FIELD_NUMBER: _ClassVar[int]
    has_more: bool
    ids: _containers.RepeatedScalarFieldContainer[int]
    next_cursor: int
    def __init__(self, has_more: _Optional[bool] = ..., ids: _Optional[_Iterable[int]] = ..., next_cursor: _Optional[int] = ...) -> None: ...

class FocusSyncVO(_message.Message):
    __slots__ = ()
    CREATED_TIME_FIELD_NUMBER: _ClassVar[int]
    FOCUS_ID_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    created_time: str
    focus_id: int
    user_id: int
    def __init__(self, created_time: _Optional[str] = ..., focus_id: _Optional[int] = ..., user_id: _Optional[int] = ...) -> None: ...

class Week(_message.Message):
    __slots__ = ()
    COUNT_FIELD_NUMBER: _ClassVar[int]
    END_DATE_FIELD_NUMBER: _ClassVar[int]
    START_DATE_FIELD_NUMBER: _ClassVar[int]
    count: int
    end_date: str
    start_date: str
    def __init__(self, count: _Optional[int] = ..., end_date: _Optional[str] = ..., start_date: _Optional[str] = ...) -> None: ...
