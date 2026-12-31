import contextvars
import re
import time
from collections.abc import Iterable
from typing import Any

import grpc
import grpc.aio
import jwt
from opentelemetry.instrumentation.grpc import aio_server_interceptor

from app.core.auth import InternalTokenUtil
from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import Messages
from app.core.errors import BusinessException
from app.core.middleware.contextMiddleware import (
    internal_token_ctx_var,
    session_id_ctx_var,
    token_ctx_var,
    user_id_ctx_var,
    username_ctx_var,
)

from app.core.telemetry.metrics import grpc_server_duration, grpc_server_requests

from . import (
    aiPb2Grpc as ai_pb_grpc,
    analyzePb2Grpc as analyze_pb_grpc,
    searchPb2Grpc as pb2_grpc,
)
from .servicer import (
    AiInternalServicer,
    AnalyzeInternalServicer,
    SearchInternalServicer,
)

# gRPC 单条消息最大收发长度（32 MiB），与客户端保持一致
_MAX_MESSAGE_LENGTH: int = 32 * 1024 * 1024
# gRPC 服务端 Channel 消息长度上限配置项
_GRPC_SERVER_OPTIONS: tuple[tuple[str, int], ...] = (
    ("grpc.max_send_message_length", _MAX_MESSAGE_LENGTH),
    ("grpc.max_receive_message_length", _MAX_MESSAGE_LENGTH),
)

_METADATA_TOKEN_KEYS: tuple[str, ...] = ("internal-token", "x-internal-token")
_BEARER_PREFIX: str = "Bearer "
_DETAIL_HTTP_STATUS: re.Pattern[str] = re.compile(r"^\[(\d{3})\]")
_GRPC_4XX_CODES: frozenset[grpc.StatusCode] = frozenset(
    {
        grpc.StatusCode.INVALID_ARGUMENT,
        grpc.StatusCode.UNAUTHENTICATED,
        grpc.StatusCode.PERMISSION_DENIED,
        grpc.StatusCode.NOT_FOUND,
        grpc.StatusCode.ALREADY_EXISTS,
        grpc.StatusCode.FAILED_PRECONDITION,
    }
)
_GRPC_CODE_HTTP_FALLBACK: dict[grpc.StatusCode, int] = {
    grpc.StatusCode.INVALID_ARGUMENT: 400,
    grpc.StatusCode.UNAUTHENTICATED: 401,
    grpc.StatusCode.PERMISSION_DENIED: 403,
    grpc.StatusCode.NOT_FOUND: 404,
    grpc.StatusCode.ALREADY_EXISTS: 409,
    grpc.StatusCode.FAILED_PRECONDITION: 422,
    grpc.StatusCode.RESOURCE_EXHAUSTED: 429,
    grpc.StatusCode.INTERNAL: 500,
    grpc.StatusCode.UNAVAILABLE: 503,
}


def _as_bool(value: Any, default: bool) -> bool:
    """把配置中的布尔值或字符串布尔值安全转换为 bool"""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off"):
            return False
    return default


def _safe_peer(context: grpc.aio.ServicerContext) -> str:
    """读取 gRPC 对端地址，测试桩或异常情况下回退 unknown"""
    try:
        return str(context.peer() or "unknown")
    except Exception:
        return "unknown"


def _strip_bearer(value: str | None) -> str | None:
    """剥离 Bearer 前缀返回裸令牌，非 Bearer 或空白值返回 None"""
    if not value:
        return None
    text = value.strip()
    if text.startswith(_BEARER_PREFIX):
        text = text[len(_BEARER_PREFIX) :].strip()
        return text or None
    return None


def _internal_token_value(value: str | None) -> str | None:
    """提取内部令牌：兼容 Bearer 前缀与裸令牌两种写法，空白返回 None"""
    if not value:
        return None
    text = value.strip()
    if text.startswith(_BEARER_PREFIX):
        text = text[len(_BEARER_PREFIX) :].strip()
    return text or None


def _metadata_map(metadata: Iterable[tuple[str, Any]]) -> dict[str, str]:
    """把 gRPC metadata 转为小写键字典，过滤空值并转为字符串"""
    result: dict[str, str] = {}
    for key, value in metadata:
        if value is not None:
            result[str(key).lower()] = str(value)
    return result


def _unverified_user_id(raw_token: str | None) -> int | None:
    """从已通过拦截器校验的 JWT 内部令牌中无验签解析 userId（仅用于上下文补齐，失败返回 None）"""
    if not raw_token:
        return None
    try:
        claims: Any = jwt.decode(raw_token, options={"verify_signature": False})
        if isinstance(claims, dict) and claims.get("userId") is not None:
            return int(claims["userId"])
    except Exception:
        return None
    return None


