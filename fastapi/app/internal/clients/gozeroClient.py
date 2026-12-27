from functools import lru_cache, partial
from typing import Any, Optional

from app.core.client import (
    GrpcInternalClient,
    build_request,
    call_remote_service,
    get_grpc_internal_client,
)
from app.internal.rpc.gozero import sqltoolsPb2 as gozero_sqltools_pb


class GozeroClient:
    """GoZero 服务客户端，支持 gRPC 优先调用与只读接口 HTTP 回退"""

    SERVICE_NAME: str = "gozero"

    def __init__(self, grpc_client: GrpcInternalClient | None = None) -> None:
        """注入可选的 gRPC 内部客户端底座，未注入或关闭开关时保持原纯 HTTP 调用行为"""
        self._grpc_client: Optional[GrpcInternalClient] = grpc_client

    async def get_tables(self, table: Optional[str] = None) -> list[dict[str, Any]]:
        """获取 MySQL 表结构信息"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/gozero.sqltools.SqlToolsInternalService/GetTables",
                build_request(
                    gozero_sqltools_pb.GetTablesRequest,
                    {"table": table} if table else None,
                ),
                idempotent=True,
                fallback_http=partial(self._get_tables_http, table),
                fallback_path="GET /sql-tools/internal/tables",
            )
        else:
            data = await self._get_tables_http(table)
        return data if data is not None else []

    async def execute_query(
        self, query: str, params: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        """执行只读参数化 SQL 查询（服务端只读白名单校验，瞬时故障允许回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/gozero.sqltools.SqlToolsInternalService/ExecuteQuery",
                build_request(
                    gozero_sqltools_pb.ExecuteQueryRequest,
                    body={"query": query, "params": params or {}},
                ),
                idempotent=True,
                fallback_http=partial(self._execute_query_http, query, params),
                fallback_path="POST /sql-tools/internal/query",
            )
        else:
            data = await self._execute_query_http(query, params)
        return data if isinstance(data, dict) else {}

    async def _get_tables_http(self, table: Optional[str]) -> Any:
        """通过原 HTTP 接口获取 MySQL 表列表并返回 data 字段"""
        params = {"table": table} if table else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/sql-tools/internal/tables",
            method="GET",
            params=params,
        )
        return result.get("data", [])

    async def _execute_query_http(
        self, query: str, params: Optional[dict[str, Any]]
    ) -> Any:
        """通过原 HTTP 接口执行只读 SQL 查询并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/sql-tools/internal/query",
            method="POST",
            json={"query": query, "params": params or {}},
        )
        return result.get("data", {})


@lru_cache
def get_gozero_client() -> GozeroClient:
    """获取装配了 gRPC 客户端底座的 GoZero 客户端单例"""
    return GozeroClient(grpc_client=get_grpc_internal_client())
