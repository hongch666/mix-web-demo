from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI

from app import lifespan as lifespan_mod
from app.core.base import Logger


def _patch_lifespan_dependencies(
    monkeypatch: pytest.MonkeyPatch, grpc_server_result: Any
) -> dict[str, Any]:
    """替换 lifespan 全部外部基础设施依赖为离线桩并返回关键 mock 字典"""
    real_load_config = lifespan_mod.load_config

    def fake_load_config(section: str | None = None, key: str | None = None) -> Any:
        """读取真实配置并覆盖 grpc 端口、关闭 task 与 telemetry 开关"""
        if section == "grpc":
            return {"server": {"enabled": True, "port": 18084}}
        if section == "task":
            return {"enabled": False}
        if section == "telemetry":
            return {"enabled": False}
        return real_load_config(section, key)

    monkeypatch.setattr(lifespan_mod, "load_config", fake_load_config)
    if isinstance(grpc_server_result, Exception):
        start_grpc = AsyncMock(side_effect=grpc_server_result)
    else:
        start_grpc = AsyncMock(return_value=grpc_server_result)
    monkeypatch.setattr(lifespan_mod, "start_grpc_server", start_grpc)
    monkeypatch.setattr(lifespan_mod, "load_langsmith_config", Mock(return_value={}))
    monkeypatch.setattr(lifespan_mod, "init_langsmith", Mock())
    monkeypatch.setattr(lifespan_mod, "shutdown_langsmith", Mock())
    init_db = AsyncMock(return_value=True)
    monkeypatch.setattr(lifespan_mod, "init_databases_async", init_db)
    cache = SimpleNamespace(invalidate=AsyncMock())
    monkeypatch.setattr(
        lifespan_mod, "get_ai_user_config_cache", Mock(return_value=cache)
    )
    start_nacos = Mock()
    monkeypatch.setattr(lifespan_mod, "start_nacos", start_nacos)
    neo4j = SimpleNamespace(connect=AsyncMock(), close=AsyncMock())
    monkeypatch.setattr(lifespan_mod, "get_neo4j_client", Mock(return_value=neo4j))
    monkeypatch.setattr(lifespan_mod, "get_rabbitmq_client", Mock(return_value=None))
    monkeypatch.setattr(
        lifespan_mod, "start_cache_invalidation_subscriber", AsyncMock()
    )
    monkeypatch.setattr(lifespan_mod, "stop_cache_invalidation_subscriber", AsyncMock())
    monkeypatch.setattr(
        lifespan_mod, "resolve_analyze_service", Mock(return_value=SimpleNamespace())
    )
    monkeypatch.setattr(lifespan_mod, "resolve_task_enabled", Mock(return_value=False))
    monkeypatch.setattr(lifespan_mod, "set_internal_http_client", Mock())
    monkeypatch.setattr(lifespan_mod, "set_shared_http_client", Mock())
    monkeypatch.setattr(lifespan_mod, "shutdown_telemetry", Mock())
    grpc_client = SimpleNamespace(close=AsyncMock())
    monkeypatch.setattr(
        lifespan_mod, "get_grpc_internal_client", Mock(return_value=grpc_client)
    )
    dispose_engine = AsyncMock()
    monkeypatch.setattr(
        lifespan_mod, "async_engine", SimpleNamespace(dispose=dispose_engine)
    )
    return {
        "start_grpc": start_grpc,
        "start_nacos": start_nacos,
        "grpc_client": grpc_client,
        "neo4j": neo4j,
        "init_db": init_db,
        "dispose_engine": dispose_engine,
    }


