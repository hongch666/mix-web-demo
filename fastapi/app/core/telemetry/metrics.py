import asyncio
from typing import Any

from prometheus_client import Counter, Gauge, Histogram

from app.core.constants import MetricNames

asyncio_tasks = Gauge(
    MetricNames.ASYNCIO_TASKS,
    "FastAPI 事件循环中未完成的 asyncio task 数量",
)
asyncio_event_loop_lag = Histogram(
    MetricNames.ASYNCIO_EVENT_LOOP_LAG,
    "FastAPI 事件循环的调度延迟",
)
client_requests = Counter(
    MetricNames.CLIENT_REQUESTS,
    "下游服务调用次数",
    ["target_service", "method", "outcome"],
)
client_duration = Histogram(
    MetricNames.CLIENT_DURATION,
    "下游服务调用耗时",
    ["target_service", "method"],
)
task_runs = Counter(
    MetricNames.TASK_RUNS,
    "定时任务执行次数",
    ["task", "result"],
)
task_duration = Histogram(
    MetricNames.TASK_DURATION,
    "定时任务执行耗时",
    ["task"],
)
http_requests = Counter(
    MetricNames.HTTP_REQUESTS,
    "HTTP 请求次数",
    ["method", "route", "status"],
)
http_requests_in_flight = Gauge(
    MetricNames.HTTP_REQUESTS_IN_FLIGHT,
    "当前正在处理的 HTTP 请求数量",
)
http_duration = Histogram(
    MetricNames.HTTP_DURATION,
    "HTTP 请求耗时",
    ["method", "route"],
)
task_last_success = Gauge(
    MetricNames.TASK_LAST_SUCCESS, "定时任务最后成功时间", ["task"]
)
sse_active = Gauge(MetricNames.SSE_ACTIVE, "活跃聊天流数量")
sse_first_content = Histogram(
    MetricNames.SSE_FIRST_CONTENT,
    "首个正文分片耗时",
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),
)
sse_duration = Histogram(
    MetricNames.SSE_DURATION,
    "聊天流持续时间",
    buckets=(0.5, 1, 2, 5, 10, 30, 60, 120, 300),
)
sse_results = Counter(MetricNames.SSE_RESULTS, "聊天流结束结果", ["result"])
db_pool = Gauge(MetricNames.DB_POOL, "数据库连接池状态", ["database", "state"])
redis_duration = Histogram(
    MetricNames.REDIS_DURATION, "Redis 操作耗时", ["operation", "outcome"]
)
grpc_client_requests = Counter(
    MetricNames.GRPC_CLIENT_REQUESTS,
    "gRPC 客户端调用次数",
    ["target_service", "rpc_method", "grpc_code"],
)
grpc_client_duration = Histogram(
    MetricNames.GRPC_CLIENT_DURATION,
    "gRPC 客户端调用耗时",
    ["target_service", "rpc_method"],
)
grpc_fallback = Counter(
    MetricNames.GRPC_FALLBACK,
    "gRPC 客户端触发 HTTP 回退次数",
    ["target_service", "rpc_method"],
)
grpc_server_requests = Counter(
    MetricNames.GRPC_SERVER_REQUESTS,
    "gRPC 服务端请求次数",
    ["rpc_method", "grpc_code"],
)
grpc_server_duration = Histogram(
    MetricNames.GRPC_SERVER_DURATION,
    "gRPC 服务端请求耗时",
    ["rpc_method"],
)


def record_asyncio_task_count() -> None:
    """记录当前事件循环中未完成的 task 数量，并排除执行采样的当前 task"""
    current_task: asyncio.Task[Any] | None = asyncio.current_task()
    task_count: int = len(asyncio.all_tasks())
    if current_task is not None:
        task_count -= 1
    asyncio_tasks.set(task_count)


async def monitor_asyncio_tasks() -> None:
    """每秒采样当前事件循环 task 数量并记录调度延迟"""
    loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()
    interval_seconds: float = 1.0
    while True:
        expected_wake_time: float = loop.time() + interval_seconds
        record_asyncio_task_count()
        await asyncio.sleep(interval_seconds)
        record_asyncio_event_loop_lag(expected_wake_time, loop.time())


def record_asyncio_event_loop_lag(
    expected_wake_time: float, actual_wake_time: float
) -> None:
    """记录事件循环实际唤醒时间超过计划时间的延迟"""
    asyncio_event_loop_lag.observe(max(0.0, actual_wake_time - expected_wake_time))
