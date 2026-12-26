from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import grpc
import pytest
from pydantic import ValidationError

import app.internal.rpc.servicer as servicer_mod
from app.core.errors import BusinessException
from app.internal.rpc import (
    AiInternalServicer,
    AnalyzeInternalServicer,
    SearchInternalServicer,
    aiPb2 as ai_pb,
    analyzePb2 as analyze_pb,
    searchPb2 as pb2,
)
from app.internal.schemas import (
    GraphSearchEnhanceReq,
    GraphSearchEnhanceResp,
    VectorSearchEnhanceResp,
)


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
            body=pb2.VectorSearchEnhanceReq(
                user_id=7,
                keyword="gRPC",
                article_ids=[11, 12],
                category_name="后端",
                sub_category_name="架构",
                tags=["rpc"],
                limit=20,
                top_k=30,
                mode="hybrid",
            )
        ),
        ctx,
    )

    assert resp.data.items[0].article_id == 11
    assert resp.data.items[0].vector_score == pytest.approx(0.92)
    assert resp.data.items[0].matched_chunks[0].chunk_index == 2
    assert resp.data.items[0].matched_chunks[0].content == "正文片段"
    assert resp.data.items[1].matched_chunks == []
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
            body=pb2.GraphSearchEnhanceReq(
                user_id=8,
                keyword="图谱",
                article_ids=[21],
                limit=10,
                mode="keyword",
            )
        ),
        ctx,
    )

    assert resp.data.items[0].article_id == 21
    assert resp.data.items[0].graph_score == pytest.approx(0.75)
    assert resp.data.items[0].relations[0].name == "Go"
    assert list(resp.data.items[0].matched_tags) == ["Go", "微服务"]
    assert list(resp.data.items[0].matched_paths) == ["u-Go-a"]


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

    assert w.data.weights[0].key == "es_score_weight" and w.data.weights[
        0
    ].value == pytest.approx(1.2)
    assert s.data.es_script == "return doc['a'].value"
    assert p.data.script_params[0].param_name == "esW"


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
            pb2.EnhanceVectorRequest(
                body=pb2.VectorSearchEnhanceReq(keyword="k", article_ids=[1])
            ),
            ctx,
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
            pb2.EnhanceVectorRequest(
                body=pb2.VectorSearchEnhanceReq(keyword="k", article_ids=[1])
            ),
            ctx1,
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
            pb2.EnhanceVectorRequest(
                body=pb2.VectorSearchEnhanceReq(keyword="k", article_ids=[1])
            ),
            ctx2,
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


