from google.protobuf import struct_pb2 as _struct_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetCommentsByIdsRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: BatchIdsDTO
    def __init__(self, body: _Optional[_Union[BatchIdsDTO, _Mapping]] = ...) -> None: ...

class GetNeo4jSyncCommentsRequest(_message.Message):
    __slots__ = ()
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    updated_after: str
    def __init__(self, updated_after: _Optional[str] = ...) -> None: ...

class CreateCommentRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: Comments
    def __init__(self, body: _Optional[_Union[Comments, _Mapping]] = ...) -> None: ...

class ReplaceAiCommentsRequest(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    BODY_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    body: AiCommentsReplaceDTO
    def __init__(self, article_id: _Optional[int] = ..., body: _Optional[_Union[AiCommentsReplaceDTO, _Mapping]] = ...) -> None: ...

class GetAiCommentCountRequest(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    def __init__(self, article_id: _Optional[int] = ...) -> None: ...

class DeleteAiCommentsRequest(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    def __init__(self, article_id: _Optional[int] = ...) -> None: ...

class GetMonthlyCommentTrendRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    def __init__(self, user_id: _Optional[int] = ...) -> None: ...

class GetUserTotalCommentsRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    def __init__(self, user_id: _Optional[int] = ...) -> None: ...

class GetCommentsByIdsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[CommentSyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[CommentSyncVO, _Mapping]]] = ...) -> None: ...

class GetNeo4jSyncCommentsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[CommentSyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[CommentSyncVO, _Mapping]]] = ...) -> None: ...

class CreateCommentResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class ReplaceAiCommentsResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetAiCommentCountResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class DeleteAiCommentsResponse(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetMonthlyCommentTrendResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: MapDataVO
    def __init__(self, data: _Optional[_Union[MapDataVO, _Mapping]] = ...) -> None: ...

class GetUserTotalCommentsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: int
    def __init__(self, data: _Optional[int] = ...) -> None: ...

class AiCommentsReplaceDTO(_message.Message):
    __slots__ = ()
    COMMENTS_FIELD_NUMBER: _ClassVar[int]
    comments: _containers.RepeatedCompositeFieldContainer[Item]
    def __init__(self, comments: _Optional[_Iterable[_Union[Item, _Mapping]]] = ...) -> None: ...

class BatchIdsDTO(_message.Message):
    __slots__ = ()
    IDS_FIELD_NUMBER: _ClassVar[int]
    ids: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, ids: _Optional[_Iterable[int]] = ...) -> None: ...

class CommentSyncVO(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    CREATE_TIME_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    STAR_FIELD_NUMBER: _ClassVar[int]
    UPDATE_TIME_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    create_time: str
    id: int
    star: float
    update_time: str
    user_id: int
    def __init__(self, article_id: _Optional[int] = ..., create_time: _Optional[str] = ..., id: _Optional[int] = ..., star: _Optional[float] = ..., update_time: _Optional[str] = ..., user_id: _Optional[int] = ...) -> None: ...

class Comments(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    CREATE_TIME_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    STAR_FIELD_NUMBER: _ClassVar[int]
    UPDATE_TIME_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    content: str
    create_time: str
    id: int
    star: float
    update_time: str
    user_id: int
    def __init__(self, article_id: _Optional[int] = ..., content: _Optional[str] = ..., create_time: _Optional[str] = ..., id: _Optional[int] = ..., star: _Optional[float] = ..., update_time: _Optional[str] = ..., user_id: _Optional[int] = ...) -> None: ...

class Item(_message.Message):
    __slots__ = ()
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    STAR_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    content: str
    star: float
    user_id: int
    def __init__(self, content: _Optional[str] = ..., star: _Optional[float] = ..., user_id: _Optional[int] = ...) -> None: ...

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
