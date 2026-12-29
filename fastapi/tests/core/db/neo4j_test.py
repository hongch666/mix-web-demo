import asyncio
import logging
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest
from neomodel.async_.query import _log_slow_query
from neomodel.config import get_config

from app.core.base import Logger
from app.core.db import (
    CypherDebugLogHandler,
    NEO4J_QUERY_LOGGER_NAMES,
    apply_cypher_debug_config,
    neo4j as neo4j_module,
    resolve_cypher_debug_config,
)


@pytest.fixture(autouse=True)
def _restore_cypher_debug_state() -> Iterator[None]:
    """恢复 neomodel 全局配置与 Cypher logger 状态，避免用例之间相互影响"""
    settings = get_config()
    original_enabled: bool = settings.cypher_debug
    original_slow_queries: float = settings.slow_queries
    original_loggers: dict[str, tuple[int, list[logging.Handler], bool]] = {
        name: (
            logging.getLogger(name).level,
            list(logging.getLogger(name).handlers),
            logging.getLogger(name).propagate,
        )
        for name in NEO4J_QUERY_LOGGER_NAMES
    }

    yield

    settings.cypher_debug = original_enabled
    settings.slow_queries = original_slow_queries
    for name, (level, handlers, propagate) in original_loggers.items():
        query_logger: logging.Logger = logging.getLogger(name)
        query_logger.setLevel(level)
        query_logger.handlers = handlers
        query_logger.propagate = propagate


# 配置段缺失、开关未声明或取值无法识别为真时保持关闭并采用 0 秒阈值
def test_resolve_cypher_debug_config_defaults_to_disabled() -> None:
    assert resolve_cypher_debug_config(None) == (False, 0.0)
    assert resolve_cypher_debug_config({}) == (False, 0.0)
    assert resolve_cypher_debug_config({"cypher_debug": False}) == (False, 0.0)


# 声明了开关与阈值时按声明取值，环境变量写入的字符串形式同样可识别
def test_resolve_cypher_debug_config_reads_declared_values() -> None:
    assert resolve_cypher_debug_config({"cypher_debug": True, "slow_queries": 1.5}) == (
        True,
        1.5,
    )
    assert resolve_cypher_debug_config({"cypher_debug": "true"}) == (True, 0.0)
    assert resolve_cypher_debug_config({"cypher_debug": "FALSE"}) == (False, 0.0)


# 阈值为负或无法转换为数字时回落到 0 秒，避免 neomodel 校验配置时抛错
def test_resolve_cypher_debug_config_sanitizes_threshold() -> None:
    assert resolve_cypher_debug_config({"cypher_debug": True, "slow_queries": -3}) == (
        True,
        0.0,
    )
    assert resolve_cypher_debug_config(
        {"cypher_debug": True, "slow_queries": "abc"}
    ) == (True, 0.0)


# 开启时同步 neomodel 开关并给两个 Cypher logger 挂上项目日志 handler
def test_apply_cypher_debug_config_enables_logging() -> None:
    apply_cypher_debug_config(True, 0.5)

    settings = get_config()
    assert settings.cypher_debug is True
    assert settings.slow_queries == 0.5
    for name in NEO4J_QUERY_LOGGER_NAMES:
        query_logger: logging.Logger = logging.getLogger(name)
        assert query_logger.level == logging.DEBUG
        assert query_logger.propagate is False
        assert any(
            isinstance(handler, CypherDebugLogHandler)
            for handler in query_logger.handlers
        )


# 关闭时同步关闭 neomodel 开关、摘掉 handler 并恢复默认传播行为
def test_apply_cypher_debug_config_disables_logging() -> None:
    apply_cypher_debug_config(True, 0.5)
    apply_cypher_debug_config(False)

    settings = get_config()
    assert settings.cypher_debug is False
    assert settings.slow_queries == 0.0
    for name in NEO4J_QUERY_LOGGER_NAMES:
        query_logger: logging.Logger = logging.getLogger(name)
        assert query_logger.level == logging.NOTSET
        assert query_logger.propagate is True
        assert not any(
            isinstance(handler, CypherDebugLogHandler)
            for handler in query_logger.handlers
        )


# 重复开启不会叠加 handler，避免同一条 Cypher 日志被输出多次
def test_apply_cypher_debug_config_is_idempotent() -> None:
    apply_cypher_debug_config(True)
    apply_cypher_debug_config(True)

    query_logger: logging.Logger = logging.getLogger("neomodel.async_.query")

    assert (
        sum(
            isinstance(handler, CypherDebugLogHandler)
            for handler in query_logger.handlers
        )
        == 1
    )


