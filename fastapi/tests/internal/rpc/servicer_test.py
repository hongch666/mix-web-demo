from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import grpc
import pytest
from pydantic import ValidationError

import app.internal.rpc.servicer as servicer_mod

from app.core.errors import BusinessException
from app.internal.rpc import SearchInternalServicer, searchInternalPb2 as pb2
from app.internal.schemas import GraphSearchEnhanceResp, VectorSearchEnhanceResp


class _AbortError(Exception):
    """模拟 gRPC ServicerContext.abort 终止当前调用的异常"""


class _FakeContext:
    """捕获 abort 调用状态码与详情并抛出 _AbortError 的测试上下文"""

    def __init__(self) -> None:
        """初始化空的错误码与详情字段"""
        self.code: grpc.StatusCode | None = None
        self.details: str = ""

    async def abort(self, code: grpc.StatusCode, details: str) -> Any:
        """记录错误码与详情并抛出 _AbortError 模拟终止"""
        self.code = code
        self.details = details
        raise _AbortError(details)


def _build_vector_resp() -> VectorSearchEnhanceResp:
    """构造包含片段与空片段两组条目的向量增强响应 DTO"""
    return VectorSearchEnhanceResp(
        items=[
            {
                "articleId": 11,
                "vectorScore": 0.92,
                "reason": "语义相关",
                "matchedChunks": [
                    {
                        "articleId": 11,
                        "title": "标题A",
                        "chunkIndex": 2,
                        "score": 0.88,
                        "content": "正文片段",
                    }
                ],
            },
            {
                "articleId": 12,
                "vectorScore": 0.5,
                "reason": "",
                "matchedChunks": [],
            },
        ]
    )


def _build_graph_resp() -> GraphSearchEnhanceResp:
    """构造包含关系证据与标签的图谱增强响应 DTO"""
    return GraphSearchEnhanceResp(
        items=[
            {
                "articleId": 21,
                "graphScore": 0.75,
                "reason": "标签匹配",
                "relations": [
                    {
                        "type": "TAG",
                        "name": "Go",
                        "score": 0.6,
                        "reason": "同标签",
                    }
                ],
                "matchedTags": ["Go", "微服务"],
                "matchedPaths": ["u-Go-a"],
            }
        ]
    )


@pytest.mark.anyio
async def test_enhance_vector_maps_request_and_response_fields() -> None:
    """验证向量增强 gRPC 请求字段透传与嵌套响应组装"""
    service = SimpleNamespace(enhance=AsyncMock(return_value=_build_vector_resp()))
    servicer = SearchInternalServicer(vector_service=service)
    ctx = _FakeContext()

    resp = await servicer.EnhanceVector(
        pb2.EnhanceVectorRequest(
            user_id=7,
            keyword="gRPC",
            article_ids=[11, 12],
            category_name="后端",
            sub_category_name="架构",
            tags=["rpc"],
            limit=20,
            top_k=30,
            mode="hybrid",
        ),
        ctx,
    )

    assert resp.items[0].article_id == 11
    assert resp.items[0].vector_score == pytest.approx(0.92)
    assert resp.items[0].matched_chunks[0].chunk_index == 2
    assert resp.items[0].matched_chunks[0].content == "正文片段"
    assert resp.items[1].matched_chunks == []
    req = service.enhance.call_args.args[0]
    assert req.userId == 7 and req.articleIds == [11, 12] and req.topK == 30
    assert req.categoryName == "后端" and req.subCategoryName == "架构"


@pytest.mark.anyio
async def test_enhance_graph_maps_relations_tags_and_paths() -> None:
    """验证图谱增强关系列表、标签与路径列表字段映射"""
    service = SimpleNamespace(enhance=AsyncMock(return_value=_build_graph_resp()))
    servicer = SearchInternalServicer(graph_service=service)
    ctx = _FakeContext()

    resp = await servicer.EnhanceGraph(
        pb2.EnhanceGraphRequest(
            user_id=8,
            keyword="图谱",
            article_ids=[21],
            limit=10,
            mode="keyword",
        ),
        ctx,
    )

    assert resp.items[0].article_id == 21
    assert resp.items[0].graph_score == pytest.approx(0.75)
    assert resp.items[0].relations[0].name == "Go"
    assert list(resp.items[0].matched_tags) == ["Go", "微服务"]
    assert list(resp.items[0].matched_paths) == ["u-Go-a"]


