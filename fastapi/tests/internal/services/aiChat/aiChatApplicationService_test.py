import importlib
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, nullcontext
from unittest.mock import AsyncMock, Mock

import pytest

from app.core.base import StreamFrameContext
from app.core.constants import Defaults
from app.internal.schemas import AiChatRequest, AiChatStreamRequest, StreamFormat
from app.internal.services.aiChat import AiChatApplicationService, AiChatStreamEvent

ai_chat_module = importlib.import_module(
    "app.internal.services.aiChat.aiChatApplicationService"
)


def _service(monkeypatch: pytest.MonkeyPatch, user_id: int | None = 7):
    monkeypatch.setattr(ai_chat_module, "get_current_user_id", lambda: user_id)
    monkeypatch.setattr(
        ai_chat_module,
        "load_config",
        lambda name: (
            {"mode": "test"}
            if name == "server"
            else {
                "closeai": {
                    f"{provider}_model_name": "unit-model"
                    for provider in (
                        "gpt",
                        "gemini",
                        "glm",
                        "deepseek",
                        "claude",
                        "qwen",
                    )
                }
            }
        ),
    )
    monkeypatch.setattr(
        ai_chat_module, "get_langsmith_context", lambda **_: nullcontext()
    )
    model = Mock(service_name="GPT", model_name="db-unit-model")
    model.simple_chat = AsyncMock(return_value="回答中有错误二字")
    history = AsyncMock()
    return (
        AiChatApplicationService(Mock(resolve=AsyncMock(return_value=model)), history),
        model,
        history,
    )


@pytest.mark.anyio
async def test_send_keeps_ordinary_reply_with_error_word_and_saves_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, model, history = _service(monkeypatch)
    db = Mock()

    response = await service.send(
        AiChatRequest(message="问题", service="GPT", conversationId="c-1"),
        db,
    )

    assert response.message == "回答中有错误二字"
    assert response.conversationId == "c-1"
    assert response.userId == "7"
    assert model.simple_chat.await_args.kwargs["raise_on_error"] is True
    saved, passed_db = history.create_ai_history.await_args.args
    assert passed_db is db
    assert saved.user_id == 7
    assert saved.reply == response.message
    assert saved.ai_type == "GPT"


@pytest.mark.anyio
async def test_send_skips_history_for_system_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _, history = _service(monkeypatch, None)

    response = await service.send(AiChatRequest(message="问题"), Mock())

    assert response.userId == str(Defaults.SYSTEM_USER_ID)
    history.create_ai_history.assert_not_awaited()


@pytest.mark.anyio
async def test_send_propagates_model_failure_without_writing_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, model, history = _service(monkeypatch)
    model.simple_chat.side_effect = RuntimeError("模型失败")

    with pytest.raises(RuntimeError, match="模型失败"):
        await service.send(AiChatRequest(message="问题"), Mock())

    history.create_ai_history.assert_not_awaited()


@pytest.mark.anyio
async def test_stream_saves_content_and_thinking_then_releases_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, model, history = _service(monkeypatch)
    closed = False
    db = Mock()

    async def get_db() -> AsyncGenerator[Mock, None]:
        nonlocal closed
        try:
            yield db
        finally:
            closed = True

    @asynccontextmanager
    async def trace(**_):
        yield

    async def stream_chat(**_):
        yield {"type": Defaults.STREAM_TYPE_THINKING, "content": "推理"}
        yield {"type": Defaults.STREAM_TYPE_CONTENT, "content": "回答"}

    monkeypatch.setattr(ai_chat_module, "get_db", get_db)
    monkeypatch.setattr(ai_chat_module, "get_langsmith_context_async", trace)
    model.stream_chat = stream_chat

    context, events = await service.stream(AiChatStreamRequest(message="问题"))
    chunks = [event async for event in events]

    assert context.user_id == "7"
    assert context.service == "GPT"
    assert [(event.kind, event.content) for event in chunks] == [
        (Defaults.STREAM_TYPE_THINKING, "推理"),
        (Defaults.STREAM_TYPE_CONTENT, "回答"),
    ]
    saved, passed_db = history.create_ai_history.await_args.args
    assert passed_db is db
    assert saved.thinking == "推理"
    assert saved.reply == "回答"
    assert saved.ai_type == "GPT"
    assert closed is True


@pytest.mark.anyio
async def test_send_without_service_records_actual_selected_service_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """省略 service 时历史 ai_type 使用实际解析到的模型标识"""
    monkeypatch.setattr(ai_chat_module, "get_current_user_id", lambda: 7)
    monkeypatch.setattr(
        ai_chat_module, "get_langsmith_context", lambda **_: nullcontext()
    )
    model = Mock(service_name="Custom_2", model_name="unit-model")
    model.simple_chat = AsyncMock(return_value="动态回复")
    history = AsyncMock()
    registry = Mock(resolve=AsyncMock(return_value=model))
    service = AiChatApplicationService(registry, history)
    db = Mock()

    await service.send(AiChatRequest(message="问题"), db)

    registry.resolve.assert_awaited_once_with(None)
    saved = history.create_ai_history.await_args.args[0]
    assert saved.ai_type == "Custom_2"
    assert saved.reply == "动态回复"


