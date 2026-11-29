import traceback
from functools import lru_cache
from typing import Any, Optional

from app.core.base import LoggerProtocol, collapse_top_slices
from app.core.constants import Messages
from app.internal.cache import ApiLogCalledCountCache, ApiLogSpeedCache
from app.internal.clients import NestjsClient
from app.internal.crud import ApiLogMapper


def _build_api_other_slice(tail: list[dict[str, Any]]) -> dict[str, Any]:
    """把尾部接口的调用次数求和并按调用次数加权平均响应时间，生成饼图的「其他」扇区"""
    call_count: int = sum(int(item.get("call_count") or 0) for item in tail)
    total_response_time: float = sum(
        float(item.get("avg_response_time") or 0) * int(item.get("call_count") or 0)
        for item in tail
    )
    return {
        "api_path": Messages.PIE_OTHER_SLICE,
        "api_method": Messages.PIE_OTHER_API_METHOD,
        "api_description": Messages.PIE_OTHER_API_DESCRIPTION,
        "avg_response_time": round(total_response_time / call_count, 2)
        if call_count
        else 0.0,
        "call_count": call_count,
    }


class ApiLogService:
    """API 日志 Service：优先查询 ClickHouse ADS 层，失败或无数据时降级为远程调用，结果统一进两级缓存"""

    def __init__(
        self,
        nestjs_client: NestjsClient,
        api_log_mapper: ApiLogMapper,
        logger: LoggerProtocol,
        speed_cache: ApiLogSpeedCache,
        called_count_cache: ApiLogCalledCountCache,
    ) -> None:
        """注入 NestJS 客户端、API 日志 Mapper、日志器与两个结果缓存"""
        self._nestjs_client: NestjsClient = nestjs_client
        self._apiLogMapper: ApiLogMapper = api_log_mapper
        self._logger: LoggerProtocol = logger
        self._speed_cache: ApiLogSpeedCache = speed_cache
        self._called_count_cache: ApiLogCalledCountCache = called_count_cache

    async def _query_ads_with_fallback(
        self,
        ads_loader: Any,
        remote_loader: Any,
    ) -> list[dict[str, Any]]:
        """先查 ClickHouse ADS 层，异常或空结果时降级为远程聚合查询（兜底）"""
        try:
            result: list[dict[str, Any]] = await ads_loader()
            if result:
                self._logger.info(Messages.APILOG_ADS_SOURCE)
                return result
            self._logger.info(Messages.APILOG_ADS_EMPTY_FALLBACK_REMOTE)
        except Exception as error:
            self._logger.error(Messages.APILOG_CLICKHOUSE_QUERY_FAILED(error))
            self._logger.debug(traceback.format_exc())
        return await remote_loader()

    async def get_api_average_response_time_service(self) -> list[dict[str, Any]]:
        """获取所有接口的平均响应时间，命中结果缓存时直接返回，未命中时合并并发回源"""
        result: Optional[list[dict[str, Any]]] = await self._speed_cache.get_or_load(
            lambda: self._query_ads_with_fallback(
                self._apiLogMapper.get_api_average_speed_clickhouse_mapper_async,
                self._nestjs_client.get_api_average_speed,
            )
        )
        return result or []

    async def get_called_count_apis_service(self) -> list[dict[str, Any]]:
        """获取接口调用次数，命中结果缓存时直接返回，未命中时合并并发回源并把尾部小占比接口归入「其他」"""
        result: Optional[
            list[dict[str, Any]]
        ] = await self._called_count_cache.get_or_load(
            self._load_called_count_with_fallback
        )
        return result or []

    async def _load_called_count_with_fallback(self) -> list[dict[str, Any]]:
        """回源接口调用次数并把尾部小占比接口合并为「其他」，合并结果随结果缓存复用"""
        rows: list[dict[str, Any]] = await self._query_ads_with_fallback(
            self._apiLogMapper.get_called_count_clickhouse_mapper_async,
            self._nestjs_client.get_called_count,
        )
        return collapse_top_slices(
            list(rows or []), "call_count", _build_api_other_slice
        )


@lru_cache
def get_apilog_service(
    nestjs_client: NestjsClient,
    api_log_mapper: ApiLogMapper,
    logger: LoggerProtocol,
    speed_cache: ApiLogSpeedCache,
    called_count_cache: ApiLogCalledCountCache,
) -> ApiLogService:
    """按依赖参数缓存并返回 ApiLogService 单例"""
    return ApiLogService(
        nestjs_client, api_log_mapper, logger, speed_cache, called_count_cache
    )
