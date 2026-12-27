from google.protobuf import struct_pb2 as _struct_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ListMongodbCollectionsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class QueryMongodbRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: QueryMongoDto
    def __init__(self, body: _Optional[_Union[QueryMongoDto, _Mapping]] = ...) -> None: ...

class AggregateMongodbRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: AggregateMongoDto
    def __init__(self, body: _Optional[_Union[AggregateMongoDto, _Mapping]] = ...) -> None: ...

class GetSqlTablesRequest(_message.Message):
    __slots__ = ()
    TABLE_FIELD_NUMBER: _ClassVar[int]
    table: str
    def __init__(self, table: _Optional[str] = ...) -> None: ...

class ExecuteSqlQueryRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: SqlQueryDto
    def __init__(self, body: _Optional[_Union[SqlQueryDto, _Mapping]] = ...) -> None: ...

class ListMongodbCollectionsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[ListMongodbCollectionsDataItem]
    def __init__(self, data: _Optional[_Iterable[_Union[ListMongodbCollectionsDataItem, _Mapping]]] = ...) -> None: ...

class QueryMongodbResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[_struct_pb2.Value]
    def __init__(self, data: _Optional[_Iterable[_Union[_struct_pb2.Value, _Mapping]]] = ...) -> None: ...

class AggregateMongodbResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[_struct_pb2.Value]
    def __init__(self, data: _Optional[_Iterable[_Union[_struct_pb2.Value, _Mapping]]] = ...) -> None: ...

class GetSqlTablesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[GetSqlTablesDataItem]
    def __init__(self, data: _Optional[_Iterable[_Union[GetSqlTablesDataItem, _Mapping]]] = ...) -> None: ...

class ExecuteSqlQueryResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: ExecuteSqlQueryData
    def __init__(self, data: _Optional[_Union[ExecuteSqlQueryData, _Mapping]] = ...) -> None: ...

class AggregateMongoDto(_message.Message):
    __slots__ = ()
    COLLECTION_NAME_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    PIPELINE_FIELD_NUMBER: _ClassVar[int]
    collection_name: str
    limit: float
    pipeline: _containers.RepeatedCompositeFieldContainer[_struct_pb2.Value]
    def __init__(self, collection_name: _Optional[str] = ..., limit: _Optional[float] = ..., pipeline: _Optional[_Iterable[_Union[_struct_pb2.Value, _Mapping]]] = ...) -> None: ...

class ExecuteSqlQueryData(_message.Message):
    __slots__ = ()
    COLUMNS_FIELD_NUMBER: _ClassVar[int]
    ROW_COUNT_FIELD_NUMBER: _ClassVar[int]
    ROWS_FIELD_NUMBER: _ClassVar[int]
    columns: _containers.RepeatedScalarFieldContainer[str]
    row_count: int
    rows: _containers.RepeatedCompositeFieldContainer[_struct_pb2.ListValue]
    def __init__(self, columns: _Optional[_Iterable[str]] = ..., row_count: _Optional[int] = ..., rows: _Optional[_Iterable[_Union[_struct_pb2.ListValue, _Mapping]]] = ...) -> None: ...

class GetSqlTablesDataItem(_message.Message):
    __slots__ = ()
    COLUMNS_FIELD_NUMBER: _ClassVar[int]
    ROW_COUNT_FIELD_NUMBER: _ClassVar[int]
    TABLE_FIELD_NUMBER: _ClassVar[int]
    columns: _containers.RepeatedCompositeFieldContainer[GetSqlTablesDataItemColumnsItem]
    row_count: int
    table: str
    def __init__(self, columns: _Optional[_Iterable[_Union[GetSqlTablesDataItemColumnsItem, _Mapping]]] = ..., row_count: _Optional[int] = ..., table: _Optional[str] = ...) -> None: ...

class GetSqlTablesDataItemColumnsItem(_message.Message):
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

class ListMongodbCollectionsDataItem(_message.Message):
    __slots__ = ()
    DOCUMENT_COUNT_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    SAMPLE_FIELDS_FIELD_NUMBER: _ClassVar[int]
    document_count: float
    name: str
    sample_fields: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, document_count: _Optional[float] = ..., name: _Optional[str] = ..., sample_fields: _Optional[_Iterable[str]] = ...) -> None: ...

class QueryMongoDto(_message.Message):
    __slots__ = ()
    class FilterEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    COLLECTION_NAME_FIELD_NUMBER: _ClassVar[int]
    FILTER_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    collection_name: str
    filter: _containers.MessageMap[str, _struct_pb2.Value]
    limit: float
    def __init__(self, collection_name: _Optional[str] = ..., filter: _Optional[_Mapping[str, _struct_pb2.Value]] = ..., limit: _Optional[float] = ...) -> None: ...

class SqlQueryDto(_message.Message):
    __slots__ = ()
    class ParamsEntry(_message.Message):
        __slots__ = ()
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: _struct_pb2.Value
        def __init__(self, key: _Optional[str] = ..., value: _Optional[_Union[_struct_pb2.Value, _Mapping]] = ...) -> None: ...
    PARAMS_FIELD_NUMBER: _ClassVar[int]
    QUERY_FIELD_NUMBER: _ClassVar[int]
    params: _containers.MessageMap[str, _struct_pb2.Value]
    query: str
    def __init__(self, params: _Optional[_Mapping[str, _struct_pb2.Value]] = ..., query: _Optional[str] = ...) -> None: ...
