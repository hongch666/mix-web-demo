"""聊天请求格式参数的单元测试"""

import pytest
from pydantic import ValidationError

from app.internal.schemas import AiChatRequest, AiChatStreamRequest, StreamFormat


# streamFormat 是可选参数，不传时保持 native
def test_chat_stream_request_defaults_to_native_format() -> None:
    request = AiChatStreamRequest(message="你好")

    assert request.streamFormat is StreamFormat.NATIVE


# 显式传 openai 时切换到标准分片格式
def test_chat_stream_request_accepts_openai_format() -> None:
    request = AiChatStreamRequest(message="你好", streamFormat="openai")

    assert request.streamFormat is StreamFormat.OPENAI


# 非法的 streamFormat 被参数校验拒绝
def test_chat_stream_request_rejects_unknown_format() -> None:
    with pytest.raises(ValidationError):
        AiChatStreamRequest(message="你好", streamFormat="sse")


# 空白消息被 message 校验器拒绝
def test_chat_request_rejects_blank_message() -> None:
    with pytest.raises(ValidationError) as error:
        AiChatRequest(message="   ")

    assert error.value.errors()[0]["type"] == "message_empty"


# 格式非法的 service 值被校验拒绝
def test_chat_request_rejects_invalid_service_key() -> None:
    with pytest.raises(ValidationError) as error:
        AiChatRequest(message="你好", service="Unknown model")

    assert error.value.errors()[0]["type"] == "service_invalid"


# 合法的自定义 service 值正常放行
def test_chat_request_accepts_custom_service_key() -> None:
    request = AiChatRequest(message="你好", service="Custom_2")

    assert request.service == "Custom_2"


# 不传 service 或显式传 null 时不绑定固定默认模型，交由服务端动态选择
@pytest.mark.parametrize(
    "payload", [{"message": "你好"}, {"message": "你好", "service": None}]
)
def test_chat_request_without_service_has_no_fixed_default(
    payload: dict[str, object],
) -> None:
    request = AiChatRequest.model_validate(payload)

    assert request.service is None