@pytest.mark.anyio
async def test_ai_servicer_returns_configured_user_ids_and_lazy_singleton(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 GetConfiguredUserIds 返回强类型 data 整型数组且缺省经装配层懒加载单例"""
    registry = SimpleNamespace(
        configs=AsyncMock(
            return_value=[
                SimpleNamespace(user_id=3),
                SimpleNamespace(user_id=11),
            ]
        )
    )
    ctx = _FakeContext()
    resp = await AiInternalServicer(registry=registry).GetConfiguredUserIds(  # type: ignore[arg-type]
        ai_pb.GetConfiguredUserIdsRequest(), ctx
    )
    assert list(resp.data) == [3, 11]

    resolver = Mock(return_value=registry)
    monkeypatch.setattr(servicer_mod, "resolve_ai_service_registry", resolver)
    lazy = AiInternalServicer()
    assert lazy._get_registry() is registry
    assert lazy._get_registry() is registry
    resolver.assert_called_once_with()


@pytest.mark.anyio
async def test_ai_servicer_maps_business_and_internal_errors() -> None:
    """验证 Ai Servicer 业务异常带状态码前缀、未预期异常对外隐藏内部细节"""
    biz = SimpleNamespace(
        configs=AsyncMock(side_effect=BusinessException("模型配置不可用", 503))
    )
    ctx1 = _FakeContext()
    with pytest.raises(_AbortError):
        await AiInternalServicer(registry=biz).GetConfiguredUserIds(  # type: ignore[arg-type]
            ai_pb.GetConfiguredUserIdsRequest(), ctx1
        )
    assert ctx1.code == grpc.StatusCode.UNAVAILABLE
    assert ctx1.details == "[503] 模型配置不可用"

    bad = SimpleNamespace(configs=AsyncMock(side_effect=RuntimeError("db-pwd-detail")))
    ctx2 = _FakeContext()
    with pytest.raises(_AbortError):
        await AiInternalServicer(registry=bad).GetConfiguredUserIds(  # type: ignore[arg-type]
            ai_pb.GetConfiguredUserIdsRequest(), ctx2
        )
    assert ctx2.code == grpc.StatusCode.INTERNAL
    assert "db-pwd-detail" not in ctx2.details and "[500]" in ctx2.details


@pytest.mark.anyio
async def test_analyze_servicer_returns_url_or_null_and_maps_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 GetWordcloudUrl 返回纯 URL 字符串或未设置 data 并支持异常映射与懒加载"""
    svc = SimpleNamespace(
        get_current_wordcloud_url=AsyncMock(return_value="https://oss.example/wc.png")
    )
    ctx = _FakeContext()
    resp = await AnalyzeInternalServicer(analyze_service=svc).GetWordcloudUrl(  # type: ignore[arg-type]
        analyze_pb.GetWordcloudUrlRequest(), ctx
    )
    assert resp.HasField("data") is True
    assert resp.data == "https://oss.example/wc.png"

    svc_none = SimpleNamespace(get_current_wordcloud_url=AsyncMock(return_value=None))
    resp_none = await AnalyzeInternalServicer(analyze_service=svc_none).GetWordcloudUrl(  # type: ignore[arg-type]
        analyze_pb.GetWordcloudUrlRequest(), _FakeContext()
    )
    assert resp_none.HasField("data") is False

    svc_err = SimpleNamespace(
        get_current_wordcloud_url=AsyncMock(
            side_effect=BusinessException("缓存故障", 503)
        )
    )
    ctx_err = _FakeContext()
    with pytest.raises(_AbortError):
        await AnalyzeInternalServicer(analyze_service=svc_err).GetWordcloudUrl(  # type: ignore[arg-type]
            analyze_pb.GetWordcloudUrlRequest(), ctx_err
        )
    assert (
        ctx_err.code == grpc.StatusCode.UNAVAILABLE
        and ctx_err.details == "[503] 缓存故障"
    )

    resolver = Mock(return_value=svc)
    monkeypatch.setattr(servicer_mod, "resolve_analyze_service", resolver)
    lazy = AnalyzeInternalServicer()
    assert lazy._get_analyze_service() is svc
    assert lazy._get_analyze_service() is svc
    resolver.assert_called_once_with()


class _FakeTaskService:
    """同步记录触发参数并把测试协程投递到 add_task 的任务服务桩"""

    def __init__(self) -> None:
        """初始化调用记录列表"""
        self.calls: list[tuple[str, Any]] = []
        self.fail_with: Exception | None = None

    def trigger_update_analyze_caches(self, bt: Any) -> None:
        """投递更新缓存假任务"""
        self._dispatch(bt, "update")

    def trigger_vector_sync(self, bt: Any) -> None:
        """投递向量同步假任务"""
        self._dispatch(bt, "vector")

    def trigger_init_hash_cache(self, bt: Any) -> None:
        """投递 hash 初始化假任务"""
        self._dispatch(bt, "hash")

    def trigger_clear_analyze_caches(self, bt: Any) -> None:
        """投递清缓存假任务"""
        self._dispatch(bt, "clear")

    def trigger_neo4j_sync(self, bt: Any, force_full: bool) -> None:
        """投递 Neo4j 同步假任务并记录 force_full"""
        self.calls.append(("neo4j", force_full))
        if self.fail_with is not None:
            raise self.fail_with

    def trigger_warehouse_sync(self, bt: Any) -> None:
        """投递数仓同步假任务"""
        self._dispatch(bt, "warehouse")

    def _dispatch(self, bt: Any, name: str) -> None:
        """通过 BackgroundTasks 适配器投递一个立即完成的协程"""
        self.calls.append((name, None))
        if self.fail_with is not None:
            raise self.fail_with
        bt.add_task(self._noop)

    async def _noop(self) -> None:
        """空任务协程供 asyncio 调度执行"""
        return None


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
        (429, grpc.StatusCode.RESOURCE_EXHAUSTED),
        (500, grpc.StatusCode.INTERNAL),
        (503, grpc.StatusCode.UNAVAILABLE),
        (418, grpc.StatusCode.INTERNAL),
    ],
)
async def test_abort_with_error_business_validation_and_unknown(
    status_code: int, expected_grpc: grpc.StatusCode
) -> None:
    """验证 _abort_with_error 对各类 HTTP 状态码映射、ValidationError 与未预期异常的覆盖"""
    ctx = _FakeContext()
    with pytest.raises(_AbortError):
        await servicer_mod._abort_with_error(
            ctx, BusinessException("业务错误", status_code)
        )  # type: ignore[arg-type]
    assert ctx.code == expected_grpc and ctx.details.startswith(f"[{status_code}]")

    vctx = _FakeContext()
    try:
        GraphSearchEnhanceReq.model_validate({"userId": "definitely-not-an-int"})
    except ValidationError as ve:
        with pytest.raises(_AbortError):
            await servicer_mod._abort_with_error(vctx, ve)  # type: ignore[arg-type]
    assert (
        vctx.code == grpc.StatusCode.INVALID_ARGUMENT and "错误字段数" in vctx.details
    )

    uctx = _FakeContext()
    with pytest.raises(_AbortError):
        await servicer_mod._abort_with_error(uctx, KeyError("missing"))  # type: ignore[arg-type]
    assert uctx.code == grpc.StatusCode.INTERNAL and "KeyError" in uctx.details
