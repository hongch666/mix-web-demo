from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession
from strawberry.fastapi import BaseContext

from app.core.auth import AdminChecker, build_admin_checker
from app.core.middleware import get_current_user_id
from app.dependencies import (
    AiChatServiceDep,
    AnalyzeServiceDep,
    DbSessionFactoryDep,
    SpringClientDep,
    UserServiceDep,
)
from app.internal.services import AiChatService, AnalyzeService, UserService


class GraphqlContext(BaseContext):
    """保存单次 GraphQL 请求的业务依赖与已验证用户"""

    def __init__(
        self,
        user_id: int | None,
        session_factory: Callable[[], AsyncSession],
        analyze: AnalyzeService,
        user: UserService,
        chat: AiChatService,
        is_admin: AdminChecker,
    ) -> None:
        super().__init__()
        self.user_id = user_id
        self.session_factory = session_factory
        self.analyze = analyze
        self.user = user
        self.chat = chat
        self.is_admin = is_admin


async def get_graphql_context(
    session_factory: DbSessionFactoryDep,
    analyze: AnalyzeServiceDep,
    user: UserServiceDep,
    chat: AiChatServiceDep,
    spring: SpringClientDep,
) -> GraphqlContext:
    """由 FastAPI 装配 resolver 共用的请求上下文"""
    return GraphqlContext(
        get_current_user_id(),
        session_factory,
        analyze,
        user,
        chat,
        build_admin_checker(spring),
    )
