from typing import Any

import pytest

from app.internal.crud import AiCallMapper, get_ai_call_mapper
from app.internal.models import AiCall


class _FakeSession:
    """记录 add、commit 与 refresh 调用的假会话，不连接真实数据库"""

    def __init__(self) -> None:
        self.added: list[Any] = []
        self.committed: bool = False
        self.refreshed: list[Any] = []

    async def __aenter__(self) -> "_FakeSession":
        return self

    async def __aexit__(self, *_args: Any) -> None:
        return None

    def add(self, record: Any) -> None:
        self.added.append(record)

    async def commit(self) -> None:
        self.committed = True

    async def refresh(self, record: Any) -> None:
        self.refreshed.append(record)


# Mapper 在独立会话中写入审计实体并提交刷新
@pytest.mark.anyio
async def test_create_ai_call_persists_and_refreshes_entity() -> None:
    session = _FakeSession()
    mapper = AiCallMapper(session_factory=lambda: session)  # type: ignore[arg-type,return-value]
    ai_call = AiCall(
        run_id="run-1",
        user_id=7,
        scene="ai_chat_send",
        provider="GPT",
        model="gpt-4o-mini",
        streaming=False,
        status="success",
        duration_ms=120,
        input_chars=10,
        output_chars=20,
        input_tokens=15,
        output_tokens=25,
    )

    saved = await mapper.create_ai_call_async(ai_call)

    assert saved is ai_call
    assert session.committed is True
    assert session.added == [ai_call]
    assert session.refreshed == [ai_call]


# 相同会话工厂复用同一个 Mapper 单例
def test_get_ai_call_mapper_is_cached() -> None:
    session_factory = lambda: None  # noqa: E731
    get_ai_call_mapper.cache_clear()
    try:
        first = get_ai_call_mapper(session_factory)  # type: ignore[arg-type]
        second = get_ai_call_mapper(session_factory)  # type: ignore[arg-type]
    finally:
        get_ai_call_mapper.cache_clear()

    assert first is second
