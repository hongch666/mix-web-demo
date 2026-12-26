import grpc
from pydantic import ValidationError

from app.core.errors import BusinessException
from app.dependencies import (
    resolve_ai_service_registry,
    resolve_algorithm_service,
    resolve_analyze_service,
    resolve_graph_search_service,
    resolve_vector_search_service,
)
from app.internal.schemas import (
    GraphSearchEnhanceReq,
    GraphSearchEnhanceResp,
    ScriptParamsResponse,
    SearchScriptResponse,
    SearchWeightsResponse,
    VectorSearchEnhanceReq,
    VectorSearchEnhanceResp,
)
from app.internal.services import (
    AiServiceRegistry,
    AlgorithmService,
    AnalyzeService,
    GraphSearchService,
    VectorSearchService,
)

from . import (
    aiPb2 as ai_pb,
    aiPb2Grpc as ai_pb_grpc,
    analyzePb2 as analyze_pb,
    analyzePb2Grpc as analyze_pb_grpc,
    searchPb2 as pb2,
    searchPb2Grpc as pb2_grpc,
)

_HTTP_TO_GRPC_CODE: dict[int, grpc.StatusCode] = {
    400: grpc.StatusCode.INVALID_ARGUMENT,
    401: grpc.StatusCode.UNAUTHENTICATED,
    403: grpc.StatusCode.PERMISSION_DENIED,
    404: grpc.StatusCode.NOT_FOUND,
    409: grpc.StatusCode.ALREADY_EXISTS,
    422: grpc.StatusCode.FAILED_PRECONDITION,
    429: grpc.StatusCode.RESOURCE_EXHAUSTED,
    502: grpc.StatusCode.INTERNAL,
    503: grpc.StatusCode.UNAVAILABLE,
}


async def _abort_with_error(context: grpc.aio.ServicerContext, exc: Exception) -> None:
    """统一把业务异常、参数校验异常与未预期异常映射为带 [httpStatus] 详情的 gRPC 状态并终止调用"""
    if isinstance(exc, BusinessException):
        code = _HTTP_TO_GRPC_CODE.get(int(exc.status_code), grpc.StatusCode.INTERNAL)
        await context.abort(code, f"[{exc.status_code}] {exc.message}")
        return
    if isinstance(exc, ValidationError):
        await context.abort(
            grpc.StatusCode.INVALID_ARGUMENT,
            f"[400] 请求参数校验失败，错误字段数 {exc.error_count()}",
        )
        return
    await context.abort(grpc.StatusCode.INTERNAL, f"[500] {type(exc).__name__}")


# 持有运行中后台任务强引用的模块级集合，防止任务被 GC 提前回收并支持停机统一清理


