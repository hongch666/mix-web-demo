from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from .server import (
        AccessLogServerInterceptor,
        ContextVarsServerInterceptor,
        InternalTokenInterceptor,
        create_grpc_server,
        start_grpc_server,
    )
    from .servicer import (
        AiInternalServicer,
        AnalyzeInternalServicer,
        FastapiTaskInternalServicer,
        SearchInternalServicer,
    )

_SERVER_EXPORTS: frozenset[str] = frozenset(
    {
        "AccessLogServerInterceptor",
        "ContextVarsServerInterceptor",
        "InternalTokenInterceptor",
        "create_grpc_server",
        "start_grpc_server",
    }
)
_SERVICER_EXPORTS: frozenset[str] = frozenset(
    {
        "AiInternalServicer",
        "AnalyzeInternalServicer",
        "FastapiTaskInternalServicer",
        "SearchInternalServicer",
    }
)

__all__: list[str] = [
    "AccessLogServerInterceptor",
    "AiInternalServicer",
    "AnalyzeInternalServicer",
    "ContextVarsServerInterceptor",
    "FastapiTaskInternalServicer",
    "InternalTokenInterceptor",
    "SearchInternalServicer",
    "create_grpc_server",
    "start_grpc_server",
]


def __getattr__(name: str) -> Any:
    """按需延迟加载服务端与 Servicer 符号，避免内部客户端导入 pb 子包时经父包 __init__ 触发业务装配循环导入"""
    if name in _SERVER_EXPORTS:
        from . import (
            server,
        )  # lazy-import: 循环依赖，pb 子包导入不应拉起服务端与 dependencies 装配链

        return getattr(server, name)
    if name in _SERVICER_EXPORTS:
        from . import (
            servicer,
        )  # lazy-import: 循环依赖，pb 子包导入不应拉起业务 Service 与客户端装配链

        return getattr(servicer, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
