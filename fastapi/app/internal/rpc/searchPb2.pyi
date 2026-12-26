from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class EnhanceGraphRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: GraphSearchEnhanceReq
    def __init__(self, body: _Optional[_Union[GraphSearchEnhanceReq, _Mapping]] = ...) -> None: ...

class EnhanceVectorRequest(_message.Message):
    __slots__ = ()
    BODY_FIELD_NUMBER: _ClassVar[int]
    body: VectorSearchEnhanceReq
    def __init__(self, body: _Optional[_Union[VectorSearchEnhanceReq, _Mapping]] = ...) -> None: ...

class GetSearchWeightsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSearchScriptRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class GetSearchScriptParamsRequest(_message.Message):
    __slots__ = ()
    def __init__(self) -> None: ...

class EnhanceGraphResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: GraphSearchEnhanceResp
    def __init__(self, data: _Optional[_Union[GraphSearchEnhanceResp, _Mapping]] = ...) -> None: ...

class EnhanceVectorResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: VectorSearchEnhanceResp
    def __init__(self, data: _Optional[_Union[VectorSearchEnhanceResp, _Mapping]] = ...) -> None: ...

class GetSearchWeightsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: SearchWeightsResponse
    def __init__(self, data: _Optional[_Union[SearchWeightsResponse, _Mapping]] = ...) -> None: ...

class GetSearchScriptResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: SearchScriptResponse
    def __init__(self, data: _Optional[_Union[SearchScriptResponse, _Mapping]] = ...) -> None: ...

class GetSearchScriptParamsResponse(_message.Message):
    __slots__ = ()
    DATA_FIELD_NUMBER: _ClassVar[int]
    data: ScriptParamsResponse
    def __init__(self, data: _Optional[_Union[ScriptParamsResponse, _Mapping]] = ...) -> None: ...

class GraphRelationDTO(_message.Message):
    __slots__ = ()
    NAME_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    SCORE_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    name: str
    reason: str
    score: float
    type: str
    def __init__(self, name: _Optional[str] = ..., reason: _Optional[str] = ..., score: _Optional[float] = ..., type: _Optional[str] = ...) -> None: ...

