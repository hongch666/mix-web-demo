from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class EnhanceGraphRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    KEYWORD_FIELD_NUMBER: _ClassVar[int]
    ARTICLE_IDS_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    MODE_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    keyword: str
    article_ids: _containers.RepeatedScalarFieldContainer[int]
    category_name: str
    sub_category_name: str
    tags: _containers.RepeatedScalarFieldContainer[str]
    limit: int
    mode: str
    def __init__(self, user_id: _Optional[int] = ..., keyword: _Optional[str] = ..., article_ids: _Optional[_Iterable[int]] = ..., category_name: _Optional[str] = ..., sub_category_name: _Optional[str] = ..., tags: _Optional[_Iterable[str]] = ..., limit: _Optional[int] = ..., mode: _Optional[str] = ...) -> None: ...

class GraphRelation(_message.Message):
    __slots__ = ()
    TYPE_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    SCORE_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    type: str
    name: str
    score: float
    reason: str
    def __init__(self, type: _Optional[str] = ..., name: _Optional[str] = ..., score: _Optional[float] = ..., reason: _Optional[str] = ...) -> None: ...

class GraphEnhanceItem(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    GRAPH_SCORE_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    RELATIONS_FIELD_NUMBER: _ClassVar[int]
    MATCHED_TAGS_FIELD_NUMBER: _ClassVar[int]
    MATCHED_PATHS_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    graph_score: float
    reason: str
    relations: _containers.RepeatedCompositeFieldContainer[GraphRelation]
    matched_tags: _containers.RepeatedScalarFieldContainer[str]
    matched_paths: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, article_id: _Optional[int] = ..., graph_score: _Optional[float] = ..., reason: _Optional[str] = ..., relations: _Optional[_Iterable[_Union[GraphRelation, _Mapping]]] = ..., matched_tags: _Optional[_Iterable[str]] = ..., matched_paths: _Optional[_Iterable[str]] = ...) -> None: ...

class EnhanceGraphResponse(_message.Message):
    __slots__ = ()
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[GraphEnhanceItem]
    def __init__(self, items: _Optional[_Iterable[_Union[GraphEnhanceItem, _Mapping]]] = ...) -> None: ...

class EnhanceVectorRequest(_message.Message):
    __slots__ = ()
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    KEYWORD_FIELD_NUMBER: _ClassVar[int]
    ARTICLE_IDS_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    TOP_K_FIELD_NUMBER: _ClassVar[int]
    MODE_FIELD_NUMBER: _ClassVar[int]
    user_id: int
    keyword: str
    article_ids: _containers.RepeatedScalarFieldContainer[int]
    category_name: str
    sub_category_name: str
    tags: _containers.RepeatedScalarFieldContainer[str]
    limit: int
    top_k: int
    mode: str
    def __init__(self, user_id: _Optional[int] = ..., keyword: _Optional[str] = ..., article_ids: _Optional[_Iterable[int]] = ..., category_name: _Optional[str] = ..., sub_category_name: _Optional[str] = ..., tags: _Optional[_Iterable[str]] = ..., limit: _Optional[int] = ..., top_k: _Optional[int] = ..., mode: _Optional[str] = ...) -> None: ...

class VectorMatchedChunk(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    CHUNK_INDEX_FIELD_NUMBER: _ClassVar[int]
    SCORE_FIELD_NUMBER: _ClassVar[int]
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    title: str
    chunk_index: int
    score: float
    content: str
    def __init__(self, article_id: _Optional[int] = ..., title: _Optional[str] = ..., chunk_index: _Optional[int] = ..., score: _Optional[float] = ..., content: _Optional[str] = ...) -> None: ...

class VectorEnhanceItem(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    VECTOR_SCORE_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    MATCHED_CHUNKS_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    vector_score: float
    reason: str
    matched_chunks: _containers.RepeatedCompositeFieldContainer[VectorMatchedChunk]
    def __init__(self, article_id: _Optional[int] = ..., vector_score: _Optional[float] = ..., reason: _Optional[str] = ..., matched_chunks: _Optional[_Iterable[_Union[VectorMatchedChunk, _Mapping]]] = ...) -> None: ...

class EnhanceVectorResponse(_message.Message):
    __slots__ = ()
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[VectorEnhanceItem]
    def __init__(self, items: _Optional[_Iterable[_Union[VectorEnhanceItem, _Mapping]]] = ...) -> None: ...

class GetSearchWeightsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class ScoreWeightItem(_message.Message):
    __slots__ = ()
    KEY_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    key: str
    value: float
    description: str
    def __init__(self, key: _Optional[str] = ..., value: _Optional[float] = ..., description: _Optional[str] = ...) -> None: ...

class GetSearchWeightsResponse(_message.Message):
    __slots__ = ()
    WEIGHTS_FIELD_NUMBER: _ClassVar[int]
    weights: _containers.RepeatedCompositeFieldContainer[ScoreWeightItem]
    def __init__(self, weights: _Optional[_Iterable[_Union[ScoreWeightItem, _Mapping]]] = ...) -> None: ...

class GetSearchScriptRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSearchScriptResponse(_message.Message):
    __slots__ = ()
    ES_SCRIPT_FIELD_NUMBER: _ClassVar[int]
    es_script: str
    def __init__(self, es_script: _Optional[str] = ...) -> None: ...

class GetSearchScriptParamsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class ScriptParamItem(_message.Message):
    __slots__ = ()
    WEIGHT_KEY_FIELD_NUMBER: _ClassVar[int]
    PARAM_NAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    weight_key: str
    param_name: str
    description: str
    def __init__(self, weight_key: _Optional[str] = ..., param_name: _Optional[str] = ..., description: _Optional[str] = ...) -> None: ...

class GetSearchScriptParamsResponse(_message.Message):
    __slots__ = ()
    SCRIPT_PARAMS_FIELD_NUMBER: _ClassVar[int]
    script_params: _containers.RepeatedCompositeFieldContainer[ScriptParamItem]
    def __init__(self, script_params: _Optional[_Iterable[_Union[ScriptParamItem, _Mapping]]] = ...) -> None: ...