@pytest.mark.anyio
async def test_algorithm_methods_return_weights_script_and_params() -> None:
    """验证权重、脚本与参数映射三个 RPC 的字段转换"""
    algo = SimpleNamespace(
        get_weights=lambda: {
            "weights": [{"key": "es_score_weight", "value": 1.2, "description": "ES分"}]
        },
        get_es_script=lambda: {"es_script": "return doc['a'].value"},
        get_script_params=lambda: {
            "script_params": [
                {
                    "weight_key": "es_score_weight",
                    "param_name": "esW",
                    "description": "权重",
                }
            ]
        },
    )
    servicer = SearchInternalServicer(algorithm_service=algo)
    ctx = _FakeContext()

    w = await servicer.GetSearchWeights(pb2.GetSearchWeightsRequest(), ctx)
    s = await servicer.GetSearchScript(pb2.GetSearchScriptRequest(), ctx)
    p = await servicer.GetSearchScriptParams(pb2.GetSearchScriptParamsRequest(), ctx)

    assert w.weights[0].key == "es_score_weight" and w.weights[
        0
    ].value == pytest.approx(1.2)
    assert s.es_script == "return doc['a'].value"
    assert p.script_params[0].param_name == "esW"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status_code", "expected_grpc"),
    [
        (400, grpc.StatusCode.INVALID_ARGUMENT),
        (401, grpc.StatusCode.UNAUTHENTICATED),
        (403, grpc.StatusCode.PERMISSION_DENIED),
        (404, grpc.StatusCode.NOT_FOUND),
        (409, grpc.StatusCode.ALREADY_EXISTS),
        (422, grpc.StatusCode.FAILED_PRECONDITION),
        (503, grpc.StatusCode.UNAVAILABLE),
        (500, grpc.StatusCode.INTERNAL),
    ],
)
async def test_business_exception_maps_to_expected_grpc_code(
    status_code: int, expected_grpc: grpc.StatusCode
) -> None:
    """验证 BusinessException HTTP 状态码到 gRPC 状态码映射表"""
    service = SimpleNamespace(
        enhance=AsyncMock(side_effect=BusinessException("业务失败原因", status_code))
    )
    servicer = SearchInternalServicer(vector_service=service)
    ctx = _FakeContext()

    with pytest.raises(_AbortError):
        await servicer.EnhanceVector(
            pb2.EnhanceVectorRequest(keyword="k", article_ids=[1]), ctx
        )

    assert ctx.code == expected_grpc
    assert f"[{status_code}]" in ctx.details


@pytest.mark.anyio
async def test_unexpected_and_validation_errors_map_to_internal_and_invalid_argument() -> (
    None
):
    """验证普通异常映射 INTERNAL、Pydantic 校验错误映射 INVALID_ARGUMENT"""
    bad = SimpleNamespace(enhance=AsyncMock(side_effect=ValueError("boom")))
    ctx1 = _FakeContext()
    with pytest.raises(_AbortError):
        await SearchInternalServicer(vector_service=bad).EnhanceVector(
            pb2.EnhanceVectorRequest(keyword="k", article_ids=[1]), ctx1
        )
    assert ctx1.code == grpc.StatusCode.INTERNAL

    validation_error: ValidationError | None = None
    try:
        VectorSearchEnhanceResp.model_validate({"items": "not-a-list"})
    except ValidationError as exc:
        validation_error = exc
    assert validation_error is not None

    invalid = SimpleNamespace(enhance=AsyncMock(side_effect=validation_error))
    ctx2 = _FakeContext()
    with pytest.raises(_AbortError):
        await SearchInternalServicer(vector_service=invalid).EnhanceVector(
            pb2.EnhanceVectorRequest(keyword="k", article_ids=[1]), ctx2
        )
    assert ctx2.code == grpc.StatusCode.INVALID_ARGUMENT


def test_lazy_service_resolution_caches_singleton(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证未注入服务时经装配函数懒加载一次并缓存后续复用"""
    calls: list[str] = []
    fake_vec = SimpleNamespace(name="vec")
    fake_graph = SimpleNamespace(name="graph")
    fake_algo = SimpleNamespace(name="algo")

    def make_resolver(tag: str, obj: Any) -> Any:
        def resolve() -> Any:
            calls.append(tag)
            return obj

        return resolve

    monkeypatch.setattr(
        servicer_mod, "resolve_vector_search_service", make_resolver("v", fake_vec)
    )
    monkeypatch.setattr(
        servicer_mod, "resolve_graph_search_service", make_resolver("g", fake_graph)
    )
    monkeypatch.setattr(
        servicer_mod, "resolve_algorithm_service", make_resolver("a", fake_algo)
    )

    servicer = SearchInternalServicer()
    assert servicer._get_vector_service() is fake_vec
    assert servicer._get_vector_service() is fake_vec
    assert servicer._get_graph_service() is fake_graph
    assert servicer._get_algorithm_service() is fake_algo
    assert calls == ["v", "g", "a"]