class SearchInternalServicer(pb2_grpc.SearchInternalServiceServicer):
    """搜索内部接口的 gRPC 适配器，复用与 HTTP 路由相同的 Service 单例与业务逻辑"""

    def __init__(
        self,
        vector_service: VectorSearchService | None = None,
        graph_service: GraphSearchService | None = None,
        algorithm_service: AlgorithmService | None = None,
    ) -> None:
        """注入可选的向量、图谱与算法服务实例，缺省时首次调用经装配层懒加载单例"""
        self._vector_service = vector_service
        self._graph_service = graph_service
        self._algorithm_service = algorithm_service

    async def EnhanceGraph(
        self, request: pb2.EnhanceGraphRequest, context: grpc.aio.ServicerContext
    ) -> pb2.EnhanceGraphResponse:
        """处理图谱搜索增强 RPC 并返回与 HTTP 口径一致的关系与得分"""
        try:
            body = request.body
            req = GraphSearchEnhanceReq(
                userId=int(body.user_id),
                keyword=body.keyword,
                articleIds=list(body.article_ids),
                categoryName=body.category_name,
                subCategoryName=body.sub_category_name,
                tags=list(body.tags),
                limit=int(body.limit),
                mode=body.mode,
            )
            result: GraphSearchEnhanceResp = await self._get_graph_service().enhance(
                req
            )
            items: list[pb2.GraphSearchEnhanceItemDTO] = []
            for item in result.items:
                relations = [
                    pb2.GraphRelationDTO(
                        type=rel.type or "",
                        name=rel.name or "",
                        score=float(rel.score or 0.0),
                        reason=rel.reason or "",
                    )
                    for rel in (item.relations or [])
                ]
                items.append(
                    pb2.GraphSearchEnhanceItemDTO(
                        article_id=int(item.articleId),
                        graph_score=float(item.graphScore or 0.0),
                        reason=item.reason or "",
                        relations=relations,
                        matched_tags=[str(t) for t in (item.matchedTags or [])],
                        matched_paths=[str(p) for p in (item.matchedPaths or [])],
                    )
                )
            return pb2.EnhanceGraphResponse(
                data=pb2.GraphSearchEnhanceResp(items=items)
            )
        except Exception as exc:
            await _abort_with_error(context, exc)
        raise RuntimeError("unreachable")

    async def EnhanceVector(
        self, request: pb2.EnhanceVectorRequest, context: grpc.aio.ServicerContext
    ) -> pb2.EnhanceVectorResponse:
        """处理向量搜索增强 RPC 并返回与 HTTP 口径一致的语义分与片段"""
        try:
            body = request.body
            req = VectorSearchEnhanceReq(
                userId=int(body.user_id),
                keyword=body.keyword,
                articleIds=list(body.article_ids),
                categoryName=body.category_name,
                subCategoryName=body.sub_category_name,
                tags=list(body.tags),
                limit=int(body.limit),
                topK=int(body.top_k),
                mode=body.mode,
            )
            result: VectorSearchEnhanceResp = await self._get_vector_service().enhance(
                req
            )
            items: list[pb2.VectorSearchEnhanceItemDTO] = []
            for item in result.items:
                chunks = [
                    pb2.VectorMatchedChunkDTO(
                        article_id=int(chunk.articleId),
                        title=chunk.title or "",
                        chunk_index=int(chunk.chunkIndex or 0),
                        score=float(chunk.score or 0.0),
                        content=chunk.content or "",
                    )
                    for chunk in (item.matchedChunks or [])
                ]
                items.append(
                    pb2.VectorSearchEnhanceItemDTO(
                        article_id=int(item.articleId),
                        vector_score=float(item.vectorScore or 0.0),
                        reason=item.reason or "",
                        matched_chunks=chunks,
                    )
                )
            return pb2.EnhanceVectorResponse(
                data=pb2.VectorSearchEnhanceResp(items=items)
            )
        except Exception as exc:
            await _abort_with_error(context, exc)
        raise RuntimeError("unreachable")

    async def GetSearchWeights(
        self, request: pb2.GetSearchWeightsRequest, context: grpc.aio.ServicerContext
    ) -> pb2.GetSearchWeightsResponse:
        """返回全量搜索排序权重列表"""
        try:
            result: SearchWeightsResponse = SearchWeightsResponse.model_validate(
                self._get_algorithm_service().get_weights()
            )
            return pb2.GetSearchWeightsResponse(
                data=pb2.SearchWeightsResponse(
                    weights=[
                        pb2.ScoreWeightItem(
                            key=w.key,
                            value=float(w.value),
                            description=w.description or "",
                        )
                        for w in result.weights
                    ]
                )
            )
        except Exception as exc:
            await _abort_with_error(context, exc)
        raise RuntimeError("unreachable")

    async def GetSearchScript(
        self, request: pb2.GetSearchScriptRequest, context: grpc.aio.ServicerContext
    ) -> pb2.GetSearchScriptResponse:
        """返回使用 params 占位符的 ES Painless 搜索脚本"""
        try:
            result: SearchScriptResponse = SearchScriptResponse.model_validate(
                self._get_algorithm_service().get_es_script()
            )
            return pb2.GetSearchScriptResponse(
                data=pb2.SearchScriptResponse(es_script=result.es_script)
            )
        except Exception as exc:
            await _abort_with_error(context, exc)
        raise RuntimeError("unreachable")

    async def GetSearchScriptParams(
        self,
        request: pb2.GetSearchScriptParamsRequest,
        context: grpc.aio.ServicerContext,
    ) -> pb2.GetSearchScriptParamsResponse:
        """返回权重键到 Painless params 参数名的映射列表"""
        try:
            result: ScriptParamsResponse = ScriptParamsResponse.model_validate(
                self._get_algorithm_service().get_script_params()
            )
            return pb2.GetSearchScriptParamsResponse(
                data=pb2.ScriptParamsResponse(
                    script_params=[
                        pb2.ScriptParamItem(
                            weight_key=item.weight_key,
                            param_name=item.param_name,
                            description=item.description or "",
                        )
                        for item in result.script_params
                    ]
                )
            )
        except Exception as exc:
            await _abort_with_error(context, exc)
        raise RuntimeError("unreachable")

    def _get_vector_service(self) -> VectorSearchService:
        """返回向量服务实例，未注入时经装配层解析并缓存单例"""
        if self._vector_service is None:
            self._vector_service = resolve_vector_search_service()
        return self._vector_service

    def _get_graph_service(self) -> GraphSearchService:
        """返回图谱服务实例，未注入时经装配层解析并缓存单例"""
        if self._graph_service is None:
            self._graph_service = resolve_graph_search_service()
        return self._graph_service

    def _get_algorithm_service(self) -> AlgorithmService:
        """返回算法服务实例，未注入时经装配层解析并缓存单例"""
        if self._algorithm_service is None:
            self._algorithm_service = resolve_algorithm_service()
        return self._algorithm_service