def _http_status_from_details(code: grpc.StatusCode, details: str) -> int:
    """优先从 details 的 [httpStatus] 前缀解析原 HTTP 状态码，缺失时按 gRPC code 兜底"""
    match: re.Match[str] | None = _DETAIL_HTTP_STATUS.match(details.strip())
    if match is not None:
        return int(match.group(1))
    return _GRPC_CODE_HTTP_FALLBACK.get(code, 500)


def _response_items(response: Any) -> int:
    """提取响应中的条目数量用于访问日志摘要，非列表响应按 1 计"""
    items: Any = getattr(response, "items", None)
    if isinstance(items, (list, tuple)) or (
        items is not None
        and not isinstance(items, (str, bytes, dict))
        and hasattr(items, "__len__")
    ):
        return len(items)
    return 1


class InternalTokenInterceptor(grpc.aio.ServerInterceptor):
    """gRPC 服务端内部令牌拦截器：统一校验 metadata 中的内部令牌，语义对齐 HTTP X-Internal-Token"""

    def __init__(self, token_util: InternalTokenUtil | None = None) -> None:
        """注入可选的内部令牌工具实例，缺省时使用进程内 InternalTokenUtil 单例"""
        self._token_util = token_util

    async def intercept_service(
        self, continuation: Any, handler_call_details: grpc.HandlerCallDetails
    ) -> Any:
        """在调用进入 Servicer 前校验内部令牌，未通过时记 L12 WARNING 并以 UNAUTHENTICATED 终止"""
        token = self._extract_token(handler_call_details.invocation_metadata)
        valid, category = self._validate(token)
        if valid:
            return await continuation(handler_call_details)

        handler = await continuation(handler_call_details)
        if handler is None or handler.unary_unary is None:
            return handler

        rpc_path: str = handler_call_details.method

        async def deny(request: Any, context: grpc.aio.ServicerContext) -> Any:
            """记录不含令牌原文的鉴权失败日志并拒绝未通过校验的 gRPC 请求"""
            Logger.warning(
                f"[gRPC] server auth failed path={rpc_path} "
                f"peer={_safe_peer(context)} category={category} code=UNAUTHENTICATED"
            )
            await context.abort(grpc.StatusCode.UNAUTHENTICATED, "内部令牌缺失或无效")

        return grpc.unary_unary_rpc_method_handler(
            deny,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )

    @staticmethod
    def _extract_token(metadata: Iterable[tuple[str, Any]]) -> str | None:
        """从 gRPC metadata 中提取内部令牌并去除 Bearer 前缀"""
        for key, value in metadata:
            if key.lower() in _METADATA_TOKEN_KEYS and value:
                text = str(value).strip()
                if text.startswith(_BEARER_PREFIX):
                    text = text[len(_BEARER_PREFIX) :].strip()
                return text or None
        return None

    def _validate(self, token: str | None) -> tuple[bool, str]:
        """验签并校验有效期返回是否通过与失败类别（missing/expired/invalid），不打印令牌值"""
        if not token:
            return False, "missing"
        try:
            util = self._token_util or InternalTokenUtil()
            self._token_util = util
            util.validate_internal_token(token)
            return True, ""
        except Exception as exc:
            if isinstance(exc, BusinessException) and exc.error == (
                Messages.ERROR_INTERNAL_TOKEN_EXPIRED
            ):
                return False, "expired"
            if type(exc).__name__ == "ExpiredSignatureError":
                return False, "expired"
            return False, "invalid"


