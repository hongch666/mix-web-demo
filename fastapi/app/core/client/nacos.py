import os
import socket
import tempfile
import threading
import time
from typing import Any, Optional

import nacos

from app.core.base import Logger
from app.core.constants import HttpCode, Messages
from app.core.errors import BusinessException

from ..config import load_config

# Nacos 配置
nacos_config: dict[str, Any] = load_config("nacos")

SERVER_ADDRESSES: str = nacos_config["server_addresses"]
NAMESPACE: str = nacos_config["namespace"]
SERVICE_NAME: str = nacos_config["service_name"]
GROUP_NAME: str = nacos_config["group_name"]
USERNAME: str = nacos_config["username"]
PASSWORD: str = nacos_config["password"]
HEARTBEAT_INTERVAL: int = int(nacos_config["heartbeat_interval"])
REGISTER_RETRIES: int = int(nacos_config["register_retries"])
RETRY_INTERVAL: int = int(nacos_config["retry_interval"])

server_config: dict[str, Any] = load_config("server")
IP: str = server_config["ip"]
PORT: int = server_config["port"]


def _resolve_nacos_log_dir() -> str:
    """
    解析 Nacos SDK 的日志目录

    SDK 默认写入 ~/logs/nacos/，容器中 HOME 可能指向 /（如以非 root 用户运行时
    Docker 未配置 HOME），会因无权限在 / 下创建目录导致导入期失败
    因此显式指定到应用日志目录下，不可写时回退到系统临时目录
    """

    logs_path: str = str(load_config("logs")["path"])
    candidates: list[str] = [
        os.path.join(logs_path, "nacos"),
        os.path.join(tempfile.gettempdir(), "nacos"),
    ]

    for candidate in candidates:
        try:
            os.makedirs(candidate, exist_ok=True)
            if os.access(candidate, os.W_OK):
                return candidate
        except OSError:
            continue

    raise RuntimeError(Messages.NACOS_LOG_DIR_UNAVAILABLE(", ".join(candidates)))


def _build_client() -> nacos.NacosClient:
    """按 Nacos 配置（命名空间、账号密码、日志目录）构建 NacosClient 实例"""
    kwargs: dict[str, Any] = {"namespace": NAMESPACE}
    if USERNAME:
        kwargs["username"] = USERNAME
    if PASSWORD:
        kwargs["password"] = PASSWORD
    kwargs["logDir"] = _resolve_nacos_log_dir()
    return nacos.NacosClient(SERVER_ADDRESSES, **kwargs)


client: nacos.NacosClient = _build_client()


def _get_registration_ip(ip: str) -> str:
    """
    获取用于 Nacos 注册的 IP 地址
    - 网关以容器运行，注册地址必须是容器能回连的地址，不能固定为 127.0.0.1
    - ip 为空、127.0.0.1 或 0.0.0.0 时获取真实 IP 地址
    - 否则直接使用传入的 IP
    """

    if not ip or ip == "127.0.0.1" or ip == "0.0.0.0":
        # 自动解析真实 IP
        try:
            sock: socket.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.connect(("8.8.8.8", 80))
            real_ip: str = sock.getsockname()[0]
            sock.close()
            Logger.info(Messages.NACOS_LOCAL_IP_RESOLVED(real_ip))
            return real_ip
        except Exception as e:
            Logger.warning(Messages.NACOS_LOCAL_IP_RESOLVE_FAILED(e))
            return socket.gethostbyname(socket.gethostname())

    return ip


def register_instance(
    ip: str = IP, port: int = PORT, metadata: Optional[dict[str, str]] = None
) -> None:
    """向 Nacos 注册服务实例，失败时按配置次数与间隔重试直至抛出异常"""

    # 获取实际用于注册的 IP 地址
    registration_ip: str = _get_registration_ip(ip)

    last_error: Exception | None = None
    for attempt in range(1, REGISTER_RETRIES + 1):
        try:
            client.add_naming_instance(
                SERVICE_NAME,
                registration_ip,
                port,
                group_name=GROUP_NAME,
                metadata=metadata,
            )
            Logger.info(
                Messages.NACOS_REGISTERED(
                    SERVICE_NAME, registration_ip, port, GROUP_NAME
                )
            )
            return
        except Exception as e:
            last_error = e
            Logger.warning(Messages.NACOS_REGISTER_RETRY(attempt, REGISTER_RETRIES, e))
            time.sleep(RETRY_INTERVAL)

    raise RuntimeError(
        Messages.NACOS_REGISTER_FAILED(REGISTER_RETRIES, SERVER_ADDRESSES)
    ) from last_error


# 轮询负载均衡计数器
_round_robin_counters: dict[str, int] = {}
_round_robin_lock = threading.Lock()


def get_service_instance(
    service_name: str, exclude_endpoints: Optional[set[str]] = None
) -> dict[str, Any]:
    """获取健康且启用的服务实例，使用轮询负载均衡策略并尽量避开已尝试地址"""
    instances: dict[str, Any] = client.list_naming_instance(
        service_name, group_name=GROUP_NAME
    )
    hosts: list[dict[str, Any]] = [
        host
        for host in (instances.get("hosts") or [])
        if isinstance(host, dict)
        and host.get("healthy") is not False
        and host.get("enabled") is not False
        and host.get("enable") is not False
    ]
    if exclude_endpoints:
        preferred: list[dict[str, Any]] = [
            host
            for host in hosts
            if f"{host.get('ip')}:{host.get('port')}" not in exclude_endpoints
        ]
        if preferred:
            hosts = preferred
    if not hosts:
        raise BusinessException(
            Messages.AI_CHAT_NO_INSTANCE_MESSAGE,
            HttpCode.NOT_FOUND,
            Messages.ERROR_AI_CHAT_NO_INSTANCE,
        )

    # 轮询负载均衡
    with _round_robin_lock:
        current_index = _round_robin_counters.get(service_name, 0)
        selected_instance = hosts[current_index % len(hosts)]
        _round_robin_counters[service_name] = current_index + 1

    return selected_instance


def start_nacos(
    ip: str = "127.0.0.1",
    port: int = 8084,
    metadata: Optional[dict[str, str]] = None,
) -> None:
    """注册服务实例并启动守护线程周期性发送心跳保持在线"""
    register_instance(ip=ip, port=port, metadata=metadata)
    registration_ip: str = _get_registration_ip(ip)

    def keep_heartbeat() -> None:
        """按配置间隔循环向 Nacos 发送心跳，异常仅记录日志不中断循环"""
        while True:
            try:
                client.send_heartbeat(
                    SERVICE_NAME,
                    registration_ip,
                    port,
                    group_name=GROUP_NAME,
                    metadata=metadata,
                )
            except Exception as e:
                Logger.error(Messages.NACOS_HEARTBEAT_ERROR(e))
            time.sleep(HEARTBEAT_INTERVAL)

    threading.Thread(target=keep_heartbeat, daemon=True).start()
