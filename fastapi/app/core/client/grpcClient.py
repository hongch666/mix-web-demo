import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Optional

import grpc
import grpc.aio
from google.protobuf import descriptor_pool, message_factory
from google.protobuf.message import Message

from app.core.auth import InternalTokenUtil
from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import HeaderNames, HttpCode, Messages
from app.core.errors import BusinessException
from app.core.middleware import (
    get_current_session_id,
    get_current_token,
    get_current_user_id,
    get_current_username,
)
from app.core.telemetry.metrics import (
    client_duration,
    client_requests,
    grpc_client_duration,
    grpc_client_requests,
    grpc_fallback,
)

from .grpcCodec import response_to_data
from .nacos import GROUP_NAME, client as default_nacos_client

# gRPC 单条消息最大收发长度（32 MiB）
_MAX_MESSAGE_LENGTH: int = 32 * 1024 * 1024
# gRPC Channel 消息长度上限配置项
_CHANNEL_OPTIONS: tuple[tuple[str, int], ...] = (
    ("grpc.max_send_message_length", _MAX_MESSAGE_LENGTH),
    ("grpc.max_receive_message_length", _MAX_MESSAGE_LENGTH),
)
# Nacos 实例目标列表短 TTL 缓存秒数，避免每次 RPC 都查询注册中心
_TARGET_CACHE_TTL_SECONDS: float = 5.0
# 联动现有 HTTP 客户端告警指标时使用的固定调用方式标签
_METRIC_METHOD_GRPC: str = "gRPC"

_TRANSIENT_GRPC_CODES: frozenset[grpc.StatusCode] = frozenset(
    {
        grpc.StatusCode.UNAVAILABLE,
        grpc.StatusCode.DEADLINE_EXCEEDED,
        grpc.StatusCode.RESOURCE_EXHAUSTED,
    }
)
_GRPC_TO_HTTP_STATUS: dict[grpc.StatusCode, int] = {
    grpc.StatusCode.INVALID_ARGUMENT: HttpCode.BAD_REQUEST,
    grpc.StatusCode.UNAUTHENTICATED: HttpCode.UNAUTHORIZED,
    grpc.StatusCode.PERMISSION_DENIED: HttpCode.FORBIDDEN,
    grpc.StatusCode.NOT_FOUND: HttpCode.NOT_FOUND,
    grpc.StatusCode.ALREADY_EXISTS: HttpCode.CONFLICT,
    grpc.StatusCode.FAILED_PRECONDITION: HttpCode.UNPROCESSABLE_ENTITY,
    grpc.StatusCode.RESOURCE_EXHAUSTED: HttpCode.TOO_MANY_REQUESTS,
    grpc.StatusCode.UNAVAILABLE: HttpCode.SERVICE_UNAVAILABLE,
}
_DETAIL_STATUS_PATTERN: re.Pattern[str] = re.compile(r"^\[(\d{3})\]\s*(.*)$", re.S)
_FALLBACK_HTTP_TIMEOUT_KEY: str = "timeout"
_RESPONSE_TYPE_CACHE: dict[str, type[Message]] = {}


class GrpcTargetNotFoundError(Exception):
    """下游服务无可用 gRPC 实例或 Nacos 寻址异常时抛出的寻址失败"""


@dataclass(frozen=True)
class GrpcClientSettings:
    """gRPC 客户端开关、回退、超时与访问日志配置快照"""

    enabled: bool = True
    fallback_http: bool = True
    timeout_ms: float = 30000.0
    access_log: bool = True
    max_message_size: int = _MAX_MESSAGE_LENGTH


