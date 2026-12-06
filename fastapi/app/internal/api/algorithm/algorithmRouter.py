from fastapi import APIRouter, Request

from app.core.base import ApiResponse, success
from app.core.constants import SwaggerConfig
from app.core.decorators import log, requireInternalToken
from app.dependencies import AlgorithmServiceDep
from app.internal.schemas import (
    ScriptParamsResponse,
    SearchScriptResponse,
    SearchWeightsResponse,
)

router = APIRouter(prefix="/algorithm", tags=["算法模块"])


@router.get(
    "/internal/search/weights",
    summary="获取搜索排序权重配置",
    description="返回 ES 复合打分和融合排序所需的全量权重参数",
    response_model=ApiResponse[SearchWeightsResponse],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@log("获取搜索权重", skip_mq=True)
@requireInternalToken
async def get_search_weights(
    request: Request,
    algorithm_service: AlgorithmServiceDep,
) -> ApiResponse:
    """获取搜索排序权重配置，返回 ES 复合打分和融合排序所需的全量权重参数"""
    result: SearchWeightsResponse = SearchWeightsResponse.model_validate(
        algorithm_service.get_weights()
    )
    return success(result)


@router.get(
    "/internal/search/script",
    summary="获取 ES 搜索脚本",
    description="返回已嵌入权重参数的 ES Painless 搜索脚本及融合排序权重",
    response_model=ApiResponse[SearchScriptResponse],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@log("获取ES搜索脚本", skip_mq=True)
@requireInternalToken
async def get_search_script(
    request: Request,
    algorithm_service: AlgorithmServiceDep,
) -> ApiResponse:
    """获取已嵌入权重占位符的 ES Painless 搜索脚本及融合排序权重"""
    result: SearchScriptResponse = SearchScriptResponse.model_validate(
        algorithm_service.get_es_script()
    )
    return success(result)


@router.get(
    "/internal/search/script-params",
    summary="获取脚本参数名映射",
    description="返回每个权重 key 在 Painless 脚本中对应的 params.xxx 参数名，GoZero 端根据此映射关系动态组装脚本参数，无需硬编码参数名常量",
    response_model=ApiResponse[ScriptParamsResponse],
    responses=SwaggerConfig.FORBIDDEN_RESPONSE,
)
@log("获取脚本参数名映射", skip_mq=True)
@requireInternalToken
async def get_search_script_params(
    request: Request,
    algorithm_service: AlgorithmServiceDep,
) -> ApiResponse:
    """获取权重 key 到 Painless 脚本 params 参数名的映射，供 GoZero 端动态组装脚本参数"""
    result: ScriptParamsResponse = ScriptParamsResponse.model_validate(
        algorithm_service.get_script_params()
    )
    return success(result)