@pytest.mark.anyio
async def test_stream_without_service_uses_selected_service_key_in_context_and_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """省略 service 时流式帧上下文与历史 ai_type 均使用实际选中的模型标识"""
    monkeypatch.setattr(ai_chat_module, "get_current_user_id", lambda: 7)
    model = Mock(service_name="Custom_Stream", model_name="unit-model")
    history = AsyncMock()
    registry = Mock(resolve=AsyncMock(return_value=model))
    service = AiChatApplicationService(registry, history)
    db = Mock()

    async def get_db() -> AsyncGenerator[Mock, None]:
        yield db

    @asynccontextmanager
    async def trace(**_):
        yield

    async def stream_chat(**_):
        yield {"type": Defaults.STREAM_TYPE_CONTENT, "content": "回答"}

    monkeypatch.setattr(ai_chat_module, "get_db", get_db)
    monkeypatch.setattr(ai_chat_module, "get_langsmith_context_async", trace)
    model.stream_chat = stream_chat

    context, events = await service.stream(AiChatStreamRequest(message="问题"))
    _ = [event async for event in events]

    registry.resolve.assert_awaited_once_with(None)
    assert context.service == "Custom_Stream"
    saved = history.create_ai_history.await_args.args[0]
    assert saved.ai_type == "Custom_Stream"


def _context() -> StreamFrameContext:
    return StreamFrameContext(
        conversation_id="conversation-1",
        chat_id="chat-1",
        user_id="7",
        service="GPT",
        model="unit-model",
        completion_id="chatcmpl-unit",
        created=1730000000,
    )


def _payload(frame: str) -> dict:
    return json.loads(frame.removeprefix("data: ").strip())


async def _events(*items: AiChatStreamEvent) -> AsyncGenerator[AiChatStreamEvent, None]:
    for item in items:
        yield item


@pytest.mark.anyio
async def test_stream_frames_uses_request_format_and_service_events() -> None:
    service = AiChatApplicationService(Mock(), Mock())
    service.stream = AsyncMock(
        return_value=(
            _context(),
            _events(AiChatStreamEvent(Defaults.STREAM_TYPE_CONTENT, "回答")),
        )
    )
    request = AiChatStreamRequest(message="问题", streamFormat=StreamFormat.OPENAI)

    frames = [frame async for frame in await service.stream_frames(request)]

    service.stream.assert_awaited_once_with(request)
    assert _payload(frames[1])["choices"][0]["delta"] == {"content": "回答"}


@pytest.mark.anyio
async def test_native_stream_accumulates_content_but_not_thinking() -> None:
    frames = [
        frame
        async for frame in AiChatApplicationService.format_stream(
            _context(),
            _events(
                AiChatStreamEvent(Defaults.STREAM_TYPE_THINKING, "思考"),
                AiChatStreamEvent(Defaults.STREAM_TYPE_CONTENT, "你"),
                AiChatStreamEvent(Defaults.STREAM_TYPE_CONTENT, "好"),
            ),
            False,
        )
    ]

    assert [_payload(frame)["data"]["message"] for frame in frames] == [
        "",
        "你",
        "你好",
    ]
    assert [_payload(frame)["data"]["chunk"] for frame in frames] == [
        "思考",
        "你",
        "好",
    ]


@pytest.mark.anyio
async def test_native_stream_emits_done_when_no_content() -> None:
    frames = [
        frame
        async for frame in AiChatApplicationService.format_stream(
            _context(),
            _events(AiChatStreamEvent(Defaults.STREAM_TYPE_THINKING, "思考")),
            False,
        )
    ]

    assert _payload(frames[-1])["data"]["message_type"] == Defaults.STREAM_TYPE_DONE


@pytest.mark.anyio
async def test_openai_stream_emits_role_error_finish_and_done() -> None:
    frames = [
        frame
        async for frame in AiChatApplicationService.format_stream(
            _context(),
            _events(
                AiChatStreamEvent(Defaults.STREAM_TYPE_CONTENT, ""),
                AiChatStreamEvent(Defaults.STREAM_TYPE_ERROR, "模型异常"),
                AiChatStreamEvent(Defaults.STREAM_TYPE_CONTENT, "回答"),
            ),
            True,
        )
    ]

    assert _payload(frames[0])["choices"][0]["delta"] == {"role": "assistant"}
    assert _payload(frames[1]) == {"error": {"message": "模型异常"}}
    assert _payload(frames[2])["choices"][0]["delta"] == {"content": "回答"}
    assert _payload(frames[3])["choices"][0]["finish_reason"] == "stop"
    assert frames[4] == "data: [DONE]\n\n"


@pytest.mark.anyio
async def test_stream_format_closes_source_when_client_disconnects() -> None:
    closed = False

    async def source() -> AsyncGenerator[AiChatStreamEvent, None]:
        nonlocal closed
        try:
            yield AiChatStreamEvent(Defaults.STREAM_TYPE_CONTENT, "第一段")
            yield AiChatStreamEvent(Defaults.STREAM_TYPE_CONTENT, "第二段")
        finally:
            closed = True

    frames = AiChatApplicationService.format_stream(_context(), source(), False)
    await anext(frames)
    await frames.aclose()

    assert closed is True