class ContextVarsServerInterceptor(grpc.aio.ServerInterceptor):
    """把 gRPC metadata 中的用户、会话与令牌信息写入 contextvars 并在调用结束后恢复"""

    async def intercept_service(
        self, continuation: Any, handler_call_details: grpc.HandlerCallDetails
    ) -> Any:
        """包装一元调用写入 5 个请求上下文变量，finally 中按 Token 全部 reset 防泄漏"""
        handler = await continuation(handler_call_details)
        if handler is None or handler.unary_unary is None:
            return handler

        async def wrap(request: Any, context: grpc.aio.ServicerContext) -> Any:
            """提取 metadata 设置上下文变量并在业务完成后恢复现场"""
            md = _metadata_map(context.invocation_metadata() or ())
            user_id: int | None = None
            raw_user_id: str = md.get("x-user-id", "").strip()
            if raw_user_id:
                try:
                    user_id = int(raw_user_id)
                except ValueError:
                    user_id = None
            raw_internal_token: str | None = None
            for key in _METADATA_TOKEN_KEYS:
                candidate = _internal_token_value(md.get(key))
                if candidate:
                    raw_internal_token = candidate
                    break
            if user_id is None:
                user_id = _unverified_user_id(raw_internal_token)

            username: str | None = md.get("x-username") or None
            session_id: str | None = md.get("x-session-id") or None
            token: str | None = _strip_bearer(md.get("authorization"))

            tokens: list[contextvars.Token[Any]] = [
                user_id_ctx_var.set(user_id),
                username_ctx_var.set(username),
                session_id_ctx_var.set(session_id),
                token_ctx_var.set(token),
                internal_token_ctx_var.set(raw_internal_token),
            ]
            try:
                return await handler.unary_unary(request, context)
            finally:
                user_id_ctx_var.reset(tokens[0])
                username_ctx_var.reset(tokens[1])
                session_id_ctx_var.reset(tokens[2])
                token_ctx_var.reset(tokens[3])
                internal_token_ctx_var.reset(tokens[4])

        return grpc.unary_unary_rpc_method_handler(
            wrap,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )


class AccessLogServerInterceptor(grpc.aio.ServerInterceptor):
    """统一记录服务端 L9 成功访问日志与 L10/L11 异常日志，异常原样向上抛出"""

    def __init__(self, access_log: bool = True) -> None:
        """注入成功访问日志开关，失败与异常日志不受该开关控制"""
        self._access_log = access_log

    async def intercept_service(
        self, continuation: Any, handler_call_details: grpc.HandlerCallDetails
    ) -> Any:
        """包装一元 handler 统计耗时与最终状态码，集中输出带完整 rpcPath 的访问或异常日志"""
        handler = await continuation(handler_call_details)
        if handler is None or handler.unary_unary is None:
            return handler

        rpc_path: str = handler_call_details.method

        async def wrap(request: Any, context: grpc.aio.ServicerContext) -> Any:
            """执行下游 handler 并按完成状态输出 INFO、WARNING 或 ERROR 日志"""
            started_at: float = time.perf_counter()
            peer: str = _safe_peer(context)
            try:
                response: Any = await handler.unary_unary(request, context)
            except Exception as exc:
                code: grpc.StatusCode = context.code() or grpc.StatusCode.INTERNAL
                if code == grpc.StatusCode.OK:
                    code = grpc.StatusCode.INTERNAL
                details: str = (
                    context.details() or getattr(exc, "details", None) or str(exc)
                )
                duration_ms: int = int((time.perf_counter() - started_at) * 1000)
                _record_server_metrics(rpc_path, code, duration_ms)
                http_status: int = _http_status_from_details(code, details)
                is_unexpected: bool = code in (
                    grpc.StatusCode.INTERNAL,
                    grpc.StatusCode.UNKNOWN,
                ) and not str(details).strip().startswith("[")
                summary: str = (
                    f"{type(exc).__name__}: {str(exc)[:200]}"
                    if is_unexpected
                    else str(details)[:200]
                )
                message: str = (
                    f"[gRPC] server error path={rpc_path} peer={peer} "
                    f"code={code.name} http_status={http_status} "
                    f"duration={duration_ms}ms message={summary}"
                )
                if code in _GRPC_4XX_CODES:
                    Logger.warning(message)
                else:
                    Logger.error(message)
                raise

            duration_ms = int((time.perf_counter() - started_at) * 1000)
            code = context.code()
            if code is None or code == grpc.StatusCode.OK:
                _record_server_metrics(rpc_path, grpc.StatusCode.OK, duration_ms)
                if self._access_log:
                    Logger.info(
                        f"[gRPC] server path={rpc_path} peer={peer} "
                        f"duration={duration_ms}ms code=OK "
                        f"items={_response_items(response)}"
                    )
                return response

            _record_server_metrics(rpc_path, code, duration_ms)
            details = str(context.details() or "")
            http_status = _http_status_from_details(code, details)
            message = (
                f"[gRPC] server error path={rpc_path} peer={peer} "
                f"code={code.name} http_status={http_status} "
                f"duration={duration_ms}ms message={details[:200]}"
            )
            if code in _GRPC_4XX_CODES:
                Logger.warning(message)
            else:
                Logger.error(message)
            return response

        return grpc.unary_unary_rpc_method_handler(
            wrap,
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )


