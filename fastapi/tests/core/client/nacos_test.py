from contextlib import suppress
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import app.core.client.nacos as nacos_module
from app.core.constants import HttpCode, Messages
from app.core.errors import BusinessException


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


def test_get_service_instance_filters_unhealthy_and_disabled_hosts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 get_service_instance 过滤 healthy=False 与 enabled=False 实例并仅在可用实例间轮询"""
    hosts = [
        {"ip": "10.0.0.1", "port": 8081, "healthy": False, "enabled": True},
        {"ip": "10.0.0.2", "port": 8082, "healthy": True, "enabled": False},
        {"ip": "10.0.0.3", "port": 8083, "healthy": True, "enabled": True},
        {"ip": "10.0.0.4", "port": 8084},
    ]
    fake_client = SimpleNamespace(
        list_naming_instance=Mock(return_value={"hosts": hosts})
    )
    monkeypatch.setattr(nacos_module, "client", fake_client)
    nacos_module._round_robin_counters.pop("spring", None)

    first = nacos_module.get_service_instance("spring")
    second = nacos_module.get_service_instance("spring")
    third = nacos_module.get_service_instance("spring")

    assert {first["ip"], second["ip"]} == {"10.0.0.3", "10.0.0.4"}
    assert third == first
    fake_client.list_naming_instance.assert_called_with(
        "spring", group_name=nacos_module.GROUP_NAME
    )


def test_get_service_instance_raises_business_exception_when_all_filtered_or_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证过滤后无可用实例或原始 hosts 为空时抛原有 404 BusinessException"""
    fake_client = SimpleNamespace(
        list_naming_instance=Mock(
            return_value={
                "hosts": [
                    {"ip": "10.0.0.1", "port": 8081, "healthy": False},
                    {"ip": "10.0.0.2", "port": 8082, "enabled": False},
                ]
            }
        )
    )
    monkeypatch.setattr(nacos_module, "client", fake_client)

    with pytest.raises(BusinessException) as caught:
        nacos_module.get_service_instance("spring")
    assert caught.value.status_code == HttpCode.NOT_FOUND
    assert caught.value.message == Messages.AI_CHAT_NO_INSTANCE_MESSAGE

    fake_client.list_naming_instance.return_value = {}
    with pytest.raises(BusinessException) as caught_empty:
        nacos_module.get_service_instance("spring")
    assert caught_empty.value.status_code == HttpCode.NOT_FOUND
    assert caught_empty.value.message == Messages.AI_CHAT_NO_INSTANCE_MESSAGE


def test_get_service_instance_prefers_unexcluded_endpoints_and_falls_back_when_all_excluded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证传入排除集合时优先返回未尝试实例，全部排除后仍回退到健康实例池"""
    fake_client = SimpleNamespace(
        list_naming_instance=Mock(
            return_value={
                "hosts": [
                    {"ip": "10.0.0.1", "port": 8081},
                    {"ip": "10.0.0.2", "port": 8082},
                ]
            }
        )
    )
    monkeypatch.setattr(nacos_module, "client", fake_client)
    nacos_module._round_robin_counters.pop("spring", None)

    excluded = {"10.0.0.1:8081"}
    for _ in range(3):
        picked = nacos_module.get_service_instance("spring", excluded)
        assert picked["ip"] == "10.0.0.2"

    both = {"10.0.0.1:8081", "10.0.0.2:8082"}
    fallback_picked = nacos_module.get_service_instance("spring", both)
    assert fallback_picked["ip"] in {"10.0.0.1", "10.0.0.2"}