class GraphSearchEnhanceItemDTO(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    GRAPH_SCORE_FIELD_NUMBER: _ClassVar[int]
    MATCHED_PATHS_FIELD_NUMBER: _ClassVar[int]
    MATCHED_TAGS_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    RELATIONS_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    graph_score: float
    matched_paths: _containers.RepeatedScalarFieldContainer[str]
    matched_tags: _containers.RepeatedScalarFieldContainer[str]
    reason: str
    relations: _containers.RepeatedCompositeFieldContainer[GraphRelationDTO]
    def __init__(self, article_id: _Optional[int] = ..., graph_score: _Optional[float] = ..., matched_paths: _Optional[_Iterable[str]] = ..., matched_tags: _Optional[_Iterable[str]] = ..., reason: _Optional[str] = ..., relations: _Optional[_Iterable[_Union[GraphRelationDTO, _Mapping]]] = ...) -> None: ...

class GraphSearchEnhanceReq(_message.Message):
    __slots__ = ()
    ARTICLE_IDS_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    KEYWORD_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    MODE_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    article_ids: _containers.RepeatedScalarFieldContainer[int]
    category_name: str
    keyword: str
    limit: int
    mode: str
    sub_category_name: str
    tags: _containers.RepeatedScalarFieldContainer[str]
    user_id: int
    def __init__(self, article_ids: _Optional[_Iterable[int]] = ..., category_name: _Optional[str] = ..., keyword: _Optional[str] = ..., limit: _Optional[int] = ..., mode: _Optional[str] = ..., sub_category_name: _Optional[str] = ..., tags: _Optional[_Iterable[str]] = ..., user_id: _Optional[int] = ...) -> None: ...

class GraphSearchEnhanceResp(_message.Message):
    __slots__ = ()
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[GraphSearchEnhanceItemDTO]
    def __init__(self, items: _Optional[_Iterable[_Union[GraphSearchEnhanceItemDTO, _Mapping]]] = ...) -> None: ...

class ScoreWeightItem(_message.Message):
    __slots__ = ()
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    KEY_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    description: str
    key: str
    value: float
    def __init__(self, description: _Optional[str] = ..., key: _Optional[str] = ..., value: _Optional[float] = ...) -> None: ...

class ScriptParamItem(_message.Message):
    __slots__ = ()
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    PARAM_NAME_FIELD_NUMBER: _ClassVar[int]
    WEIGHT_KEY_FIELD_NUMBER: _ClassVar[int]
    description: str
    param_name: str
    weight_key: str
    def __init__(self, description: _Optional[str] = ..., param_name: _Optional[str] = ..., weight_key: _Optional[str] = ...) -> None: ...

class ScriptParamsResponse(_message.Message):
    __slots__ = ()
    SCRIPT_PARAMS_FIELD_NUMBER: _ClassVar[int]
    script_params: _containers.RepeatedCompositeFieldContainer[ScriptParamItem]
    def __init__(self, script_params: _Optional[_Iterable[_Union[ScriptParamItem, _Mapping]]] = ...) -> None: ...

class SearchScriptResponse(_message.Message):
    __slots__ = ()
    ES_SCRIPT_FIELD_NUMBER: _ClassVar[int]
    es_script: str
    def __init__(self, es_script: _Optional[str] = ...) -> None: ...

class SearchWeightsResponse(_message.Message):
    __slots__ = ()
    WEIGHTS_FIELD_NUMBER: _ClassVar[int]
    weights: _containers.RepeatedCompositeFieldContainer[ScoreWeightItem]
    def __init__(self, weights: _Optional[_Iterable[_Union[ScoreWeightItem, _Mapping]]] = ...) -> None: ...

class VectorMatchedChunkDTO(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    CHUNK_INDEX_FIELD_NUMBER: _ClassVar[int]
    CONTENT_FIELD_NUMBER: _ClassVar[int]
    SCORE_FIELD_NUMBER: _ClassVar[int]
    TITLE_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    chunk_index: int
    content: str
    score: float
    title: str
    def __init__(self, article_id: _Optional[int] = ..., chunk_index: _Optional[int] = ..., content: _Optional[str] = ..., score: _Optional[float] = ..., title: _Optional[str] = ...) -> None: ...

class VectorSearchEnhanceItemDTO(_message.Message):
    __slots__ = ()
    ARTICLE_ID_FIELD_NUMBER: _ClassVar[int]
    MATCHED_CHUNKS_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    VECTOR_SCORE_FIELD_NUMBER: _ClassVar[int]
    article_id: int
    matched_chunks: _containers.RepeatedCompositeFieldContainer[VectorMatchedChunkDTO]
    reason: str
    vector_score: float
    def __init__(self, article_id: _Optional[int] = ..., matched_chunks: _Optional[_Iterable[_Union[VectorMatchedChunkDTO, _Mapping]]] = ..., reason: _Optional[str] = ..., vector_score: _Optional[float] = ...) -> None: ...

class VectorSearchEnhanceReq(_message.Message):
    __slots__ = ()
    ARTICLE_IDS_FIELD_NUMBER: _ClassVar[int]
    CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    KEYWORD_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    MODE_FIELD_NUMBER: _ClassVar[int]
    SUB_CATEGORY_NAME_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    TOP_K_FIELD_NUMBER: _ClassVar[int]
    USER_ID_FIELD_NUMBER: _ClassVar[int]
    article_ids: _containers.RepeatedScalarFieldContainer[int]
    category_name: str
    keyword: str
    limit: int
    mode: str
    sub_category_name: str
    tags: _containers.RepeatedScalarFieldContainer[str]
    top_k: int
    user_id: int
    def __init__(self, article_ids: _Optional[_Iterable[int]] = ..., category_name: _Optional[str] = ..., keyword: _Optional[str] = ..., limit: _Optional[int] = ..., mode: _Optional[str] = ..., sub_category_name: _Optional[str] = ..., tags: _Optional[_Iterable[str]] = ..., top_k: _Optional[int] = ..., user_id: _Optional[int] = ...) -> None: ...

class VectorSearchEnhanceResp(_message.Message):
    __slots__ = ()
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[VectorSearchEnhanceItemDTO]
    def __init__(self, items: _Optional[_Iterable[_Union[VectorSearchEnhanceItemDTO, _Mapping]]] = ...) -> None: ...
