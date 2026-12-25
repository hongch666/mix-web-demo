import asyncio
from contextlib import suppress

import pytest
from prometheus_client import REGISTRY, generate_latest

import app.core.telemetry.metrics as telemetry_metrics
from app.core.constants import MetricNames
from app.core.telemetry.metrics import (
    client_duration,
    client_requests,
    http_duration,
    http_requests,
    record_asyncio_event_loop_lag,
    record_asyncio_task_count,
    task_duration,
    task_runs,
)


def _sample_value(sample_name: str, labels: dict[str, str]) -> float:
    """读取样本当前值, 未命中标签组合时按 0 处理以便用增量断言"""
    value = REGISTRY.get_sample_value(sample_name, labels)
    return value or 0.0


# 客户端指标按 (target_service, method, outcome) 与 (target_service, method) 的位置打点
def test_client_metrics_record_client_label_positions() -> None:
    request_labels = {"target_service": "spring", "method": "GET", "outcome": "success"}
    duration_labels = {"target_service": "spring", "method": "GET"}
    before_requests = _sample_value(MetricNames.CLIENT_REQUESTS, request_labels)
    before_duration = _sample_value(
        MetricNames.CLIENT_DURATION + "_count", duration_labels
    )

    client_requests.labels("spring", "GET", "success").inc()
    client_duration.labels("spring", "GET").observe(0.01)

    assert _sample_value(MetricNames.CLIENT_REQUESTS, request_labels) == (
        before_requests + 1
    )
    assert _sample_value(MetricNames.CLIENT_DURATION + "_count", duration_labels) == (
        before_duration + 1
    )


# 定时任务指标按 (task, result) 与 (task) 的位置打点
def test_task_metrics_record_task_label_positions() -> None:
    run_labels = {"task": "es-sync", "result": "success"}
    duration_labels = {"task": "es-sync"}
    before_runs = _sample_value(MetricNames.TASK_RUNS, run_labels)
    before_duration = _sample_value(
        MetricNames.TASK_DURATION + "_count", duration_labels
    )

    task_runs.labels("es-sync", "success").inc()
    task_duration.labels("es-sync").observe(0.01)

    assert _sample_value(MetricNames.TASK_RUNS, run_labels) == before_runs + 1
    assert _sample_value(MetricNames.TASK_DURATION + "_count", duration_labels) == (
        before_duration + 1
    )


# HTTP 指标按 (method, route, status) 与 (method, route) 的位置打点
def test_http_metrics_record_request_label_positions() -> None:
    request_labels = {"method": "GET", "route": "/users", "status": "200"}
    duration_labels = {"method": "GET", "route": "/users"}
    before_requests = _sample_value(MetricNames.HTTP_REQUESTS, request_labels)
    before_duration = _sample_value(
        MetricNames.HTTP_DURATION + "_count", duration_labels
    )

    http_requests.labels("GET", "/users", "200").inc()
    http_duration.labels("GET", "/users").observe(0.01)

    assert _sample_value(MetricNames.HTTP_REQUESTS, request_labels) == (
        before_requests + 1
    )
    assert _sample_value(MetricNames.HTTP_DURATION + "_count", duration_labels) == (
        before_duration + 1
    )


@pytest.mark.anyio
async def test_asyncio_task_metric_counts_pending_tasks() -> None:
    """验证异步任务 Gauge 统计新增的未完成任务"""
    blocker: asyncio.Event = asyncio.Event()
    record_asyncio_task_count()
    before: float = _sample_value(MetricNames.ASYNCIO_TASKS, {})
    pending_task: asyncio.Task[bool] = asyncio.create_task(blocker.wait())

    try:
        record_asyncio_task_count()

        assert _sample_value(MetricNames.ASYNCIO_TASKS, {}) == before + 1
    finally:
        pending_task.cancel()
        with suppress(asyncio.CancelledError):
            await pending_task


def test_asyncio_event_loop_lag_records_non_negative_delay() -> None:
    """验证事件循环延迟直方图记录实际调度延迟"""
    before_count: float = _sample_value(
        MetricNames.ASYNCIO_EVENT_LOOP_LAG + "_count", {}
    )
    before_sum: float = _sample_value(MetricNames.ASYNCIO_EVENT_LOOP_LAG + "_sum", {})

    record_asyncio_event_loop_lag(10.0, 10.025)

    assert _sample_value(MetricNames.ASYNCIO_EVENT_LOOP_LAG + "_count", {}) == (
        before_count + 1
    )
    assert _sample_value(
        MetricNames.ASYNCIO_EVENT_LOOP_LAG + "_sum", {}
    ) == pytest.approx(before_sum + 0.025)


def test_grpc_prometheus_metric_names_and_labels_exported_exactly() -> None:
    """验证 5 个 gRPC 专属 Prometheus 指标导出名称精确无 _total 重复且标签符合四服务统一规范"""
    telemetry_metrics.grpc_client_requests.labels(
        "nestjs", "/nestjs.log.LogInternalService/SyncArticleLogs", "ok"
    ).inc()
    telemetry_metrics.grpc_client_duration.labels(
        "nestjs", "/nestjs.log.LogInternalService/SyncArticleLogs"
    ).observe(0.01)
    telemetry_metrics.grpc_fallback.labels(
        "nestjs", "/nestjs.log.LogInternalService/SyncArticleLogs"
    ).inc()
    telemetry_metrics.grpc_server_requests.labels(
        "/fastapi.search.SearchInternalService/EnhanceVector", "ok"
    ).inc()
    telemetry_metrics.grpc_server_duration.labels(
        "/fastapi.search.SearchInternalService/EnhanceVector"
    ).observe(0.01)

    text = generate_latest(REGISTRY).decode("utf-8")
    assert (
        'mix_grpc_client_requests_total{grpc_code="ok",rpc_method="/nestjs.log.LogInternalService/SyncArticleLogs",target_service="nestjs"}'
        in text
    )
    assert (
        'mix_grpc_client_request_duration_seconds_bucket{le="0.05",rpc_method="/nestjs.log.LogInternalService/SyncArticleLogs",target_service="nestjs"}'
        in text
    )
    assert (
        'mix_grpc_fallback_total{rpc_method="/nestjs.log.LogInternalService/SyncArticleLogs",target_service="nestjs"}'
        in text
    )
    assert (
        'mix_grpc_server_requests_total{grpc_code="ok",rpc_method="/fastapi.search.SearchInternalService/EnhanceVector"}'
        in text
    )
    assert (
        'mix_grpc_server_request_duration_seconds_bucket{le="0.05",rpc_method="/fastapi.search.SearchInternalService/EnhanceVector"}'
        in text
    )
    assert "_total_total" not in text
