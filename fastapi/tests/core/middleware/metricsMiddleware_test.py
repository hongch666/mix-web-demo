import asyncio

import pytest
from fastapi import FastAPI, Request, Response
from prometheus_client import REGISTRY

from app.core.constants import MetricNames
from app.core.middleware.metricsMiddleware import MetricsMiddleware


def _in_flight_value() -> float:
    """读取当前在途请求 Gauge 的值"""
    value = REGISTRY.get_sample_value(MetricNames.HTTP_REQUESTS_IN_FLIGHT)
    return value or 0.0


@pytest.mark.anyio
async def test_http_in_flight_metric_tracks_request_lifecycle() -> None:
    """验证请求处理期间在途数增加且完成后恢复"""
    before: float = _in_flight_value()
    started: asyncio.Event = asyncio.Event()
    release: asyncio.Event = asyncio.Event()
    middleware: MetricsMiddleware = MetricsMiddleware(FastAPI())
    request: Request = Request({"type": "http", "method": "GET", "path": "/metrics"})

    async def call_next(_: Request) -> Response:
        started.set()
        await release.wait()
        return Response(status_code=204)

    request_task: asyncio.Task[Response] = asyncio.create_task(
        middleware.dispatch(request, call_next)
    )
    await started.wait()

    try:
        assert _in_flight_value() == before + 1
    finally:
        release.set()

    response: Response = await request_task

    assert response.status_code == 204
    assert _in_flight_value() == before


@pytest.mark.anyio
async def test_http_in_flight_metric_decrements_when_request_fails() -> None:
    """验证请求异常时在途数仍会递减"""
    before: float = _in_flight_value()
    middleware: MetricsMiddleware = MetricsMiddleware(FastAPI())
    request: Request = Request({"type": "http", "method": "GET", "path": "/metrics"})

    async def call_next(_: Request) -> Response:
        raise ValueError("request failed")

    with pytest.raises(ValueError, match="request failed"):
        await middleware.dispatch(request, call_next)

    assert _in_flight_value() == before
