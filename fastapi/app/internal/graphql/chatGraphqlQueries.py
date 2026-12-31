import strawberry
from strawberry.types import Info

from .graphqlContext import GraphqlContext
from .graphqlTypes import ChatModelMetadata


@strawberry.type
class ChatBootstrap:
    @strawberry.field
    async def models(self, info: Info[GraphqlContext, None]) -> list[str]:
        return await info.context.chat.get_available_models()

    @strawberry.field
    async def model_metadata(
        self, info: Info[GraphqlContext, None]
    ) -> list[ChatModelMetadata]:
        return [
            ChatModelMetadata.from_dto(item)
            for item in await info.context.chat.get_model_metadata()
        ]


@strawberry.type
class ChatQueries:
    @strawberry.field
    async def chat_bootstrap(self) -> ChatBootstrap:
        return ChatBootstrap()
