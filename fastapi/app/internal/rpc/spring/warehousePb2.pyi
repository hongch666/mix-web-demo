from google.protobuf import struct_pb2 as _struct_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class SyncWarehouseRequest(_message.Message):
    __slots__ = ()
    PAGE_FIELD_NUMBER: _ClassVar[int]
    RESOURCE_FIELD_NUMBER: _ClassVar[int]
    SIZE_FIELD_NUMBER: _ClassVar[int]
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    page: int
    resource: str
    size: int
    updated_after: str
    def __init__(self, page: _Optional[int] = ..., resource: _Optional[str] = ..., size: _Optional[int] = ..., updated_after: _Optional[str] = ...) -> None: ...

class SyncWarehouseResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: SyncPage
    def __init__(self, data: _Optional[_Union[SyncPage, _Mapping]] = ...) -> None: ...

class SyncPage(_message.Message):
    __slots__ = ()
    HAS_MORE_FIELD_NUMBER: _ClassVar[int]
    LIST_FIELD_NUMBER: _ClassVar[int]
    PAGE_FIELD_NUMBER: _ClassVar[int]
    SIZE_FIELD_NUMBER: _ClassVar[int]
    UPPER_WATERMARK_FIELD_NUMBER: _ClassVar[int]
    has_more: bool
    list: _containers.RepeatedCompositeFieldContainer[_struct_pb2.Value]
    page: int
    size: int
    upper_watermark: str
    def __init__(self, has_more: _Optional[bool] = ..., list: _Optional[_Iterable[_Union[_struct_pb2.Value, _Mapping]]] = ..., page: _Optional[int] = ..., size: _Optional[int] = ..., upper_watermark: _Optional[str] = ...) -> None: ...
