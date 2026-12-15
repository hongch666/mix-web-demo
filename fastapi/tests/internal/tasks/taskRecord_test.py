from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

import app.internal.tasks.taskRecord as task_record
from app.core.constants import RabbitQueues


@pytest.mark.anyio
async def test_publish_task_run_record_sends_contract_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    send = AsyncMock(return_value=True)
    monkeypatch.setattr(task_record, "send_to_queue_async", send)
    started_at = datetime(2026, 1, 1, tzinfo=UTC)
    finished_at = datetime(2026, 1, 1, 0, 0, 2, tzinfo=UTC)

    await task_record.publish_task_run_record(
        task_name="vector-sync",
        trigger_type="manual",
        status="success",
        started_at=started_at,
        finished_at=finished_at,
        duration_ms=2000,
        operator_id=7,
        detail={"id_count": 3},
    )

    send.assert_awaited_once()
    queue_name = send.await_args.args[0]
    payload = send.await_args.args[1]
    assert queue_name == RabbitQueues.TASK_RUN_RECORD
    assert payload["service"] == "fastapi"
    assert payload["taskName"] == "vector-sync"
    assert payload["triggerType"] == "manual"
    assert payload["status"] == "success"
    assert payload["operatorId"] == 7
    assert payload["durationMs"] == 2000
    assert payload["detail"] == {"id_count": 3}
    assert payload["startedAt"] == started_at.isoformat()
    assert payload["finishedAt"] == finished_at.isoformat()


@pytest.mark.anyio
async def test_publish_task_run_record_swallows_send_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        task_record,
        "send_to_queue_async",
        AsyncMock(side_effect=RuntimeError("mq down")),
    )
    warning = MagicMock()
    monkeypatch.setattr(task_record, "Logger", MagicMock(warning=warning))
    now = datetime.now(UTC)

    await task_record.publish_task_run_record(
        task_name="warehouse-sync",
        trigger_type="scheduled",
        status="failure",
        started_at=now,
        finished_at=now,
        duration_ms=0,
        error_message="boom",
    )

    warning.assert_called_once()


@pytest.mark.anyio
async def test_run_recorded_task_publishes_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publish = AsyncMock()
    monkeypatch.setattr(task_record, "publish_task_run_record", publish)

    async def task_func(a: int, b: int) -> str:
        return f"{a + b}"

    result = await task_record.run_recorded_task(
        "vector-sync",
        "manual",
        task_func,
        1,
        2,
        operator_id=7,
        detail={"id_count": 3},
    )

    assert result == "3"
    publish.assert_awaited_once()
    kwargs = publish.await_args.kwargs
    assert kwargs["task_name"] == "vector-sync"
    assert kwargs["trigger_type"] == "manual"
    assert kwargs["status"] == "success"
    assert kwargs["operator_id"] == 7
    assert kwargs["detail"] == {"id_count": 3}
    assert kwargs["error_message"] is None


@pytest.mark.anyio
async def test_run_recorded_task_records_failure_and_reraises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publish = AsyncMock()
    monkeypatch.setattr(task_record, "publish_task_run_record", publish)

    async def fail_func() -> None:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await task_record.run_recorded_task("vector-sync", "manual", fail_func)

    kwargs = publish.await_args.kwargs
    assert kwargs["status"] == "failure"
    assert kwargs["error_message"] == "boom"