def _record_server_metrics(
    rpc_path: str, code: grpc.StatusCode, duration_ms: int
) -> None:
    """按完整 RPC 路径与小写 gRPC 状态码记录服务端请求计数与耗时，不受访问日志开关影响"""
    grpc_server_requests.labels(rpc_path, code.name.lower()).inc()
    grpc_server_duration.labels(rpc_path).observe(max(0.0, duration_ms / 1000.0))


def _default_access_log() -> bool:
    """从 application.yaml 的 grpc.server.access_log 读取服务端成功访问日志开关"""
    try:
        root_cfg: dict[str, Any] = load_config("grpc") or {}
        cfg: dict[str, Any] = root_cfg.get("server") or {}
        return _as_bool(cfg.get("access_log", True), True)
    except Exception as exc:
        Logger.warning(
            f"{Messages.GRPC_SERVER_ACCESS_LOG_INVALID_PREFIX}{type(exc).__name__}"
        )
        return True


def _resolve_server_max_message_size(value: int | None = None) -> int:
    """解析服务端单次收发消息字节上限，未显式传入时读取 yaml grpc.server.max_message_size"""
    raw: Any = value
    if raw is None:
        root_cfg: dict[str, Any] = load_config("grpc") or {}
        grpc_cfg: dict[str, Any] = (
            root_cfg.get("server") or {} if isinstance(root_cfg, dict) else {}
        )
        raw = (
            grpc_cfg.get("max_message_size", _MAX_MESSAGE_LENGTH)
            if isinstance(grpc_cfg, dict)
            else _MAX_MESSAGE_LENGTH
        )
    try:
        size = int(raw)
    except (TypeError, ValueError):
        size = _MAX_MESSAGE_LENGTH
    return size if size > 0 else _MAX_MESSAGE_LENGTH


def create_grpc_server(
    servicer: SearchInternalServicer | None = None,
    token_util: InternalTokenUtil | None = None,
    *,
    access_log: bool | None = None,
    extra_interceptors: Iterable[grpc.aio.ServerInterceptor] | None = None,
    otel_tracer_provider: Any | None = None,
    ai_servicer: AiInternalServicer | None = None,
    analyze_servicer: AnalyzeInternalServicer | None = None,
    max_message_size: int | None = None,
) -> grpc.aio.Server:
    """创建装配全部已实现 Servicer、OTel（可选测试注入）与鉴权/上下文/访问日志拦截器的 gRPC 服务端"""
    interceptors: list[grpc.aio.ServerInterceptor] = list(extra_interceptors or [])
    if otel_tracer_provider is not None:
        interceptors.insert(
            0, aio_server_interceptor(tracer_provider=otel_tracer_provider)
        )
    interceptors.extend(
        [
            AccessLogServerInterceptor(
                _default_access_log() if access_log is None else access_log
            ),
            ContextVarsServerInterceptor(),
            InternalTokenInterceptor(token_util),
        ]
    )
    server = grpc.aio.server(
        interceptors=tuple(interceptors),
        options=(
            (
                "grpc.max_send_message_length",
                _resolve_server_max_message_size(max_message_size),
            ),
            (
                "grpc.max_receive_message_length",
                _resolve_server_max_message_size(max_message_size),
            ),
        ),
    )
    pb2_grpc.add_SearchInternalServiceServicer_to_server(
        servicer or SearchInternalServicer(), server
    )
    ai_pb_grpc.add_AiInternalServiceServicer_to_server(
        ai_servicer or AiInternalServicer(), server
    )
    analyze_pb_grpc.add_AnalyzeInternalServiceServicer_to_server(
        analyze_servicer or AnalyzeInternalServicer(), server
    )
    return server


async def start_grpc_server(
    port: int,
    servicer: SearchInternalServicer | None = None,
    token_util: InternalTokenUtil | None = None,
    *,
    access_log: bool | None = None,
) -> grpc.aio.Server:
    """启动监听指定内网端口的 gRPC 服务端并返回实例，端口占用时抛出异常由调用方降级"""
    server = create_grpc_server(
        servicer=servicer,
        token_util=token_util,
        access_log=access_log,
    )
    bound_port = server.add_insecure_port(f"0.0.0.0:{port}")
    if bound_port == 0:
        await server.stop(grace=0)
        raise RuntimeError(f"{Messages.GRPC_BIND_FAILED_PREFIX}{port}")
    await server.start()
    Logger.info(f"[gRPC] server started service=fastapi listen=0.0.0.0:{bound_port}")
    return server
