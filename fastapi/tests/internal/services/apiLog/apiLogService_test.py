from unittest.mock import AsyncMock, Mock

import pytest

from app.core.constants import Messages
from app.internal.services.apiLog import ApiLogService


class NoopCache:
    """固定不命中的缓存替身，隔离单例缓存对用例的影响"""

    async def get(self) -> None:
        """始终视为未命中"""
        return None

    async def set(self, data: object) -> None:
        """写入直接丢弃"""
        return None

    async def get_or_load(self, loader):
        """固定未命中时直接回源，单飞与回填行为由缓存模板自身用例覆盖"""
        return await loader()


def _make_service() -> tuple[ApiLogService, AsyncMock, AsyncMock]:
    nestjs_client = AsyncMock()
    api_log_mapper = AsyncMock()
    return (
        ApiLogService(
            nestjs_client,
            api_log_mapper,
            logger=Mock(),
            speed_cache=NoopCache(),
            called_count_cache=NoopCache(),
        ),
        nestjs_client,
        api_log_mapper,
    )


# ClickHouse 返回数据时直接采用且不调用 NestJS
@pytest.mark.anyio
async def test_average_speed_prefers_ads_result() -> None:
    service, nestjs, mapper = _make_service()
    ads_rows = [{"api_path": "/a", "avg_response_time": 1.5}]
    mapper.get_api_average_speed_clickhouse_mapper_async.return_value = ads_rows

    result = await service.get_api_average_response_time_service()

    assert result is ads_rows
    mapper.get_api_average_speed_clickhouse_mapper_async.assert_awaited_once()
    nestjs.get_api_average_speed.assert_not_awaited()


# ClickHouse 返回空列表时降级调用 NestJS 平均耗时
@pytest.mark.anyio
async def test_average_speed_falls_back_when_ads_empty() -> None:
    service, nestjs, mapper = _make_service()
    mapper.get_api_average_speed_clickhouse_mapper_async.return_value = []
    nestjs.get_api_average_speed.return_value = [{"from": "remote"}]

    result = await service.get_api_average_response_time_service()

    assert result == [{"from": "remote"}]
    mapper.get_api_average_speed_clickhouse_mapper_async.assert_awaited_once()
    nestjs.get_api_average_speed.assert_awaited_once_with()


# ClickHouse 抛异常时降级调用 NestJS 平均耗时
@pytest.mark.anyio
async def test_average_speed_falls_back_when_ads_raises() -> None:
    service, nestjs, mapper = _make_service()
    mapper.get_api_average_speed_clickhouse_mapper_async.side_effect = RuntimeError(
        "clickhouse down"
    )
    nestjs.get_api_average_speed.return_value = [{"from": "remote"}]

    result = await service.get_api_average_response_time_service()

    assert result == [{"from": "remote"}]
    nestjs.get_api_average_speed.assert_awaited_once_with()


# ClickHouse 有数据时直接返回调用次数且不调 NestJS
@pytest.mark.anyio
async def test_called_count_prefers_ads_result() -> None:
    service, nestjs, mapper = _make_service()
    ads_rows = [{"api_path": "/b", "call_count": 12}]
    mapper.get_called_count_clickhouse_mapper_async.return_value = ads_rows

    assert await service.get_called_count_apis_service() == ads_rows
    nestjs.get_called_count.assert_not_awaited()


# 接口数超过饼图扇区上限时把尾部小占比接口合并为「其他」并按调用次数排序
@pytest.mark.anyio
async def test_called_count_merges_tail_into_other_slice() -> None:
    service, _nestjs, mapper = _make_service()
    ads_rows = [
        {
            "api_path": f"/api/{index}",
            "api_method": "GET",
            "api_description": "描述",
            "call_count": index,
            "avg_response_time": 10.0,
        }
        for index in range(1, 26)
    ]
    mapper.get_called_count_clickhouse_mapper_async.return_value = ads_rows

    result = await service.get_called_count_apis_service()

    assert len(result) == 20
    assert result[-1]["api_path"] == Messages.PIE_OTHER_SLICE
    assert result[-1]["api_method"] == Messages.PIE_OTHER_API_METHOD
    assert result[-1]["call_count"] == sum(range(1, 7))
    assert result[-1]["avg_response_time"] == 10.0
    assert [item["call_count"] for item in result[:-1]] == list(range(25, 6, -1))


# ClickHouse 返回空时降级到 NestJS 调用次数
@pytest.mark.anyio
async def test_called_count_falls_back_when_ads_empty() -> None:
    service, nestjs, mapper = _make_service()
    mapper.get_called_count_clickhouse_mapper_async.return_value = []
    nestjs.get_called_count.return_value = [{"from": "remote"}]

    assert await service.get_called_count_apis_service() == [{"from": "remote"}]
    nestjs.get_called_count.assert_awaited_once_with()


# ClickHouse 抛异常时降级到 NestJS 调用次数
@pytest.mark.anyio
async def test_called_count_falls_back_when_ads_raises() -> None:
    service, nestjs, mapper = _make_service()
    mapper.get_called_count_clickhouse_mapper_async.side_effect = RuntimeError(
        "clickhouse down"
    )
    nestjs.get_called_count.return_value = [{"from": "remote"}]

    assert await service.get_called_count_apis_service() == [{"from": "remote"}]
    nestjs.get_called_count.assert_awaited_once_with()


# ClickHouse 与 NestJS 均失败时向上抛出远程错误
@pytest.mark.anyio
async def test_remote_failure_propagates_when_ads_unavailable() -> None:
    service, nestjs, mapper = _make_service()
    mapper.get_api_average_speed_clickhouse_mapper_async.side_effect = RuntimeError(
        "clickhouse down"
    )
    nestjs.get_api_average_speed.side_effect = RuntimeError("remote down")

    with pytest.raises(RuntimeError, match="remote down"):
        await service.get_api_average_response_time_service()