def _as_bool(value: Any, default: bool) -> bool:
    """将配置值安全转换为布尔值，无法识别时返回默认值"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
    return default


def load_grpc_client_settings(
    grpc_config: Optional[dict[str, Any]] = None,
) -> GrpcClientSettings:
    """从 grpc.client 配置段读取客户端参数，缺失或解析异常时记 L3 WARNING 并采用默认值"""
    section: dict[str, Any] = (
        grpc_config if grpc_config is not None else (load_config("grpc") or {})
    )
    raw_client: Any = section.get("client") if isinstance(section, dict) else None
    client_cfg: dict[str, Any] = raw_client if isinstance(raw_client, dict) else {}

    defaults = GrpcClientSettings()
    enabled = defaults.enabled
    fallback_http = defaults.fallback_http
    access_log = defaults.access_log
    timeout_ms = defaults.timeout_ms

    for key, default in (
        ("enabled", defaults.enabled),
        ("fallback_http", defaults.fallback_http),
        ("access_log", defaults.access_log),
    ):
        if key not in client_cfg:
            Logger.warning(
                f"{Messages.GRPC_CLIENT_CONFIG_MISSING_PREFIX}{key}{Messages.GRPC_CONFIG_USE_DEFAULT}{default}"
            )
    if "enabled" in client_cfg:
        enabled = _as_bool(client_cfg["enabled"], defaults.enabled)
    if "fallback_http" in client_cfg:
        fallback_http = _as_bool(client_cfg["fallback_http"], defaults.fallback_http)
    if "access_log" in client_cfg:
        access_log = _as_bool(client_cfg["access_log"], defaults.access_log)

    raw_timeout: Any = client_cfg.get(_FALLBACK_HTTP_TIMEOUT_KEY, defaults.timeout_ms)
    try:
        timeout_ms = float(raw_timeout)
        if timeout_ms <= 0:
            raise ValueError(Messages.GRPC_TIMEOUT_INVALID)
    except (TypeError, ValueError):
        timeout_ms = defaults.timeout_ms
        Logger.warning(
            f"{Messages.GRPC_CLIENT_CONFIG_PREFIX}{_FALLBACK_HTTP_TIMEOUT_KEY}{Messages.GRPC_CONFIG_PARSE_USE_DEFAULT}{timeout_ms:g}"
        )

    raw_max_msg: Any = client_cfg.get("max_message_size", defaults.max_message_size)
    try:
        max_message_size = int(raw_max_msg)
        if max_message_size <= 0:
            raise ValueError(Messages.GRPC_MAX_MESSAGE_SIZE_INVALID)
    except (TypeError, ValueError):
        max_message_size = defaults.max_message_size
        Logger.warning(
            f"{Messages.GRPC_CLIENT_CONFIG_PREFIX}max_message_size{Messages.GRPC_CONFIG_PARSE_USE_DEFAULT}{max_message_size}"
        )

    return GrpcClientSettings(
        enabled=enabled,
        fallback_http=fallback_http,
        timeout_ms=timeout_ms,
        access_log=access_log,
        max_message_size=max_message_size,
    )


def _flag_enabled(value: Any) -> bool:
    """判断 Nacos 实例 healthy/enable 标记是否有效（缺省视为 True）"""
    if value is None:
        return True
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("false", "0", "no", "off")


def _serialize_request(message: Any) -> bytes:
    """把 protobuf 请求消息序列化为字节串供 grpc.aio 通用调用使用"""
    data: bytes = message.SerializeToString()
    return data


def _response_items_count(data: Any) -> int:
    """估算响应结果条数用于日志摘要，不展开大列表内容"""
    if data is None:
        return 0
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict) and isinstance(data.get("list"), list):
        return len(data["list"])
    return 1


class GrpcChannelPool:
    """按 Nacos 实例 grpc_port 寻址并按 target 缓存复用 grpc.aio Channel 的连接池"""

    def __init__(
        self,
        nacos_client: Any | None = None,
        group_name: str | None = None,
        channel_factory: Callable[[str], grpc.aio.Channel] | None = None,
    ) -> None:
        """注入可选的 Nacos 客户端、分组名与 Channel 工厂，缺省复用全局 Nacos 客户端与明文 Channel"""
        self._nacos_client: Any = (
            nacos_client if nacos_client is not None else default_nacos_client
        )
        self._group_name: str = (
            group_name if group_name is not None else str(GROUP_NAME)
        )
        self._channel_factory: Callable[[str], grpc.aio.Channel] | None = (
            channel_factory
        )
        self._channels: dict[str, grpc.aio.Channel] = {}
        self._targets_cache: dict[str, tuple[float, list[str]]] = {}
        self._known_targets: dict[str, set[str]] = {}
        self._targets_lock: asyncio.Lock = asyncio.Lock()
        self._rr_counter: int = 0
        self._max_message_size: int | None = None

    def _cached_targets(self, service_name: str) -> list[str] | None:
        """返回指定服务仍在 5 秒 TTL 内的缓存目标列表，过期或不存在返回 None"""
        cached = self._targets_cache.get(service_name)
        if cached is not None and cached[0] > time.monotonic():
            return cached[1]
        return None

    async def _close_channel(self, channel: grpc.aio.Channel) -> None:
        """关闭单个 Channel 并容忍异常，失败时记 WARNING 日志"""
        try:
            await channel.close()
        except Exception as exc:
            Logger.warning(
                f"{Messages.GRPC_CLIENT_CLOSE_FAILED_PREFIX}{type(exc).__name__}"
            )

    async def _evict_stale_channels(self, service_name: str, active: set[str]) -> None:
        """关闭并移除该服务上一次已知但本次刷新已不在健康目标集合中的旧 Channel"""
        previous: set[str] = self._known_targets.get(service_name, set())
        for stale in sorted(previous - active):
            channel = self._channels.pop(stale, None)
            if channel is not None:
                await self._close_channel(channel)
        self._known_targets[service_name] = active

    async def _load_targets(self, service_name: str) -> list[str]:
        """从缓存或 Nacos 健康实例加载排序后的 grpc_port 目标列表并清理失效 Channel"""
        cached = self._cached_targets(service_name)
        if cached is not None:
            return cached

        async with self._targets_lock:
            cached = self._cached_targets(service_name)
            if cached is not None:
                return cached
            try:
                result: Any = await asyncio.to_thread(
                    self._nacos_client.list_naming_instance,
                    service_name,
                    group_name=self._group_name,
                )
            except Exception as exc:
                raise GrpcTargetNotFoundError(
                    f"查询 Nacos 实例异常 {type(exc).__name__}"
                ) from exc

            hosts: Any = result.get("hosts") if isinstance(result, dict) else None
            targets: set[str] = set()
            for host in hosts or []:
                if not isinstance(host, dict):
                    continue
                if not _flag_enabled(host.get("healthy")) or not _flag_enabled(
                    host.get("enable")
                ):
                    continue
                metadata: Any = host.get("metadata")
                raw_port: Any = (
                    metadata.get("grpc_port") if isinstance(metadata, dict) else None
                )
                ip: str = str(host.get("ip") or "").strip()
                if not ip or raw_port is None:
                    continue
                try:
                    port: int = int(str(raw_port).strip())
                except (TypeError, ValueError):
                    continue
                if 1 <= port <= 65535:
                    targets.add(f"{ip}:{port}")

            ordered: list[str] = sorted(targets)
            await self._evict_stale_channels(service_name, set(ordered))
            if not ordered:
                raise GrpcTargetNotFoundError(
                    f"服务 {service_name} 无带合法 grpc_port 的健康实例"
                )
            self._targets_cache[service_name] = (
                time.monotonic() + _TARGET_CACHE_TTL_SECONDS,
                ordered,
            )
            return ordered

    async def resolve_targets(self, service_name: str) -> list[str]:
        """获取完整候选 gRPC 目标列表并按轮询游标轮转起点，供单次逻辑 RPC 去重遍历"""
        ordered: list[str] = await self._load_targets(service_name)
        offset: int = self._rr_counter % len(ordered)
        self._rr_counter += 1
        return ordered[offset:] + ordered[:offset]

    async def resolve_target(self, service_name: str) -> str:
        """从缓存或 Nacos 健康实例中筛选带合法 grpc_port 的地址，清理失效 Channel 后轮询返回一个 ip:port"""
        return (await self.resolve_targets(service_name))[0]

    def _channel_options(self) -> tuple[tuple[str, int], ...]:
        """读取 yaml grpc.client.max_message_size 组装收发消息上限 options，缺省用 32 MiB"""
        if self._max_message_size is None:
            grpc_cfg: dict[str, Any] = load_config("grpc") or {}
            raw_client: Any = (
                grpc_cfg.get("client") if isinstance(grpc_cfg, dict) else None
            )
            client_cfg: dict[str, Any] = (
                raw_client if isinstance(raw_client, dict) else {}
            )
            raw_size: Any = client_cfg.get("max_message_size", _MAX_MESSAGE_LENGTH)
            try:
                size = int(raw_size)
            except (TypeError, ValueError):
                size = _MAX_MESSAGE_LENGTH
            self._max_message_size = size if size > 0 else _MAX_MESSAGE_LENGTH
        size = self._max_message_size
        return (
            ("grpc.max_send_message_length", size),
            ("grpc.max_receive_message_length", size),
        )

    def get_channel(self, target: str) -> grpc.aio.Channel:
        """获取指定 target 的长连接 Channel，首次访问时按 yaml 配置的消息上限创建并缓存"""
        channel: Optional[grpc.aio.Channel] = self._channels.get(target)
        if channel is None:
            channel = (
                self._channel_factory(target)
                if self._channel_factory is not None
                else grpc.aio.insecure_channel(target, options=self._channel_options())
            )
            self._channels[target] = channel
        return channel

    async def close(self) -> None:
        """关闭并清空全部缓存的 Channel 与实例缓存，单个关闭异常记 WARNING 不影响其余连接释放"""
        channels: list[grpc.aio.Channel] = list(self._channels.values())
        self._channels.clear()
        self._targets_cache.clear()
        self._known_targets.clear()
        for channel in channels:
            await self._close_channel(channel)


class GrpcInternalClient:
    """内部 gRPC 客户端公共底座：统一 metadata 注入、超时、L5-L8 日志与只读 HTTP 回退"""

    def __init__(
        self,
        pool: GrpcChannelPool | None = None,
        settings: GrpcClientSettings | None = None,
        token_util: InternalTokenUtil | None = None,
    ) -> None:
        """注入可选的 Channel 连接池、客户端配置与令牌工具，缺省按 YAML grpc.client 配置构造并记录一次 L4 装配日志"""
        self._pool: GrpcChannelPool = pool or GrpcChannelPool()
        self._settings: GrpcClientSettings = settings or load_grpc_client_settings()
        self._token_util: Optional[InternalTokenUtil] = token_util
        Logger.info(
            f"[gRPC] client config service=internal enabled={self.enabled} "
            f"fallbackHttp={self._settings.fallback_http} "
            f"accessLog={self._settings.access_log} "
            f"timeoutMs={self._settings.timeout_ms:g}"
        )

    @property
    def enabled(self) -> bool:
        """返回 gRPC 客户端优先开关是否开启"""
        return self._settings.enabled

    @property
    def pool(self) -> GrpcChannelPool:
        """返回底层 Channel 连接池实例"""
        return self._pool

    async def close(self) -> None:
        """关闭客户端持有的全部 Channel 长连接，供应用停机生命周期调用"""
        await self._pool.close()

    async def call(
        self,
        service_name: str,
        full_method: str,
        request_message: Message,
        response_cls: type[Message] | None = None,
        *,
        idempotent: bool,
        timeout_seconds: float | None = None,
        fallback_http: Callable[[], Awaitable[Any]] | None = None,
        fallback_path: str = "",
    ) -> Any:
        """优先发起 gRPC 调用，幂等瞬时错误先跨目标各试一次，寻址未发出或候选全败且开启回退时走 HTTP"""
        if not self.enabled:
            if fallback_http is None:
                raise BusinessException(
                    f"gRPC 客户端未启用且未提供 HTTP 兜底: {service_name}",
                    HttpCode.BAD_GATEWAY,
                    Messages.ERROR_SERVICE_CALL_FAILED,
                )
            return await fallback_http()

        timeout_sec: float = (
            float(timeout_seconds)
            if timeout_seconds is not None and timeout_seconds > 0
            else self._settings.timeout_ms / 1000.0
        )
        started_at: float = time.perf_counter()
        allow_discovery_fallback: bool = (
            self._settings.fallback_http and fallback_http is not None
        )

        candidates: list[str] = []
        try:
            resolve_targets_fn: Callable[[str], Awaitable[list[str]]] | None = getattr(
                self._pool, "resolve_targets", None
            )
            if resolve_targets_fn is not None:
                try:
                    candidates = list(await resolve_targets_fn(service_name))
                except GrpcTargetNotFoundError:
                    candidates = []
            if not candidates:
                candidates = [await self._pool.resolve_target(service_name)]
        except GrpcTargetNotFoundError as exc:
            duration_ms: int = int((time.perf_counter() - started_at) * 1000)
            self._record_grpc_metrics(
                service_name, full_method, started_at, "unavailable", "failure"
            )
            Logger.warning(
                f"[gRPC] client resolve failed path={full_method} "
                f"service={service_name} target=none duration={duration_ms}ms "
                f"reason=discovery_not_found error={exc} "
                f"action={'fallback_http' if allow_discovery_fallback else 'raise_error'}"
            )
            if allow_discovery_fallback and fallback_http is not None:
                grpc_fallback.labels(service_name, full_method).inc()
                return await self._run_http_fallback(
                    full_method,
                    "none",
                    "discovery_not_found",
                    fallback_http,
                    fallback_path,
                    started_at,
                )
            raise BusinessException(
                Messages.GRPC_CLIENT_NO_AVAILABLE_INSTANCE(service_name),
                HttpCode.SERVICE_UNAVAILABLE,
                Messages.ERROR_SERVICE_CALL_FAILED,
            ) from exc

        metadata: tuple[tuple[str, str], ...] = self._build_metadata()
        resp_type: type[Message] = response_cls or self._infer_response_type(
            request_message
        )
        total_candidates: int = len(candidates)

        for index, target in enumerate(candidates):
            is_last_target: bool = index == total_candidates - 1
            channel: grpc.aio.Channel = self._pool.get_channel(target)
            rpc_call: Any = channel.unary_unary(
                full_method,
                request_serializer=_serialize_request,
                response_deserializer=resp_type.FromString,
            )
            try:
                response: Message = await rpc_call(
                    request_message,
                    timeout=timeout_sec,
                    metadata=metadata,
                )
                data: Any = response_to_data(response)
            except grpc.RpcError as exc:
                code: Optional[grpc.StatusCode] = exc.code()
                details: str = exc.details() or str(exc) or type(exc).__name__
                duration_ms = int((time.perf_counter() - started_at) * 1000)
                is_transient: bool = code in _TRANSIENT_GRPC_CODES
                can_retry_target: bool = (
                    idempotent and is_transient and not is_last_target
                )
                will_fallback: bool = (
                    idempotent
                    and is_transient
                    and is_last_target
                    and allow_discovery_fallback
                    and fallback_http is not None
                )
                code_name: str = code.name if code is not None else "UNKNOWN"
                self._record_grpc_metrics(
                    service_name,
                    full_method,
                    started_at,
                    code_name.lower(),
                    "failure",
                )
                summary: str = details[:200]
                message: str = (
                    f"[gRPC] client failed path={full_method} target={target} "
                    f"code={code_name} duration={duration_ms}ms error={summary} "
                    f"fallback={'http' if will_fallback else 'none'} "
                    f"action={'retry_target' if can_retry_target else 'stop'}"
                )
                if is_transient:
                    Logger.warning(message)
                else:
                    Logger.error(message)

                if can_retry_target:
                    Logger.warning(
                        Messages.GRPC_CLIENT_RETRY_NEXT_TARGET(
                            full_method,
                            target,
                            candidates[index + 1],
                            code_name,
                        )
                    )
                    continue

                if will_fallback and fallback_http is not None:
                    grpc_fallback.labels(service_name, full_method).inc()
                    return await self._run_http_fallback(
                        full_method,
                        target,
                        f"{code_name}: {summary}",
                        fallback_http,
                        fallback_path,
                        started_at,
                    )
                raise self._map_rpc_error(code, details) from exc
            except Exception:
                self._record_grpc_metrics(
                    service_name, full_method, started_at, "unknown", "failure"
                )
                raise

            self._record_grpc_metrics(
                service_name, full_method, started_at, "ok", "success"
            )
            if self._settings.access_log:
                duration_ms = int((time.perf_counter() - started_at) * 1000)
                Logger.info(
                    f"[gRPC] client path={full_method} target={target} "
                    f"duration={duration_ms}ms status=OK "
                    f"items={_response_items_count(data)}"
                )
            return data

        raise BusinessException(
            Messages.GRPC_CLIENT_NO_AVAILABLE_INSTANCE(service_name),
            HttpCode.SERVICE_UNAVAILABLE,
            Messages.ERROR_SERVICE_CALL_FAILED,
        )

    @staticmethod
    def _record_grpc_metrics(
        service_name: str,
        full_method: str,
        started_at: float,
        grpc_code: str,
        outcome: str,
    ) -> None:
        """记录单次 gRPC 尝试的专属指标与现有 client_requests/client_duration 告警联动指标"""
        elapsed: float = max(0.0, time.perf_counter() - started_at)
        client_requests.labels(service_name, _METRIC_METHOD_GRPC, outcome).inc()
        client_duration.labels(service_name, _METRIC_METHOD_GRPC).observe(elapsed)
        grpc_client_requests.labels(service_name, full_method, grpc_code).inc()
        grpc_client_duration.labels(service_name, full_method).observe(elapsed)

    @staticmethod
    def _infer_response_type(request_message: Message) -> type[Message]:
        """按 protobuf 全局描述符池由 RpcRequest 全名推导并获取对应 RpcResponse 消息类型"""
        full_name: str = request_message.DESCRIPTOR.full_name
        resp_full_name: str = (
            f"{full_name[:-7]}Response" if full_name.endswith("Request") else full_name
        )
        cached: type[Message] | None = _RESPONSE_TYPE_CACHE.get(resp_full_name)
        if cached is not None:
            return cached
        desc = descriptor_pool.Default().FindMessageTypeByName(resp_full_name)
        cls: type[Message] = message_factory.GetMessageClass(desc)
        _RESPONSE_TYPE_CACHE[resp_full_name] = cls
        return cls

    @staticmethod
    def _printable_ascii_field(field_label: str, raw: Optional[str]) -> Optional[str]:
        """过滤出 0x20-0x7E 可打印 ASCII 字符（剔除控制字符与 CR/LF），过滤后为空时告警并省略该字段且不打印原值"""
        if not raw:
            return None
        filtered: str = "".join(ch for ch in raw if 32 <= ord(ch) <= 126)
        if filtered:
            return filtered
        Logger.warning(
            f"{Messages.GRPC_METADATA_PREFIX}{field_label}{Messages.GRPC_METADATA_NON_ASCII_SUFFIX}"
        )
        return None

    def _build_metadata(self) -> tuple[tuple[str, str], ...]:
        """生成出站 gRPC metadata：内部令牌签发失败记错后不带令牌继续调用，非 ASCII 上下文头按可打印 ASCII 过滤"""
        metadata: list[tuple[str, str]] = []
        user_id: Optional[int] = get_current_user_id()
        try:
            if self._token_util is None:
                self._token_util = InternalTokenUtil()
            token_user_id: int = user_id if user_id is not None and user_id > 0 else -1
            service_cfg: dict[str, Any] = load_config("nacos") or {}
            service_name: str = str(service_cfg.get("service_name") or "fastapi")
            internal_token: str = self._token_util.generate_internal_token(
                token_user_id, service_name
            )
            metadata.append(
                (
                    "internal-token",
                    f"{HeaderNames.BEARER_PREFIX}{internal_token}",
                )
            )
        except Exception as exc:
            Logger.error(
                f"{Messages.INTERNAL_TOKEN_GENERATION_FAILED(exc)}{Messages.GRPC_TOKEN_FALLBACK_SUFFIX}"
            )

        if user_id is not None:
            metadata.append(("x-user-id", str(user_id)))
        username = self._printable_ascii_field("x-username", get_current_username())
        if username:
            metadata.append(("x-username", username))
        session_id = self._printable_ascii_field(
            "x-session-id", get_current_session_id()
        )
        if session_id:
            metadata.append(("x-session-id", session_id))
        token = self._printable_ascii_field("authorization", get_current_token())
        if token:
            metadata.append(("authorization", f"{HeaderNames.BEARER_PREFIX}{token}"))
        return tuple(metadata)

    @staticmethod
    def _map_rpc_error(
        code: Optional[grpc.StatusCode], details: str
    ) -> BusinessException:
        """将非 OK gRPC 错误按 details 的 [httpStatus] 前缀或 gRPC code 映射为 BusinessException"""
        match: Optional[re.Match[str]] = _DETAIL_STATUS_PATTERN.match(details.strip())
        if match is not None:
            status: int = int(match.group(1))
            msg: str = match.group(2).strip() or details
            return BusinessException(msg, status, Messages.ERROR_SERVICE_CALL_FAILED)
        status = (
            _GRPC_TO_HTTP_STATUS.get(code, HttpCode.BAD_GATEWAY)
            if code is not None
            else HttpCode.BAD_GATEWAY
        )
        return BusinessException(
            details[:200] or "下游 gRPC 调用失败",
            status,
            Messages.ERROR_SERVICE_CALL_FAILED,
        )

    async def _run_http_fallback(
        self,
        full_method: str,
        target: str,
        reason: str,
        fallback_http: Callable[[], Awaitable[Any]],
        fallback_path: str,
        started_at: float,
    ) -> Any:
        """在当前调用上下文内执行 HTTP 回退并记录 L8 结果日志，回退失败记 ERROR 后原样抛出"""
        try:
            result: Any = await fallback_http()
        except Exception as exc:
            duration_ms: int = int((time.perf_counter() - started_at) * 1000)
            Logger.error(
                f"[gRPC] client fallback failed path={full_method} "
                f"target={target} fallbackPath={fallback_path} reason={reason} "
                f"result={type(exc).__name__} total_duration={duration_ms}ms"
            )
            raise
        duration_ms = int((time.perf_counter() - started_at) * 1000)
        Logger.warning(
            f"[gRPC] client fallback path={full_method} target={target} "
            f"fallbackPath={fallback_path} reason={reason} result=success "
            f"total_duration={duration_ms}ms"
        )
        return result


@lru_cache
def get_grpc_internal_client() -> GrpcInternalClient:
    """获取进程级共享的 GrpcInternalClient 单例，供各下游业务客户端装配注入"""
    return GrpcInternalClient()