@pytest.mark.anyio
async def test_lifespan_grpc_start_failure_degrades_to_http_and_logs_l2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 gRPC 启动失败记 L2 日志、不阻断 HTTP 启动、不写 grpc_port 并在停机时释放客户端连接池"""
    error_log = Mock()
    monkeypatch.setattr(Logger, "error", error_log)
    mocks = _patch_lifespan_dependencies(
        monkeypatch, RuntimeError("address already in use")
    )

    async with lifespan_mod.lifespan(FastAPI()):
        assert mocks["start_nacos"].call_args.kwargs["metadata"] is None
        assert not mocks["grpc_client"].close.called

    text = "\n".join(str(c.args[0]) for c in error_log.call_args_list)
    assert "[gRPC]" in text
    assert "18084" in text
    assert "RuntimeError" in text
    assert "address already in use" in text
    assert "已降级为仅 HTTP，未注册 grpc_port" in text
    mocks["grpc_client"].close.assert_awaited_once()
    mocks["neo4j"].close.assert_awaited_once()


@pytest.mark.anyio
async def test_lifespan_grpc_start_success_registers_metadata_and_stops_server(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 gRPC 启动成功时把 grpc_port 字符串写入 Nacos metadata 并在停机时优雅停止"""
    fake_server = SimpleNamespace(stop=AsyncMock())
    mocks = _patch_lifespan_dependencies(monkeypatch, fake_server)

    async with lifespan_mod.lifespan(FastAPI()):
        assert mocks["start_nacos"].call_args.kwargs["metadata"] == {
            "grpc_port": "18084"
        }
        fake_server.stop.assert_not_awaited()

    fake_server.stop.assert_awaited_once_with(grace=5)
    mocks["grpc_client"].close.assert_awaited_once()


@pytest.mark.anyio
async def test_lifespan_startup_and_shutdown_ordering(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 gRPC 在数据库初始化之后、Nacos 注册之前启动，停机时在数据库释放前清理后台任务"""
    order: list[str] = []
    fake_server = SimpleNamespace(
        stop=AsyncMock(side_effect=lambda grace: order.append("grpc_stop"))
    )
    mocks = _patch_lifespan_dependencies(monkeypatch, fake_server)
    mocks["init_db"].side_effect = lambda: order.append("init_db") or True

    async def fake_start_grpc(**kwargs: Any) -> Any:
        """记录 gRPC 启动顺序并返回桩服务端"""
        order.append("grpc_start")
        return fake_server

    mocks["start_grpc"].side_effect = fake_start_grpc
    mocks["start_nacos"].side_effect = lambda **kwargs: order.append("nacos")
    mocks["dispose_engine"].side_effect = lambda: order.append("dispose_db")

    async with lifespan_mod.lifespan(FastAPI()):
        pass

    assert order.index("init_db") < order.index("grpc_start") < order.index("nacos")
    assert order.index("grpc_stop") < order.index("dispose_db")


@pytest.mark.anyio
async def test_lifespan_shutdown_drains_before_grpc_client_and_pools_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """停机先停调度器与 MQ、再 drain 后台任务，之后才停 gRPC 服务端、关 gRPC 客户端与数据库连接池"""
    order: list[str] = []
    fake_server = SimpleNamespace(
        stop=AsyncMock(side_effect=lambda grace: order.append("grpc_stop"))
    )
    mocks = _patch_lifespan_dependencies(monkeypatch, fake_server)

    fake_scheduler = SimpleNamespace(
        shutdown=Mock(side_effect=lambda wait: order.append("scheduler_stop"))
    )
    monkeypatch.setattr(lifespan_mod, "resolve_task_enabled", Mock(return_value=True))
    monkeypatch.setattr(
        lifespan_mod, "start_scheduler", Mock(return_value=fake_scheduler)
    )

    rabbit_client = SimpleNamespace(connect=AsyncMock(), close_async=AsyncMock())
    monkeypatch.setattr(
        lifespan_mod, "get_rabbitmq_client", Mock(return_value=rabbit_client)
    )
    fake_consumer = SimpleNamespace(
        start=AsyncMock(),
        stop=AsyncMock(side_effect=lambda: order.append("mq_stop")),
    )
    monkeypatch.setattr(
        lifespan_mod,
        "SyncEventConsumerManager",
        Mock(return_value=fake_consumer),
    )
    monkeypatch.setattr(
        lifespan_mod,
        "drain_inflight_background_tasks",
        AsyncMock(side_effect=lambda: order.append("drain")),
    )
    monkeypatch.setattr(
        mocks["grpc_client"],
        "close",
        AsyncMock(side_effect=lambda: order.append("grpc_client_close")),
    )
    mocks["neo4j"].close.side_effect = lambda: order.append("neo4j_close")
    mocks["dispose_engine"].side_effect = lambda: order.append("dispose_db")

    async with lifespan_mod.lifespan(FastAPI()):
        pass

    expected_order = [
        "scheduler_stop",
        "mq_stop",
        "drain",
        "grpc_stop",
        "grpc_client_close",
        "neo4j_close",
        "dispose_db",
    ]
    assert [name for name in order if name in expected_order] == expected_order
