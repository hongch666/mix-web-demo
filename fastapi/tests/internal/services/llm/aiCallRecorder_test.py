from typing import Any
from unittest.mock import MagicMock

import pytest

import app.internal.services.llm.aiCallRecorder as recorder_module
from app.internal.models import AiCallRecord
from app.internal.services.llm import AiCallRecorder


class _FakeSession:
    """记录 add 与 commit 调用的假会话，不连接真实数据库"""

    def __init__(self, fail: bool = False) -> None:
        self.added: list[Any] = []
        self.committed: bool = False
        self._fail: bool = fail

    async def __aenter__(self) -> "_FakeSession":
        return self

    async def __aexit__(self, *_args: Any) -> None:
        return None

    def add(self, record: Any) -> None:
        self.added.append(record)

    async def commit(self) -> None:
        if self._fail:
            raise RuntimeError("mysql down")
        self.committed = True


@pytest.mark.anyio
async def test_record_persists_ai_call_metadata() -> None:
    session = _FakeSession()
    recorder = AiCallRecorder(session_factory=lambda: session)  # type: ignore[arg-type,return-value]

    await recorder.record(
        user_id=7,
        scene="chat_send",
        provider="GPT",
        model="gpt-4o-mini",
        streaming=False,
        status="success",
        duration_ms=120,
        input_chars=10,
        output_chars=20,
        error_message=None,
    )

    assert session.committed is True
    assert len(session.added) == 1
    saved = session.added[0]
    assert isinstance(saved, AiCallRecord)
    assert saved.user_id == 7
    assert saved.scene == "chat_send"
    assert saved.provider == "GPT"
    assert saved.model == "gpt-4o-mini"
    assert saved.streaming is False
    assert saved.status == "success"
    assert saved.duration_ms == 120
    assert saved.input_chars == 10
    assert saved.output_chars == 20
    assert saved.error_message is None


@pytest.mark.anyio
async def test_record_truncates_long_error_and_swallows_commit_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session = _FakeSession(fail=True)
    warning = MagicMock()
    monkeypatch.setattr(recorder_module, "Logger", MagicMock(warning=warning))
    recorder = AiCallRecorder(session_factory=lambda: session)  # type: ignore[arg-type,return-value]

    await recorder.record(
        user_id=None,
        scene="chat_stream",
        provider="GLM",
        model="glm-4",
        streaming=True,
        status="failed",
        duration_ms=50,
        input_chars=1,
        output_chars=0,
        error_message="e" * 600,
    )

    assert session.added[0].error_message == "e" * 512
    warning.assert_called_once()
