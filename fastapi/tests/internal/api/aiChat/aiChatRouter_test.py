from collections.abc import AsyncGenerator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from tests.internal.api.router_test_support import RouterAuth, router_client

from app.dependencies import AiChatApplicationServiceDep, AiChatServiceDep, DbSession
from app.internal.api.aiChat.aiChatRouter import router
from app.internal.schemas import AiChatResponseData

_DB = "unit-test-db-session"


def _recording_mock(calls: list[tuple[Any, ...]], result: Any) -> AsyncMock:
    """构造记录位置实参的 AsyncMock，闭包不被依赖默认值的深拷贝隔离"""

    async def _impl(*args: Any) -> Any:
        calls.append(args)
        return result

    return AsyncMock(side_effect=_impl)


def test_get_ai_chat_models_returns_available_models(
    router_auth: RouterAuth,
) -> None:
    """模型列表接口返回聊天服务可用模型标识列表"""
    calls: list[tuple[Any, ...]] = []
    chat_service = SimpleNamespace(
        get_available_models=_recording_mock(calls, ["gpt_main", "claude_pro"])
    )

    with router_client(router, overrides={AiChatServiceDep: chat_service}) as client:
        response = client.get("/ai-chat/models")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] == ["gpt_main", "claude_pro"]
    assert calls == [()]


def test_get_model_metadata_returns_schema_items(
    router_auth: RouterAuth,
) -> None:
    """模型展示资料接口按响应模型序列化资料列表"""
    calls: list[tuple[Any, ...]] = []
    chat_service = SimpleNamespace(
        get_model_metadata=_recording_mock(
            calls,
            [
                {
                    "service_key": "gpt_main",
                    "user_id": 12,
                    "name": "GPT 助手",
                    "img": "https://example.com/avatar.png",
                },
                {
                    "service_key": "claude_pro",
                    "user_id": 13,
                    "name": "Claude 助手",
                },
            ],
        )
    )

    with router_client(router, overrides={AiChatServiceDep: chat_service}) as client:
        response = client.get("/ai-chat/model-metadata")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert len(body["data"]) == 2
    assert body["data"][0]["service_key"] == "gpt_main"
    assert body["data"][1]["img"] is None
    assert calls == [()]


def test_send_message_returns_chat_data_and_calls_service_with_db(
    router_auth: RouterAuth,
) -> None:
    """普通聊天接口把请求体与数据库会话交给应用服务并返回聊天结果"""
    calls: list[tuple[Any, ...]] = []
    chat_service = SimpleNamespace(
        send=_recording_mock(
            calls,
            AiChatResponseData(
                message="你好，我是助手",
                conversationId="conv-100",
                chatId="chat-200",
                userId="u-1",
                timestamp=1735000000,
            ),
        )
    )

    with router_client(
        router,
        overrides={
            DbSession: _DB,
            AiChatApplicationServiceDep: chat_service,
        },
    ) as client:
        response = client.post(
            "/ai-chat/send",
            json={"message": "你好", "user_id": "u-1", "service": "gpt_main"},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["message"] == "你好，我是助手"
    assert body["data"]["conversation_id"] == "conv-100"
    assert body["data"]["chat_id"] == "chat-200"
    assert len(calls) == 1
    request_arg, db_arg = calls[0]
    assert db_arg == _DB
    assert request_arg.message == "你好"
    assert request_arg.userId == "u-1"
    assert request_arg.service == "gpt_main"


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"message": "   "},
        {"message": "你好", "service": "1invalid"},
    ],
)
def test_send_message_rejects_invalid_body(
    router_auth: RouterAuth, payload: dict[str, Any]
) -> None:
    """普通聊天消息为空或缺少字段或服务标识非法时返回 400 且不调用服务"""
    calls: list[tuple[Any, ...]] = []
    chat_service = SimpleNamespace(send=_recording_mock(calls, None))

    with router_client(
        router, overrides={AiChatApplicationServiceDep: chat_service}
    ) as client:
        response = client.post("/ai-chat/send", json=payload)

    assert response.status_code == 400
    assert response.json()["code"] == 400
    assert calls == []


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"message": "   "},
        {"message": "你好", "stream_format": "unknown"},
    ],
)
def test_stream_message_rejects_invalid_body(
    router_auth: RouterAuth, payload: dict[str, Any]
) -> None:
    """流式聊天消息为空或帧格式非法时返回 400 且不调用流式服务"""
    calls: list[tuple[Any, ...]] = []
    chat_service = SimpleNamespace(stream_frames=_recording_mock(calls, None))

    with router_client(
        router, overrides={AiChatApplicationServiceDep: chat_service}
    ) as client:
        response = client.post("/ai-chat/stream", json=payload)

    assert response.status_code == 400
    assert response.json()["code"] == 400
    assert calls == []


def test_stream_message_returns_sse_frames(
    router_auth: RouterAuth,
) -> None:
    """流式聊天接口以 SSE 媒体类型完整消费服务返回的异步帧生成器"""

    async def fake_frames() -> AsyncGenerator[str, None]:
        yield 'data: {"chunk": "你好"}\n\n'
        yield "data: [DONE]\n\n"

    calls: list[tuple[Any, ...]] = []

    async def _stream_impl(*args: Any) -> Any:
        calls.append(args)
        return fake_frames()

    chat_service = SimpleNamespace(stream_frames=AsyncMock(side_effect=_stream_impl))

    with router_client(
        router, overrides={AiChatApplicationServiceDep: chat_service}
    ) as client:
        response = client.post(
            "/ai-chat/stream",
            json={"message": "讲个故事", "stream_format": "native"},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert 'data: {"chunk": "你好"}' in response.text
    assert "data: [DONE]" in response.text
    assert len(calls) == 1
    request_arg = calls[0][0]
    assert request_arg.message == "讲个故事"
    assert request_arg.streamFormat == "native"


def test_stream_message_supports_openai_format(
    router_auth: RouterAuth,
) -> None:
    """stream_format 为 openai 时请求模型枚举正确解析并返回标准结束帧"""

    async def fake_frames() -> AsyncGenerator[str, None]:
        yield 'data: {"choices": []}\n\n'
        yield "data: [DONE]\n\n"

    calls: list[tuple[Any, ...]] = []

    async def _stream_impl(*args: Any) -> Any:
        calls.append(args)
        return fake_frames()

    chat_service = SimpleNamespace(stream_frames=AsyncMock(side_effect=_stream_impl))

    with router_client(
        router, overrides={AiChatApplicationServiceDep: chat_service}
    ) as client:
        response = client.post(
            "/ai-chat/stream",
            json={"message": "hello", "stream_format": "openai"},
        )

    assert response.status_code == 200
    assert "data: [DONE]" in response.text
    request_arg = calls[0][0]
    assert request_arg.streamFormat == "openai"
