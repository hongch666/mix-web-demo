import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from app.internal.graphql.graphqlContext import GraphqlContext, get_graphql_context
import app.internal.graphql.graphqlContext as graphql_context_module


def test_get_graphql_context_assembles_viewer_and_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """校验请求上下文从当前上下文变量读取用户并装配服务与管理员检查器"""
    monkeypatch.setattr(
        graphql_context_module,
        "get_current_user_id",
        lambda: 42,
    )
    session_factory: Any = SimpleNamespace(name="session_factory")
    analyze: Any = SimpleNamespace(name="analyze")
    user: Any = SimpleNamespace(name="user")
    chat: Any = SimpleNamespace(name="chat")

    class FakeSpringClient:
        """记录管理员校验调用的 Spring 客户端替身"""

        async def is_admin_user(self, user_id: int) -> bool:
            """模拟管理员判断"""
            return user_id == 42

    context = asyncio.run(
        get_graphql_context(
            session_factory,
            analyze,
            user,
            chat,
            FakeSpringClient(),  # type: ignore[arg-type]
        )
    )

    assert isinstance(context, GraphqlContext)
    assert context.user_id == 42
    assert context.session_factory is session_factory
    assert context.analyze is analyze
    assert context.user is user
    assert context.chat is chat
    assert asyncio.run(context.is_admin(42)) is True
    assert asyncio.run(context.is_admin(7)) is False


def test_get_graphql_context_keeps_anonymous_viewer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未登录时用户上下文保留为空值"""
    monkeypatch.setattr(
        graphql_context_module,
        "get_current_user_id",
        lambda: None,
    )
    context = asyncio.run(
        get_graphql_context(
            SimpleNamespace(),
            SimpleNamespace(),
            SimpleNamespace(),
            SimpleNamespace(),
            SimpleNamespace(),  # type: ignore[arg-type]
        )
    )
    assert context.user_id is None
