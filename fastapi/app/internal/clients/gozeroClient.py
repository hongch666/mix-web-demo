from functools import lru_cache
from typing import Any, Optional

from app.core.client import call_remote_service


class GozeroClient:
    """GoZero 服务客户端"""

    SERVICE_NAME: str = "gozero"

    async def get_tables(self, table: Optional[str] = None) -> list[dict[str, Any]]:
        """获取 MySQL 表结构信息"""
        params = {"table": table} if table else None
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/sql-tools/internal/tables",
            method="GET",
            params=params,
        )
        return result.get("data", [])

    async def execute_query(
        self, query: str, params: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        """执行只读参数化 SQL 查询"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/sql-tools/internal/query",
            method="POST",
            json={"query": query, "params": params or {}},
        )
        return result.get("data", {})


@lru_cache
def get_gozero_client() -> GozeroClient:
    """获取 GoZero 客户端单例"""
    return GozeroClient()
