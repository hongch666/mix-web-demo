from google.protobuf import struct_pb2 as _struct_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetUserTotalLikesRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    def __init__(self, user_id: _Optional[int] = ...) -> None: ...

class GetAuthorReceivedLikesRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    def __init__(self, user_id: _Optional[int] = ...) -> None: ...

class GetTotalLikesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetAverageLikesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetMonthlyLikeTrendRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    def __init__(self, user_id: _Optional[int] = ...) -> None: ...

class GetNeo4jSyncLikesRequest(_message.Message):
    __slots__ = ()
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    updated_after: str
    def __init__(self, updated_after: _Optional[str] = ...) -> None: ...

class GetUserTotalLikesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetAuthorReceivedLikesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetTotalLikesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class GetAverageLikesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: float
    def __init__(self, data: _Optional[float] = ...) -> None: ...

class GetMonthlyLikeTrendResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: MapDataVO
    def __init__(self, data: _Optional[_Union[MapDataVO, _Mapping]] = ...) -> None: ...

class GetNeo4jSyncLikesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[ArticleRelationSyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[ArticleRelationSyncVO, _Mapping]]] = ...) -> None: ...

class ArticleRelationSyncVO(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    CREATED_TIME_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    created_time: str
    user_id: int
    def __init__(self, article_id: _Optional[int] = ..., created_time: _Optional[str] = ..., user_id: _Optional[int] = ...) -> None: ...

class MapDataVO(_message.Message):
    __slots__ = ()
    class DataEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.MessageMap[str, _struct_pb2.Value]
    def __init__(self, data: _Optional[_Mapping[str, _struct_pb2.Value]] = ...) -> None: ...
