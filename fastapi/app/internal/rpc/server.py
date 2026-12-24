from collections.abc import Iterable
from typing import Any

import grpc

from app.core.base import Logger
from app.core.auth import InternalTokenUtil

from . import searchInternalPb2Grpc as pb2_grpc
from .servicer import SearchInternalServicer

_METADATA_TOKEN_KEYS: tuple[str, ...] = ("internal-token", "x-internal-token")


class InternalTokenInterceptor(grpc.aio.ServerInterceptor):
    """gRPC 服务端内部令牌拦截器：统一校验 metadata 中的内部令牌，语义对齐 HTTP X-Internal-Token"""

    def __init__(self, token_util: InternalTokenUtil | None = None) -> None:
        """注入可选的内部令牌工具实例，缺省时使用进程内 InternalTokenUtil 单例"""
        self._token_util = token_util

    async def intercept_service(
        self, continuation: Any, handler_call_details: grpc.HandlerCallDetails
    ) -> Any:
        """在调用进入 Servicer 前校验内部令牌，未通过时以 UNAUTHENTICATED 终止"""
        token = self._extract_token(handler_call_details.invocation_metadata)
        if token is None or not self._is_valid(token):
            handler = await continuation(handler_call_details)
            if handler is None or handler.unary_unary is None:
                return handler

            async def deny(request: Any, context: grpc.aio.ServicerContext) -> Any:
                """拒绝未通过内部令牌校验的 gRPC 请求"""
                await context.abort(
                    grpc.StatusCode.UNAUTHENTICATED, "内部令牌缺失或无效"
                )

            return grpc.unary_unary_rpc_method_handler(
                deny,
                request_deserializer=handler.request_deserializer,
                response_serializer=handler.response_serializer,
            )
        return await continuation(handler_call_details)

    @staticmethod
    def _extract_token(metadata: Iterable[tuple[str, Any]]) -> str | None:
        """从 gRPC metadata 中提取内部令牌并去除 Bearer 前缀"""
        for key, value in metadata:
            if key.lower() in _METADATA_TOKEN_KEYS and value:
                text = str(value).strip()
                if text.startswith("Bearer "):
                    text = text[len("Bearer ") :].strip()
                return text or None
        return None

    def _is_valid(self, token: str) -> bool:
        """调用 InternalTokenUtil 验签并校验有效期，异常按无效令牌处理"""
        try:
            util = self._token_util or InternalTokenUtil()
            self._token_util = util
            util.validate_internal_token(token)
            return True
        except Exception as exc:
            Logger.warning(f"gRPC 内部令牌校验失败: {type(exc).__name__}")
            return False


def create_grpc_server(
    servicer: SearchInternalServicer | None = None,
    token_util: InternalTokenUtil | None = None,
) -> grpc.aio.Server:
    """创建装配好搜索 Servicer 与内部令牌拦截器的 gRPC 异步服务端实例"""
    server = grpc.aio.server(interceptors=(InternalTokenInterceptor(token_util),))
    pb2_grpc.add_SearchInternalServiceServicer_to_server(
        servicer or SearchInternalServicer(), server
    )
    return server


async def start_grpc_server(
    port: int,
    servicer: SearchInternalServicer | None = None,
    token_util: InternalTokenUtil | None = None,
) -> grpc.aio.Server:
    """启动监听指定内网端口的 gRPC 服务端并返回实例，端口占用时抛出异常由调用方降级"""
    server = create_grpc_server(servicer=servicer, token_util=token_util)
    bound_port = server.add_insecure_port(f"0.0.0.0:{port}")
    if bound_port == 0:
        await server.stop(grace=0)
        raise RuntimeError(f"gRPC 端口绑定失败: {port}")
    await server.start()
    Logger.info(f"gRPC 搜索内部服务已启动，监听端口 {bound_port}")
    return server
