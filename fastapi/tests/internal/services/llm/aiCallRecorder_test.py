import importlib
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.internal.models import AiCall
from app.internal.services.llm import AiCallRecorder, get_ai_call_recorder

recorder_module = importlib.import_module("app.internal.services.llm.aiCallRecorder")


# 记录器把调用元数据组装为审计实体并委托 Mapper 写入
@pytest.mark.anyio
async def test_record_delegates_entity_to_mapper() -> None:
    mapper = MagicMock()
    mapper.create_ai_call_async = AsyncMock()
    recorder = AiCallRecorder(mapper)

    await recorder.record(
        user_id=7,
        scene="ai_chat_send",
        provider="GPT",
        model="gpt-4o-mini",
        streaming=False,
        status="success",
        duration_ms=120,
        input_chars=10,
        output_chars=20,
        error_message=None,
        run_id="run-1",
        input_tokens=15,
        output_tokens=25,
    )

    mapper.create_ai_call_async.assert_awaited_once()
    saved = mapper.create_ai_call_async.await_args.args[0]
    assert isinstance(saved, AiCall)
    assert saved.run_id == "run-1"
    assert saved.user_id == 7
    assert saved.scene == "ai_chat_send"
    assert saved.provider == "GPT"
    assert saved.model == "gpt-4o-mini"
    assert saved.streaming is False
    assert saved.status == "success"
    assert saved.duration_ms == 120
    assert saved.input_chars == 10
    assert saved.output_chars == 20
    assert saved.input_tokens == 15
    assert saved.output_tokens == 25
    assert saved.error_message is None


# 记录器截断超长错误与运行 ID，Mapper 写入异常只记录告警
@pytest.mark.anyio
async def test_record_truncates_long_values_and_swallows_mapper_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mapper = MagicMock()
    mapper.create_ai_call_async = AsyncMock(side_effect=RuntimeError("mysql down"))
    warning = MagicMock()
    monkeypatch.setattr(recorder_module, "Logger", MagicMock(warning=warning))
    recorder = AiCallRecorder(mapper)

    await recorder.record(
        user_id=None,
        scene="ai_chat_stream",
        provider="GLM",
        model="glm-4",
        streaming=True,
        status="failed",
        duration_ms=50,
        input_chars=1,
        output_chars=0,
        error_message="e" * 600,
        run_id="r" * 80,
    )

    saved = mapper.create_ai_call_async.await_args.args[0]
    assert saved.error_message == "e" * 512
    assert saved.run_id == "r" * 64
    warning.assert_called_once()


# 相同 Mapper 复用同一个记录器单例
def test_get_ai_call_recorder_is_cached() -> None:
    mapper = MagicMock()
    get_ai_call_recorder.cache_clear()
    try:
        first = get_ai_call_recorder(mapper)
        second = get_ai_call_recorder(mapper)
    finally:
        get_ai_call_recorder.cache_clear()

    assert first is second
