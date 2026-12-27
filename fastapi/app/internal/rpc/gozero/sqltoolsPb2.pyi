from google.protobuf import struct_pb2 as _struct_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetTablesRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    TABLE_FIELD_NUMBER: _ClassVar[int]
    body: GozeroSqlToolsInternalTablesGetRequest
    table: str
    def __init__(self, body: _Optional[_Union[GozeroSqlToolsInternalTablesGetRequest, _Mapping]] = ..., table: _Optional[str] = ...) -> None: ...

class ExecuteQueryRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: GozeroSqlToolsInternalQueryPostRequest
    def __init__(self, body: _Optional[_Union[GozeroSqlToolsInternalQueryPostRequest, _Mapping]] = ...) -> None: ...

class GetTablesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[GetTablesDataItem]
    def __init__(self, data: _Optional[_Iterable[_Union[GetTablesDataItem, _Mapping]]] = ...) -> None: ...

class ExecuteQueryResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: ExecuteQueryData
    def __init__(self, data: _Optional[_Union[ExecuteQueryData, _Mapping]] = ...) -> None: ...

class ExecuteQueryData(_message.Message):
    __slots__ = ()
    COLUMNS_FIELD_NUMBER: _ClassVar[int]
    ROW_COUNT_FIELD_NUMBER: _ClassVar[int]
    ROWS_FIELD_NUMBER: _ClassVar[int]
    columns: _containers.RepeatedScalarFieldContainer[str]
    row_count: int
    rows: _containers.RepeatedCompositeFieldContainer[_struct_pb2.ListValue]
    def __init__(self, columns: _Optional[_Iterable[str]] = ..., row_count: _Optional[int] = ..., rows: _Optional[_Iterable[_Union[_struct_pb2.ListValue, _Mapping]]] = ...) -> None: ...

class GetTablesDataItem(_message.Message):
    __slots__ = ()
    COLUMNS_FIELD_NUMBER: _ClassVar[int]
    TABLE_FIELD_NUMBER: _ClassVar[int]
    ROW_COUNT_FIELD_NUMBER: _ClassVar[int]
    columns: _containers.RepeatedCompositeFieldContainer[GetTablesDataItemColumnsItem]
    table: str
    row_count: int
    def __init__(self, columns: _Optional[_Iterable[_Union[GetTablesDataItemColumnsItem, _Mapping]]] = ..., table: _Optional[str] = ..., row_count: _Optional[int] = ...) -> None: ...

class GetTablesDataItemColumnsItem(_message.Message):
    __slots__ = ()
    COMMENT_FIELD_NUMBER: _ClassVar[int]
    KEY_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    comment: str
    key: str
    name: str
    type: str
    def __init__(self, comment: _Optional[str] = ..., key: _Optional[str] = ..., name: _Optional[str] = ..., type: _Optional[str] = ...) -> None: ...

class GozeroSqlToolsInternalQueryPostRequest(_message.Message):
    __slots__ = ()
    class ParamsEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    PARAMS_FIELD_NUMBER: _ClassVar[int]
    QUERY_FIELD_NUMBER: _ClassVar[int]
    params: _containers.ScalarMap[str, str]
    query: str
    def __init__(self, params: _Optional[_Mapping[str, str]] = ..., query: _Optional[str] = ...) -> None: ...

class GozeroSqlToolsInternalTablesGetRequest(_message.Message):
    __slots__ = ()
    TABLE_FIELD_NUMBER: _ClassVar[int]
    table: str
    def __init__(self, table: _Optional[str] = ...) -> None: ...
