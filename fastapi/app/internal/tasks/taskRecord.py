import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Optional

from opentelemetry import trace

from app.core.base import Logger, track_inflight_background_task
from app.core.constants import Messages, RabbitQueues
from app.core.db import send_to_queue_async

SERVICE_NAME: str = "fastapi"
"""任务执行记录中标识 FastAPI 服务的服务名"""


def _current_trace_id() -> Optional[str]:
    """读取当前链路 trace_id，无有效链路时返回 None"""
    span_context = trace.get_current_span().get_span_context()
    if not span_context.is_valid:
        return None
    return format(span_context.trace_id, "032x")


def _error_message(error: BaseException) -> str:
    """提取并截断异常信息，避免超长内容进入任务记录"""
    return str(error)[:500]


async def publish_task_run_record(
    *,
    task_name: str,
    trigger_type: str,
    status: str,
    started_at: datetime,
    finished_at: datetime,
    duration_ms: int,
    operator_id: Optional[int] = None,
    detail: Optional[dict[str, Any]] = None,
    error_message: Optional[str] = None,
) -> None:
    """把一条任务执行记录投递到 MQ，投递失败只记录告警不影响任务主流程"""
    payload: dict[str, Any] = {
        "service": SERVICE_NAME,
        "taskName": task_name,
        "triggerType": trigger_type,
        "status": status,
        "operatorId": operator_id,
        "startedAt": started_at.isoformat(),
        "finishedAt": finished_at.isoformat(),
        "durationMs": duration_ms,
        "detail": detail,
        "errorMessage": error_message,
        "traceId": _current_trace_id(),
    }
    try:
        sent: bool = await send_to_queue_async(
            RabbitQueues.TASK_RUN_RECORD, payload, persistent=True
        )
        if not sent:
            Logger.warning(
                Messages.TASK_RUN_RECORD_PUBLISH_FAILED(
                    task_name, Exception("发送返回失败")
                )
            )
    except Exception as error:
        Logger.warning(Messages.TASK_RUN_RECORD_PUBLISH_FAILED(task_name, error))


async def run_recorded_task(
    task_name: str,
    trigger_type: str,
    func: Callable[..., Awaitable[Any]],
    *args: Any,
    operator_id: Optional[int] = None,
    detail: Optional[dict[str, Any]] = None,
    **kwargs: Any,
) -> Any:
    """执行任务函数并在结束时投递执行记录，异常原样抛给调用方"""
    async with track_inflight_background_task():
        started_at: datetime = datetime.now(UTC)
        started_loop: float = asyncio.get_running_loop().time()
        status: str = "success"
        error_message: Optional[str] = None
        try:
            return await func(*args, **kwargs)
        except Exception as error:
            status = "failure"
            error_message = _error_message(error)
            raise
        finally:
            finished_at: datetime = datetime.now(UTC)
            duration_ms: int = int(
                (asyncio.get_running_loop().time() - started_loop) * 1000
            )
            await publish_task_run_record(
                task_name=task_name,
                trigger_type=trigger_type,
                status=status,
                started_at=started_at,
                finished_at=finished_at,
                duration_ms=duration_ms,
                operator_id=operator_id,
                detail=detail,
                error_message=error_message,
            )
