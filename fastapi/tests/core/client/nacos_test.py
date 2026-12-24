from contextlib import suppress
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import app.core.client.nacos as nacos_module


class _StopHeartbeat(Exception):
    """用于终止心跳循环测试的自定义信号异常"""


def test_register_instance_passes_grpc_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证注册实例时把 grpc_port 元数据透传给 Nacos SDK"""
    fake_client = SimpleNamespace(add_naming_instance=Mock(), send_heartbeat=Mock())
    monkeypatch.setattr(nacos_module, "client", fake_client)
    monkeypatch.setattr(nacos_module, "_get_registration_ip", lambda ip: "10.1.2.3")
    monkeypatch.setattr(nacos_module.Logger, "info", lambda *args, **kwargs: None)

    nacos_module.register_instance(
        ip="10.1.2.3", port=8084, metadata={"grpc_port": "18084"}
    )

    kwargs = fake_client.add_naming_instance.call_args.kwargs
    assert kwargs["metadata"] == {"grpc_port": "18084"}
    assert fake_client.add_naming_instance.call_args.args[:3] == (
        nacos_module.SERVICE_NAME,
        "10.1.2.3",
        8084,
    )


def test_register_instance_default_metadata_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证未开启 gRPC 时不传 metadata 保持默认注册参数"""
    fake_client = SimpleNamespace(add_naming_instance=Mock())
    monkeypatch.setattr(nacos_module, "client", fake_client)
    monkeypatch.setattr(nacos_module, "_get_registration_ip", lambda ip: ip)
    monkeypatch.setattr(nacos_module.Logger, "info", lambda *args, **kwargs: None)

    nacos_module.register_instance(ip="10.1.2.4", port=8084)

    assert fake_client.add_naming_instance.call_args.kwargs["metadata"] is None


def test_start_nacos_heartbeat_carries_same_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证启动心跳线程时首次心跳携带与注册一致的 metadata"""

    class _SyncThread:
        def __init__(self, target, daemon: bool = False) -> None:
            self._target = target

        def start(self) -> None:
            with suppress(_StopHeartbeat):
                self._target()

    def stop_sleep(seconds: float) -> None:
        raise _StopHeartbeat()

    fake_client = SimpleNamespace(add_naming_instance=Mock(), send_heartbeat=Mock())
    monkeypatch.setattr(nacos_module, "client", fake_client)
    monkeypatch.setattr(nacos_module, "_get_registration_ip", lambda ip: "127.0.0.1")
    monkeypatch.setattr(nacos_module, "threading", SimpleNamespace(Thread=_SyncThread))
    monkeypatch.setattr(nacos_module.time, "sleep", stop_sleep)
    monkeypatch.setattr(nacos_module.Logger, "info", lambda *args, **kwargs: None)

    nacos_module.start_nacos(ip="127.0.0.1", port=8084, metadata={"grpc_port": "18084"})

    assert fake_client.send_heartbeat.call_count == 1
    assert fake_client.send_heartbeat.call_args.kwargs["metadata"] == {
        "grpc_port": "18084"
    }
