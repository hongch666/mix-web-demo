from functools import lru_cache, partial
from typing import Any, Optional

from google.protobuf.message import Message

from app.core.client import (
    GrpcInternalClient,
    build_request,
    call_remote_service,
    get_grpc_internal_client,
)
from app.core.config import load_config
from app.core.constants import HttpCode
from app.internal.rpc.nestjs import (
    filePb2 as nestjs_file_pb,
    logPb2 as nestjs_log_pb,
    toolPb2 as nestjs_tool_pb,
)


def _batch_sync_timeout_seconds() -> float:
    """读取 remote_call.timeout（HTTP 兜底未显式传 timeout 时的实际取值，默认 30 秒）作为批量同步 RPC 超时"""
    config: dict[str, Any] = load_config("remote_call") or {}
    return float(config.get("timeout", 30.0))


class NestjsClient:
    """NestJS 服务客户端，支持 gRPC 优先调用与只读接口 HTTP 回退"""

    SERVICE_NAME: str = "nestjs"

    def __init__(self, grpc_client: GrpcInternalClient | None = None) -> None:
        """注入可选的 gRPC 内部客户端底座，未注入或关闭开关时保持原纯 HTTP 调用行为"""
        self._grpc_client: Optional[GrpcInternalClient] = grpc_client

    async def get_api_average_speed(self) -> Any:
        """远程调用 NestJS 获取所有接口的平均响应速度"""
        return await self._call_list_rpc(
            "/nestjs.log.LogInternalService/GetApiAverageSpeed",
            nestjs_log_pb.GetApiAverageSpeedRequest,
            self._get_api_average_speed_http,
            "GET /api-logs/internal/average-speed",
        )

    async def get_called_count(self) -> Any:
        """远程调用 NestJS 获取接口调用次数"""
        return await self._call_list_rpc(
            "/nestjs.log.LogInternalService/GetCalledCount",
            nestjs_log_pb.GetCalledCountRequest,
            self._get_called_count_http,
            "GET /api-logs/internal/called-count",
        )

    async def get_article_view_distribution(self, user_id: int) -> Any:
        """远程调用 NestJS 获取用户文章浏览分布"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/nestjs.log.LogInternalService/GetArticleViewDistribution",
                build_request(
                    nestjs_log_pb.GetArticleViewDistributionRequest,
                    {"user_id": user_id, "userId": user_id},
                ),
                idempotent=True,
                fallback_http=partial(
                    self._get_article_view_distribution_http, user_id
                ),
                fallback_path=(
                    f"GET /article-logs/internal/view-distribution/{user_id}"
                ),
            )
        else:
            data = await self._get_article_view_distribution_http(user_id)
        return data if isinstance(data, dict) else {"total_views": 0, "articles": []}

    async def get_search_keywords(self) -> list[dict[str, Any]]:
        """远程调用 NestJS 获取搜索关键词及搜索次数，按次数降序返回"""
        return await self._call_list_rpc(
            "/nestjs.log.LogInternalService/GetSearchKeywords",
            nestjs_log_pb.GetSearchKeywordsRequest,
            self._get_search_keywords_http,
            "GET /article-logs/internal/search-keywords",
        )

    async def list_mongodb_collections(self) -> Any:
        """远程调用 NestJS 列出日志集合"""
        return await self._call_list_rpc(
            "/nestjs.tool.ToolInternalService/ListMongodbCollections",
            nestjs_tool_pb.ListMongodbCollectionsRequest,
            self._list_mongodb_collections_http,
            "GET /mongo-tools/internal/collections",
        )

    async def query_mongodb(
        self, collection_name: str, filter_dict: Optional[dict[str, Any]], limit: int
    ) -> Any:
        """远程调用 NestJS 查询日志集合（只读白名单查询，瞬时故障允许回退 HTTP）"""
        body = {
            "collection_name": collection_name,
            "filter": filter_dict or {},
            "limit": limit,
        }
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/nestjs.tool.ToolInternalService/QueryMongodb",
                build_request(nestjs_tool_pb.QueryMongodbRequest, body=body),
                idempotent=True,
                fallback_http=partial(
                    self._query_mongodb_http, collection_name, filter_dict, limit
                ),
                fallback_path="POST /mongo-tools/internal/query",
            )
        else:
            data = await self._query_mongodb_http(collection_name, filter_dict, limit)
        return data if data is not None else []

    async def aggregate_mongodb(
        self,
        collection_name: str,
        pipeline: list[dict[str, Any]],
        limit: int,
    ) -> Any:
        """远程调用 NestJS 执行受限聚合查询（只读聚合，瞬时故障允许回退 HTTP）"""
        body = {
            "collection_name": collection_name,
            "pipeline": pipeline,
            "limit": limit,
        }
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/nestjs.tool.ToolInternalService/AggregateMongodb",
                build_request(nestjs_tool_pb.AggregateMongodbRequest, body=body),
                idempotent=True,
                fallback_http=partial(
                    self._aggregate_mongodb_http, collection_name, pipeline, limit
                ),
                fallback_path="POST /mongo-tools/internal/aggregate",
            )
        else:
            data = await self._aggregate_mongodb_http(collection_name, pipeline, limit)
        return data if data is not None else []

    async def sync_article_logs(
        self, cursor: str = "", limit: int = 1000
    ) -> dict[str, Any]:
        """通过 NestJS 内部接口按 MongoDB ID 游标同步文章日志"""
        return await self._call_sync_rpc(
            "/nestjs.log.LogInternalService/SyncArticleLogs",
            nestjs_log_pb.SyncArticleLogsRequest,
            cursor,
            limit,
            partial(self._sync_article_logs_http, cursor, limit),
            "GET /article-logs/internal/sync",
        )

    async def sync_api_logs(
        self, cursor: str = "", limit: int = 1000
    ) -> dict[str, Any]:
        """通过 NestJS 内部接口按 MongoDB ID 游标同步 API 日志"""
        return await self._call_sync_rpc(
            "/nestjs.log.LogInternalService/SyncApiLogs",
            nestjs_log_pb.SyncApiLogsRequest,
            cursor,
            limit,
            partial(self._sync_api_logs_http, cursor, limit),
            "GET /api-logs/internal/sync",
        )

    async def sync_log_deletions(
        self, cursor: str = "", limit: int = 1000
    ) -> dict[str, Any]:
        """通过 NestJS 内部接口按 MongoDB ID 游标同步日志删除墓碑"""
        return await self._call_sync_rpc(
            "/nestjs.log.LogInternalService/SyncLogDeletions",
            nestjs_log_pb.SyncLogDeletionsRequest,
            cursor,
            limit,
            partial(self._sync_log_deletions_http, cursor, limit),
            "GET /log-deletions/internal/sync",
        )

    async def upload_file(self, file_path: str, oss_path: str) -> dict[str, Any]:
        """远程调用 NestJS 上传文件到 OSS（非幂等写接口，超时沿用 upload_timeout，绝不回退 HTTP）"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            remote_call_config: dict[str, Any] = load_config("remote_call")
            upload_timeout: int = int(remote_call_config.get("upload_timeout", 300))
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/nestjs.file.FileInternalService/UploadFile",
                build_request(
                    nestjs_file_pb.UploadFileRequest,
                    body={"local_file": file_path, "oss_file": oss_path},
                ),
                idempotent=False,
                timeout_seconds=float(upload_timeout),
            )
            return {"code": HttpCode.OK, "msg": "success", "data": data}
        return await self._upload_file_http(file_path, oss_path)

    async def get_tables(self, table: Optional[str] = None) -> Any:
        """获取 MySQL 表结构信息"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                "/nestjs.tool.ToolInternalService/GetSqlTables",
                build_request(
                    nestjs_tool_pb.GetSqlTablesRequest,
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
                "/nestjs.tool.ToolInternalService/ExecuteSqlQuery",
                build_request(
                    nestjs_tool_pb.ExecuteSqlQueryRequest,
                    body={"query": query, "params": params or {}},
                ),
                idempotent=True,
                fallback_http=partial(self._execute_query_http, query, params),
                fallback_path="POST /sql-tools/internal/query",
            )
        else:
            data = await self._execute_query_http(query, params)
        return data if isinstance(data, dict) else {}

    async def _call_list_rpc(
        self,
        full_method: str,
        req_cls: type[Message],
        http_loader: Any,
        fallback_path: str,
    ) -> Any:
        """复用无参列表返回 RPC 的 gRPC 优先分支与 HTTP 兜底"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                full_method,
                req_cls(),
                idempotent=True,
                fallback_http=http_loader,
                fallback_path=fallback_path,
            )
        else:
            data = await http_loader()
        return data if data is not None else []

    async def _call_sync_rpc(
        self,
        full_method: str,
        req_cls: type[Message],
        cursor: str,
        limit: int,
        http_loader: Any,
        fallback_path: str,
    ) -> dict[str, Any]:
        """复用游标同步日志类 RPC 的 gRPC 优先分支与 HTTP 兜底"""
        if self._grpc_client is not None and self._grpc_client.enabled:
            data = await self._grpc_client.call(
                self.SERVICE_NAME,
                full_method,
                build_request(req_cls, {"cursor": cursor, "limit": limit}),
                idempotent=True,
                timeout_seconds=_batch_sync_timeout_seconds(),
                fallback_http=http_loader,
                fallback_path=fallback_path,
            )
        else:
            data = await http_loader()
        return data if isinstance(data, dict) else {"list": [], "nextCursor": None}

    async def _get_api_average_speed_http(self) -> Any:
        """通过原 HTTP 接口获取接口平均速度并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/api-logs/internal/average-speed",
            method="GET",
        )
        return result.get("data", [])

    async def _get_called_count_http(self) -> Any:
        """通过原 HTTP 接口获取接口调用次数并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/api-logs/internal/called-count",
            method="GET",
        )
        return result.get("data", [])

    async def _get_article_view_distribution_http(self, user_id: int) -> Any:
        """通过原 HTTP 接口获取用户浏览分布并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path=f"/article-logs/internal/view-distribution/{user_id}",
            method="GET",
        )
        return result.get("data", {"total_views": 0, "articles": []})

    async def _get_search_keywords_http(self) -> Any:
        """通过原 HTTP 接口获取搜索关键词并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/article-logs/internal/search-keywords",
            method="GET",
        )
        return result.get("data", [])

    async def _list_mongodb_collections_http(self) -> Any:
        """通过原 HTTP 接口获取 Mongo 集合列表并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/mongo-tools/internal/collections",
            method="GET",
        )
        return result.get("data", [])

    async def _query_mongodb_http(
        self, collection_name: str, filter_dict: Optional[dict[str, Any]], limit: int
    ) -> Any:
        """通过原 HTTP 接口查询 Mongo 集合数据并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/mongo-tools/internal/query",
            method="POST",
            json={
                "collection_name": collection_name,
                "filter": filter_dict or {},
                "limit": limit,
            },
        )
        return result.get("data", [])

    async def _aggregate_mongodb_http(
        self, collection_name: str, pipeline: list[dict[str, Any]], limit: int
    ) -> Any:
        """通过原 HTTP 接口聚合查询 Mongo 数据并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/mongo-tools/internal/aggregate",
            method="POST",
            json={
                "collection_name": collection_name,
                "pipeline": pipeline,
                "limit": limit,
            },
        )
        return result.get("data", [])

    async def _sync_article_logs_http(self, cursor: str, limit: int) -> Any:
        """通过原 HTTP 接口同步文章日志并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/article-logs/internal/sync",
            method="GET",
            params={"cursor": cursor, "limit": limit},
        )
        return result.get("data", {"list": [], "nextCursor": None})

    async def _sync_api_logs_http(self, cursor: str, limit: int) -> Any:
        """通过原 HTTP 接口同步 API 日志并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/api-logs/internal/sync",
            method="GET",
            params={"cursor": cursor, "limit": limit},
        )
        return result.get("data", {"list": [], "nextCursor": None})

    async def _sync_log_deletions_http(self, cursor: str, limit: int) -> Any:
        """通过原 HTTP 接口同步日志删除墓碑并返回 data 字段"""
        result: dict[str, Any] = await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/log-deletions/internal/sync",
            method="GET",
            params={"cursor": cursor, "limit": limit},
        )
        return result.get("data", {"list": [], "nextCursor": None})

    async def _upload_file_http(self, file_path: str, oss_path: str) -> dict[str, Any]:
        """通过原 HTTP 接口上传文件并返回完整响应结构"""
        remote_call_config: dict[str, Any] = load_config("remote_call")
        upload_timeout: int = int(remote_call_config.get("upload_timeout", 300))
        max_retries: int = int(remote_call_config.get("max_retries", 3))
        return await call_remote_service(
            service_name=self.SERVICE_NAME,
            path="/upload/internal",
            method="POST",
            json={
                "local_file": file_path,
                "oss_file": oss_path,
            },
            retries=max_retries,
            timeout=upload_timeout,
        )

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
def get_nestjs_client() -> NestjsClient:
    """获取装配了 gRPC 客户端底座的 NestJS 客户端单例"""
    return NestjsClient(grpc_client=get_grpc_internal_client())