class AiInternalServicer(ai_pb_grpc.AiInternalServiceServicer):
    """AI 管理内部接口的 gRPC 适配器，复用 AiServiceRegistry 单例"""

    def __init__(self, registry: AiServiceRegistry | None = None) -> None:
        """注入可选的 AI 服务注册表实例，缺省时首次调用经装配层懒加载单例"""
        self._registry: AiServiceRegistry | None = registry

    async def GetConfiguredUserIds(
        self,
        request: ai_pb.GetConfiguredUserIdsRequest,
        context: grpc.aio.ServicerContext,
    ) -> ai_pb.GetConfiguredUserIdsResponse:
        """查询已配置的 AI 作者用户 ID 列表并以强类型整型列表返回"""
        try:
            configs = await self._get_registry().configs()
            user_ids: list[int] = [int(config.user_id) for config in configs]
            return ai_pb.GetConfiguredUserIdsResponse(data=user_ids)
        except Exception as exc:
            await _abort_with_error(context, exc)
        raise RuntimeError("unreachable")

    def _get_registry(self) -> AiServiceRegistry:
        """返回 AI 服务注册表单例，未注入时经装配层懒加载解析"""
        if self._registry is None:
            self._registry = resolve_ai_service_registry()
        return self._registry


class AnalyzeInternalServicer(analyze_pb_grpc.AnalyzeInternalServiceServicer):
    """分析内部接口的 gRPC 适配器，复用 AnalyzeService 单例"""

    def __init__(self, analyze_service: AnalyzeService | None = None) -> None:
        """注入可选的分析服务实例，缺省时首次调用经装配层懒加载单例"""
        self._analyze_service: AnalyzeService | None = analyze_service

    async def GetWordcloudUrl(
        self,
        request: analyze_pb.GetWordcloudUrlRequest,
        context: grpc.aio.ServicerContext,
    ) -> analyze_pb.GetWordcloudUrlResponse:
        """返回当前缓存的词云 OSS 链接字符串，无缓存时不设置 data 字段"""
        try:
            url: (
                str | None
            ) = await self._get_analyze_service().get_current_wordcloud_url()
            resp = analyze_pb.GetWordcloudUrlResponse()
            if url is not None:
                resp.data = url
            return resp
        except Exception as exc:
            await _abort_with_error(context, exc)
        raise RuntimeError("unreachable")

    def _get_analyze_service(self) -> AnalyzeService:
        """返回分析服务单例，未注入时经装配层懒加载解析"""
        if self._analyze_service is None:
            self._analyze_service = resolve_analyze_service()
        return self._analyze_service
