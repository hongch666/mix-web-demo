import grpc
from pydantic import ValidationError

from app.core.base import Logger
from app.core.errors import BusinessException
from app.dependencies import (
    resolve_algorithm_service,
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
    AlgorithmService,
    GraphSearchService,
    VectorSearchService,
)

from . import searchInternalPb2 as pb2, searchInternalPb2Grpc as pb2_grpc

_HTTP_TO_GRPC_CODE: dict[int, grpc.StatusCode] = {
    400: grpc.StatusCode.INVALID_ARGUMENT,
    401: grpc.StatusCode.UNAUTHENTICATED,
    403: grpc.StatusCode.PERMISSION_DENIED,
    404: grpc.StatusCode.NOT_FOUND,
    409: grpc.StatusCode.ALREADY_EXISTS,
    422: grpc.StatusCode.FAILED_PRECONDITION,
    503: grpc.StatusCode.UNAVAILABLE,
}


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
            req = GraphSearchEnhanceReq(
                userId=int(request.user_id),
                keyword=request.keyword,
                articleIds=list(request.article_ids),
                categoryName=request.category_name,
                subCategoryName=request.sub_category_name,
                tags=list(request.tags),
                limit=int(request.limit),
                mode=request.mode,
            )
            result: GraphSearchEnhanceResp = await self._get_graph_service().enhance(
                req
            )
            items: list[pb2.GraphEnhanceItem] = []
            for item in result.items:
                relations = [
                    pb2.GraphRelation(
                        type=rel.type or "",
                        name=rel.name or "",
                        score=float(rel.score or 0.0),
                        reason=rel.reason or "",
                    )
                    for rel in (item.relations or [])
                ]
                items.append(
                    pb2.GraphEnhanceItem(
                        article_id=int(item.articleId),
                        graph_score=float(item.graphScore or 0.0),
                        reason=item.reason or "",
                        relations=relations,
                        matched_tags=[str(t) for t in (item.matchedTags or [])],
                        matched_paths=[str(p) for p in (item.matchedPaths or [])],
                    )
                )
            return pb2.EnhanceGraphResponse(items=items)
        except BusinessException as exc:
            await self._abort_business(context, exc)
        except ValidationError as exc:
            await self._abort_validation(context, exc)
        except Exception as exc:
            await self._abort_internal(context, exc)
        raise RuntimeError("unreachable")

    async def EnhanceVector(
        self, request: pb2.EnhanceVectorRequest, context: grpc.aio.ServicerContext
    ) -> pb2.EnhanceVectorResponse:
        """处理向量搜索增强 RPC 并返回与 HTTP 口径一致的语义分与片段"""
        try:
            req = VectorSearchEnhanceReq(
                userId=int(request.user_id),
                keyword=request.keyword,
                articleIds=list(request.article_ids),
                categoryName=request.category_name,
                subCategoryName=request.sub_category_name,
                tags=list(request.tags),
                limit=int(request.limit),
                topK=int(request.top_k),
                mode=request.mode,
            )
            result: VectorSearchEnhanceResp = await self._get_vector_service().enhance(
                req
            )
            items: list[pb2.VectorEnhanceItem] = []
            for item in result.items:
                chunks = [
                    pb2.VectorMatchedChunk(
                        article_id=int(chunk.articleId),
                        title=chunk.title or "",
                        chunk_index=int(chunk.chunkIndex or 0),
                        score=float(chunk.score or 0.0),
                        content=chunk.content or "",
                    )
                    for chunk in (item.matchedChunks or [])
                ]
                items.append(
                    pb2.VectorEnhanceItem(
                        article_id=int(item.articleId),
                        vector_score=float(item.vectorScore or 0.0),
                        reason=item.reason or "",
                        matched_chunks=chunks,
                    )
                )
            return pb2.EnhanceVectorResponse(items=items)
        except BusinessException as exc:
            await self._abort_business(context, exc)
        except ValidationError as exc:
            await self._abort_validation(context, exc)
        except Exception as exc:
            await self._abort_internal(context, exc)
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
                weights=[
                    pb2.ScoreWeightItem(
                        key=w.key, value=float(w.value), description=w.description or ""
                    )
                    for w in result.weights
                ]
            )
        except BusinessException as exc:
            await self._abort_business(context, exc)
        except Exception as exc:
            await self._abort_internal(context, exc)
        raise RuntimeError("unreachable")

    async def GetSearchScript(
        self, request: pb2.GetSearchScriptRequest, context: grpc.aio.ServicerContext
    ) -> pb2.GetSearchScriptResponse:
        """返回使用 params 占位符的 ES Painless 搜索脚本"""
        try:
            result: SearchScriptResponse = SearchScriptResponse.model_validate(
                self._get_algorithm_service().get_es_script()
            )
            return pb2.GetSearchScriptResponse(es_script=result.es_script)
        except BusinessException as exc:
            await self._abort_business(context, exc)
        except Exception as exc:
            await self._abort_internal(context, exc)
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
                script_params=[
                    pb2.ScriptParamItem(
                        weight_key=item.weight_key,
                        param_name=item.param_name,
                        description=item.description or "",
                    )
                    for item in result.script_params
                ]
            )
        except BusinessException as exc:
            await self._abort_business(context, exc)
        except Exception as exc:
            await self._abort_internal(context, exc)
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

    @staticmethod
    async def _abort_business(
        context: grpc.aio.ServicerContext, exc: BusinessException
    ) -> None:
        """将业务异常按统一映射表转换为 gRPC 状态码并终止 RPC"""
        code = _HTTP_TO_GRPC_CODE.get(int(exc.status_code), grpc.StatusCode.INTERNAL)
        await context.abort(code, f"[{exc.status_code}] {exc.message}")

    @staticmethod
    async def _abort_validation(
        context: grpc.aio.ServicerContext, exc: ValidationError
    ) -> None:
        """将参数模型校验失败映射为 INVALID_ARGUMENT 并终止 RPC"""
        await context.abort(
            grpc.StatusCode.INVALID_ARGUMENT,
            f"[400] 请求参数校验失败，错误字段数 {exc.error_count()}",
        )

    @staticmethod
    async def _abort_internal(
        context: grpc.aio.ServicerContext, exc: Exception
    ) -> None:
        """记录未预期异常详情并以 INTERNAL 状态终止 RPC"""
        Logger.error(f"gRPC 搜索接口内部异常: {type(exc).__name__}: {exc}")
        await context.abort(grpc.StatusCode.INTERNAL, f"{type(exc).__name__}: {exc}")
