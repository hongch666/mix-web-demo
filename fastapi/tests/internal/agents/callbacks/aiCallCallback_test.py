import importlib
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app.internal.agents.callbacks import AiCallCallbackHandler

callback_module = importlib.import_module(
    "app.internal.agents.callbacks.aiCallCallback"
)


# 成功调用按 run_id 落库场景、用户、字符数与 token 用量
@pytest.mark.anyio
async def test_handler_records_successful_chat_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder = AsyncMock()
    monkeypatch.setattr(callback_module, "get_current_user_id", lambda: 7)
    handler = AiCallCallbackHandler(
        recorder=recorder, provider="GPT", model_name="gpt-test"
    )
    run_id = uuid4()

    await handler.on_chat_model_start(
        {},
        [[HumanMessage(content="你好"), AIMessage(content="历史")]],
        run_id=run_id,
        metadata={"scene": "ai_chat_send"},
    )
    await handler.on_llm_end(
        LLMResult(
            generations=[
                [
                    ChatGeneration(
                        message=AIMessage(
                            content="答复",
                            usage_metadata={
                                "input_tokens": 3,
                                "output_tokens": 4,
                                "total_tokens": 7,
                            },
                        )
                    )
                ]
            ]
        ),
        run_id=run_id,
    )

    recorder.record.assert_awaited_once()
    kwargs = recorder.record.await_args.kwargs
    assert kwargs["run_id"] == str(run_id)
    assert kwargs["user_id"] == 7
    assert kwargs["scene"] == "ai_chat_send"
    assert kwargs["provider"] == "GPT"
    assert kwargs["model"] == "gpt-test"
    assert kwargs["streaming"] is False
    assert kwargs["status"] == "success"
    assert kwargs["duration_ms"] >= 0
    assert kwargs["input_chars"] == 4
    assert kwargs["output_chars"] == 2
    assert kwargs["input_tokens"] == 3
    assert kwargs["output_tokens"] == 4
    assert kwargs["error_message"] is None


# 收到分片时标记流式并累计输出字符数
@pytest.mark.anyio
async def test_handler_marks_streaming_when_tokens_arrive() -> None:
    recorder = AsyncMock()
    handler = AiCallCallbackHandler(
        recorder=recorder, provider="GLM", model_name="glm-test"
    )
    run_id = uuid4()

    await handler.on_chat_model_start(
        {},
        [[HumanMessage(content="问题")]],
        run_id=run_id,
        metadata={"scene": "ai_chat_stream"},
    )
    await handler.on_llm_new_token("流", run_id=run_id)
    await handler.on_llm_new_token("式", run_id=run_id)
    await handler.on_llm_end(
        LLMResult(generations=[[ChatGeneration(message=AIMessage(content="流式"))]]),
        run_id=run_id,
    )

    kwargs = recorder.record.await_args.kwargs
    assert kwargs["streaming"] is True
    assert kwargs["output_chars"] == 2


# 调用失败时写入失败原因与已产生的输出字符数
@pytest.mark.anyio
async def test_handler_records_failure_with_partial_output() -> None:
    recorder = AsyncMock()
    handler = AiCallCallbackHandler(
        recorder=recorder, provider="Gemini", model_name="gemini-test"
    )
    run_id = uuid4()

    await handler.on_chat_model_start(
        {},
        [[HumanMessage(content="问题")]],
        run_id=run_id,
        metadata={"scene": "ai_chat_stream"},
    )
    await handler.on_llm_new_token("部分", run_id=run_id)
    await handler.on_llm_error(RuntimeError("boom"), run_id=run_id)

    kwargs = recorder.record.await_args.kwargs
    assert kwargs["status"] == "failed"
    assert kwargs["error_message"] == "boom"
    assert kwargs["streaming"] is True
    assert kwargs["output_chars"] == 2
    assert kwargs["input_tokens"] == 0
    assert kwargs["output_tokens"] == 0


# 未提供场景时回落到默认场景，超长场景按列宽截断
@pytest.mark.anyio
async def test_handler_resolves_scene_with_fallback_and_truncation() -> None:
    recorder = AsyncMock()
    handler = AiCallCallbackHandler(
        recorder=recorder,
        provider="GPT",
        model_name="gpt-test",
        default_scene="llm_call",
    )
    fallback_run = uuid4()
    long_run = uuid4()

    await handler.on_chat_model_start(
        {}, [[HumanMessage(content="a")]], run_id=fallback_run
    )
    await handler.on_llm_end(
        LLMResult(generations=[[ChatGeneration(message=AIMessage(content="b"))]]),
        run_id=fallback_run,
    )
    await handler.on_chat_model_start(
        {},
        [[HumanMessage(content="a")]],
        run_id=long_run,
        metadata={"scene": "s" * 40},
    )
    await handler.on_llm_end(
        LLMResult(generations=[[ChatGeneration(message=AIMessage(content="b"))]]),
        run_id=long_run,
    )

    scenes = [call.kwargs["scene"] for call in recorder.record.await_args_list]
    assert scenes == ["llm_call", "s" * 32]


# 未注入记录器或记录器写入异常时不影响模型调用流程
@pytest.mark.anyio
async def test_handler_swallows_unavailable_or_failing_recorder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disabled_handler = AiCallCallbackHandler(
        recorder=None, provider="GPT", model_name="gpt-test"
    )
    disabled_run = uuid4()
    await disabled_handler.on_chat_model_start(
        {}, [[HumanMessage(content="a")]], run_id=disabled_run
    )
    await disabled_handler.on_llm_end(
        LLMResult(generations=[[ChatGeneration(message=AIMessage(content="b"))]]),
        run_id=disabled_run,
    )

    recorder = AsyncMock()
    recorder.record.side_effect = RuntimeError("mysql down")
    warning = MagicMock()
    monkeypatch.setattr(callback_module, "Logger", MagicMock(warning=warning))
    failing_handler = AiCallCallbackHandler(
        recorder=recorder, provider="GPT", model_name="gpt-test"
    )
    failing_run = uuid4()
    await failing_handler.on_chat_model_start(
        {}, [[HumanMessage(content="a")]], run_id=failing_run
    )
    await failing_handler.on_llm_end(
        LLMResult(generations=[[ChatGeneration(message=AIMessage(content="b"))]]),
        run_id=failing_run,
    )

    recorder.record.assert_awaited_once()
    warning.assert_called_once()