# 开启后 Cypher logger 的 DEBUG 记录经 handler 转交项目日志封装
def test_cypher_debug_log_is_forwarded_to_project_logger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forwarded: list[str] = []
    monkeypatch.setattr(Logger, "debug", forwarded.append)

    apply_cypher_debug_config(True)
    logging.getLogger("neomodel.async_.query").debug("query: MATCH (n) RETURN n")

    assert forwarded == ["query: MATCH (n) RETURN n"]


# 与 neomodel 的实际接线：开关打开后其内部慢查询日志能落到项目日志上
def test_neomodel_slow_query_log_reaches_project_logger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    forwarded: list[str] = []
    monkeypatch.setattr(Logger, "debug", forwarded.append)

    apply_cypher_debug_config(True)
    _log_slow_query("MATCH (n) RETURN n", {"password": "unit-test-secret"}, 0.3)

    assert len(forwarded) == 1
    assert "MATCH (n) RETURN n" in forwarded[0]
    assert "unit-test-secret" not in forwarded[0]


def _new_neo4j_client(monkeypatch: pytest.MonkeyPatch) -> neo4j_module.Neo4jClient:
    """用离线假配置构造 Neo4jClient，不读取本地 application.yaml"""
    monkeypatch.setattr(
        neo4j_module,
        "load_config",
        lambda section: {
            "neo4j": {
                "uri": "bolt://127.0.0.1:7687",
                "user": "neo4j",
                "password": "unit-test-secret",
            }
        },
    )
    return neo4j_module.Neo4jClient()


@pytest.mark.anyio
async def test_install_schema_serializes_concurrent_calls_and_resets_on_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """并发 install_schema 在锁保护下只安装一次约束，close 重置标记后再次安装"""
    client = _new_neo4j_client(monkeypatch)
    started = asyncio.Event()
    release = asyncio.Event()
    install_calls = 0

    async def fake_install_all_labels(stdout: Any = None) -> None:
        """记录安装次数并模拟安装耗时等待屏障"""
        nonlocal install_calls
        install_calls += 1
        started.set()
        await release.wait()

    fake_adb = SimpleNamespace(
        driver=object(),
        install_all_labels=fake_install_all_labels,
        close_connection=AsyncMock(),
    )
    monkeypatch.setattr(neo4j_module, "adb", fake_adb)

    first = asyncio.create_task(client.install_schema())
    second = asyncio.create_task(client.install_schema())
    try:
        await asyncio.wait_for(started.wait(), timeout=1.0)
        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), timeout=2.0)
    finally:
        release.set()
        for task in (first, second):
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    assert install_calls == 1
    assert client._schema_installed is True

    await client.close()
    assert client._schema_installed is False
    assert fake_adb.close_connection.await_count == 1

    await client.install_schema()
    assert install_calls == 2
    assert client._schema_installed is True


class _FakeWriteSession:
    """模拟 neo4j driver.session() 的异步上下文，返回可控 run/consume 行为"""

    def __init__(self, run_side_effect: Any = None, summary: Any = None) -> None:
        """记录会话参数与异常行为"""
        self.run = AsyncMock(side_effect=run_side_effect)
        self.summary = summary
        if run_side_effect is None:
            self.run = AsyncMock(
                return_value=SimpleNamespace(consume=AsyncMock(return_value=summary))
            )

    async def __aenter__(self) -> "_FakeWriteSession":
        """进入会话上下文"""
        return self

    async def __aexit__(self, *args: Any) -> None:
        """退出会话上下文不吞异常"""
        return None


@pytest.mark.anyio
async def test_run_write_query_raises_on_failure_and_returns_summary_on_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """写库异常、未连接与驱动缺失均抛异常，成功时返回 consume 摘要"""
    client = _new_neo4j_client(monkeypatch)
    monkeypatch.setattr(client, "connect", AsyncMock(return_value=True))
    summary = SimpleNamespace(counters=SimpleNamespace(nodes_deleted=3))

    driver = SimpleNamespace(session=lambda: _FakeWriteSession(summary=summary))
    monkeypatch.setattr(neo4j_module, "adb", SimpleNamespace(driver=driver))
    assert await client.run_write_query("CREATE (n:X)", {"a": 1}) is summary

    failing_driver = SimpleNamespace(
        session=lambda: _FakeWriteSession(
            run_side_effect=RuntimeError("cypher write failed")
        )
    )
    monkeypatch.setattr(neo4j_module, "adb", SimpleNamespace(driver=failing_driver))
    with pytest.raises(RuntimeError, match="cypher write failed"):
        await client.run_write_query("CREATE (n:X)", {})

    monkeypatch.setattr(neo4j_module, "adb", SimpleNamespace(driver=None))
    with pytest.raises(RuntimeError):
        await client.run_write_query("CREATE (n:X)", {})

    monkeypatch.setattr(client, "connect", AsyncMock(return_value=False))
    with pytest.raises(RuntimeError):
        await client.run_write_query("CREATE (n:X)", {})
