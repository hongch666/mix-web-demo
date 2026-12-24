from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class GetCategoriesByIdsRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: BatchIdsDTO
    def __init__(self, body: _Optional[_Union[BatchIdsDTO, _Mapping]] = ...) -> None: ...

class GetSubCategoriesByIdsRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: BatchIdsDTO
    def __init__(self, body: _Optional[_Union[BatchIdsDTO, _Mapping]] = ...) -> None: ...

class GetAllCategoriesRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSubCategoriesWithParentRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetNeo4jSyncCategoriesRequest(_message.Message):
    __slots__ = ()
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    updated_after: str
    def __init__(self, updated_after: _Optional[str] = ...) -> None: ...

class GetNeo4jSyncSubCategoriesRequest(_message.Message):
    __slots__ = ()
    UPDATED_AFTER_FIELD_NUMBER: _ClassVar[int]
    updated_after: str
    def __init__(self, updated_after: _Optional[str] = ...) -> None: ...

class GetCategoryReferenceBySubCategoryIdRequest(_message.Message):
    __slots__ = ()
    SUB_CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    sub_category_id: int
    def __init__(self, sub_category_id: _Optional[int] = ...) -> None: ...

class GetCategoriesByIdsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[CategoryVO]
    def __init__(self, data: _Optional[_Iterable[_Union[CategoryVO, _Mapping]]] = ...) -> None: ...

class GetSubCategoriesByIdsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[SubCategoryVO]
    def __init__(self, data: _Optional[_Iterable[_Union[SubCategoryVO, _Mapping]]] = ...) -> None: ...

class GetAllCategoriesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[CategoryVO]
    def __init__(self, data: _Optional[_Iterable[_Union[CategoryVO, _Mapping]]] = ...) -> None: ...

class GetSubCategoriesWithParentResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[SubCategoryWithParentVO]
    def __init__(self, data: _Optional[_Iterable[_Union[SubCategoryWithParentVO, _Mapping]]] = ...) -> None: ...

class GetNeo4jSyncCategoriesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[CategorySyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[CategorySyncVO, _Mapping]]] = ...) -> None: ...

class GetNeo4jSyncSubCategoriesResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: _containers.RepeatedCompositeFieldContainer[SubCategorySyncVO]
    def __init__(self, data: _Optional[_Iterable[_Union[SubCategorySyncVO, _Mapping]]] = ...) -> None: ...

class GetCategoryReferenceBySubCategoryIdResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: CategoryReferenceVO
    def __init__(self, data: _Optional[_Union[CategoryReferenceVO, _Mapping]] = ...) -> None: ...

class BatchIdsDTO(_message.Message):
    __slots__ = ()
    IDS_FIELD_NUMBER: _ClassVar[int]
    ids: _containers.RepeatedScalarFieldContainer[int]
    def __init__(self, ids: _Optional[_Iterable[int]] = ...) -> None: ...

class CategoryReferenceVO(_message.Message):
    __slots__ = ()
    ID_FIELD_NUMBER: _ClassVar[int]
    LINK_FIELD_NUMBER: _ClassVar[int]
    PDF_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    id: int
    link: str
    pdf: str
    sub_category_id: int
    type: str
    def __init__(self, id: _Optional[int] = ..., link: _Optional[str] = ..., pdf: _Optional[str] = ..., sub_category_id: _Optional[int] = ..., type: _Optional[str] = ...) -> None: ...

class CategorySyncVO(_message.Message):
    __slots__ = ()
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    UPDATE_TIME_FIELD_NUMBER: _ClassVar[int]
    id: int
    name: str
    update_time: str
    def __init__(self, id: _Optional[int] = ..., name: _Optional[str] = ..., update_time: _Optional[str] = ...) -> None: ...

class CategoryVO(_message.Message):
    __slots__ = ()
    CREATE_TIME_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORIES_FIELD_NUMBER: _ClassVar[int]
    UPDATE_TIME_FIELD_NUMBER: _ClassVar[int]
    create_time: str
    id: int
    name: str
    sub_categories: _containers.RepeatedCompositeFieldContainer[SubCategoryVO]
    update_time: str
    def __init__(self, create_time: _Optional[str] = ..., id: _Optional[int] = ..., name: _Optional[str] = ..., sub_categories: _Optional[_Iterable[_Union[SubCategoryVO, _Mapping]]] = ..., update_time: _Optional[str] = ...) -> None: ...

class SubCategorySyncVO(_message.Message):
    __slots__ = ()
    CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    UPDATE_TIME_FIELD_NUMBER: _ClassVar[int]
    category_id: int
    id: int
    name: str
    update_time: str
    def __init__(self, category_id: _Optional[int] = ..., id: _Optional[int] = ..., name: _Optional[str] = ..., update_time: _Optional[str] = ...) -> None: ...

class SubCategoryVO(_message.Message):
    __slots__ = ()
    CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    CREATE_TIME_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    UPDATE_TIME_FIELD_NUMBER: _ClassVar[int]
    category_id: int
    create_time: str
    id: int
    name: str
    update_time: str
    def __init__(self, category_id: _Optional[int] = ..., create_time: _Optional[str] = ..., id: _Optional[int] = ..., name: _Optional[str] = ..., update_time: _Optional[str] = ...) -> None: ...

class SubCategoryWithParentVO(_message.Message):
    __slots__ = ()
    CATEGORY_ID_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    CREATE_TIME_FIELD_NUMBER: _ClassVar[int]
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    UPDATE_TIME_FIELD_NUMBER: _ClassVar[int]
    category_id: int
    category_name: str
    create_time: str
    id: int
    name: str
    update_time: str
    def __init__(self, category_id: _Optional[int] = ..., category_name: _Optional[str] = ..., create_time: _Optional[str] = ..., id: _Optional[int] = ..., name: _Optional[str] = ..., update_time: _Optional[str] = ...) -> None: ...
