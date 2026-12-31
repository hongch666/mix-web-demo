import asyncio
from types import SimpleNamespace

from app.internal.graphql import schema
from app.internal.schemas import AiChatModelMetadata


class FakeChatService:
    """聊天初始化查询依赖的服务替身"""

    def __init__(self) -> None:
        self.models_calls = 0
        self.metadata_calls = 0

    async def get_available_models(self) -> list[str]:
        """返回可用模型标识列表"""
        self.models_calls += 1
        return ["gpt", "glm"]

    async def get_model_metadata(self) -> list[AiChatModelMetadata]:
        """返回模型展示资料"""
        self.metadata_calls += 1
        return [
            AiChatModelMetadata(
                service_key="gpt",
                user_id=5,
                name="GPT 助手",
                img="https://oss.example.com/gpt.png",
            ),
            AiChatModelMetadata(
                service_key="glm",
                user_id=6,
                name="GLM 助手",
                img=None,
            ),
        ]


def test_chat_bootstrap_returns_models_and_metadata() -> None:
    """聊天初始化一次返回模型列表与展示资料"""
    chat = FakeChatService()
    context = SimpleNamespace(
        user_id=1,
        session_factory=SimpleNamespace(),
        analyze=SimpleNamespace(),
        user=SimpleNamespace(),
        chat=chat,
        is_admin=lambda user_id: asyncio.sleep(0, result=False),
    )
    result = asyncio.run(
        schema.execute(
            """
            query {
              chatBootstrap {
                models
                modelMetadata { serviceKey userId name img }
              }
            }
            """,
            context_value=context,
        )
    )

    assert result.errors is None
    assert result.data == {
        "chatBootstrap": {
            "models": ["gpt", "glm"],
            "modelMetadata": [
                {
                    "serviceKey": "gpt",
                    "userId": "5",
                    "name": "GPT 助手",
                    "img": "https://oss.example.com/gpt.png",
                },
                {
                    "serviceKey": "glm",
                    "userId": "6",
                    "name": "GLM 助手",
                    "img": None,
                },
            ],
        }
    }
    assert chat.models_calls == 1
    assert chat.metadata_calls == 1
