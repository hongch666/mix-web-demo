import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.client import pb_to_value
from app.core.errors import BusinessException

from app.internal.clients import nestjsClient as module


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    call = AsyncMock(return_value={"code": 200, "data": {}})
    monkeypatch.setattr(module, "call_remote_service", call)
    return call


@pytest.fixture
def client() -> module.NestjsClient:
    return module.NestjsClient()


# 取接口平均耗时缺少 data 时返回空列表
@pytest.mark.anyio
async def test_get_api_average_speed_defaults_to_empty_list(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.return_value = {"code": 200}

    assert await client.get_api_average_speed() == []
    remote.assert_awaited_once_with(
        service_name="nestjs",
        path="/api-logs/internal/average-speed",
        method="GET",
    )


# 文章浏览分布缺少 data 时返回零值与空文章列表结构
@pytest.mark.anyio
async def test_get_article_view_distribution_returns_default_shape_when_missing(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.return_value = {"code": 200}

    result = await client.get_article_view_distribution(7)

    assert result == {"total_views": 0, "articles": []}
    assert (
        remote.await_args.kwargs["path"] == "/article-logs/internal/view-distribution/7"
    )


# 查询 MongoDB 组装请求体并把空 filter 补为空字典
@pytest.mark.anyio
async def test_query_mongodb_builds_body_and_defaults_filter_to_empty_dict(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.return_value = {"code": 200, "data": [{"_id": "1"}]}

    assert await client.query_mongodb("apiLogs", None, 20) == [{"_id": "1"}]
    remote.assert_awaited_once_with(
        service_name="nestjs",
        path="/mongo-tools/internal/query",
        method="POST",
        json={"collection_name": "apiLogs", "filter": {}, "limit": 20},
    )


# 同步文章日志转发游标与条数，缺少 data 时返回空列表与空游标
@pytest.mark.anyio
async def test_sync_article_logs_forwards_cursor_and_defaults_response(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.return_value = {"code": 200}

    result = await client.sync_article_logs("cursor-1", 500)

    assert result == {"list": [], "nextCursor": None}
    remote.assert_awaited_once_with(
        service_name="nestjs",
        path="/article-logs/internal/sync",
        method="GET",
        params={"cursor": "cursor-1", "limit": 500},
    )


# 上传文件从配置读取重试次数与超时并透传给远程调用
@pytest.mark.anyio
async def test_upload_file_uses_remote_call_config_for_retries_and_timeout(
    monkeypatch: pytest.MonkeyPatch, remote: AsyncMock
) -> None:
    monkeypatch.setattr(
        module,
        "load_config",
        lambda section: {"upload_timeout": 120, "max_retries": 5},
    )
    remote.return_value = {"code": 200, "data": {"url": "https://oss.local/a.png"}}

    result = await module.NestjsClient().upload_file("local/a.png", "remote/a.png")

    assert result == {"code": 200, "data": {"url": "https://oss.local/a.png"}}
    remote.assert_awaited_once_with(
        service_name="nestjs",
        path="/upload/internal",
        method="POST",
        json={"local_file": "local/a.png", "oss_file": "remote/a.png"},
        retries=5,
        timeout=120,
    )


# 上传配置为空时回退默认重试 3 次与超时 300 秒
@pytest.mark.anyio
async def test_upload_file_falls_back_to_default_config(
    monkeypatch: pytest.MonkeyPatch, remote: AsyncMock
) -> None:
    monkeypatch.setattr(module, "load_config", lambda section: {})
    remote.return_value = {"code": 200}

    await module.NestjsClient().upload_file("a", "b")

    assert remote.await_args.kwargs["retries"] == 3
    assert remote.await_args.kwargs["timeout"] == 300


# 取表列表仅在传入表名时携带 params 过滤，否则为 None
@pytest.mark.anyio
async def test_get_tables_passes_filter_only_when_provided(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.return_value = {"code": 200, "data": []}

    assert await client.get_tables("user") == []
    assert remote.await_args.kwargs["params"] == {"table": "user"}

    remote.reset_mock()
    remote.return_value = {"code": 200, "data": [{"name": "t"}]}

    assert await client.get_tables() == [{"name": "t"}]
    assert remote.await_args.kwargs["params"] is None


# 执行 SQL 提交 query 与 params，缺省时补空参数字典
@pytest.mark.anyio
async def test_execute_query_posts_query_and_defaults_params(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.return_value = {"code": 200, "data": {"rows": 1}}

    assert await client.execute_query("SELECT 1", {"a": 1}) == {"rows": 1}
    assert remote.await_args.kwargs["json"] == {
        "query": "SELECT 1",
        "params": {"a": 1},
    }

    remote.reset_mock()
    remote.return_value = {"code": 200, "data": {}}

    assert await client.execute_query("SELECT 2") == {}
    assert remote.await_args.kwargs["json"] == {"query": "SELECT 2", "params": {}}


# 远程调用抛异常时原样向上抛出给调用方
@pytest.mark.anyio
async def test_downstream_failure_propagates_to_caller(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.side_effect = RuntimeError("downstream boom")

    with pytest.raises(RuntimeError, match="downstream boom"):
        await client.get_called_count()


# 列出 MongoDB 集合返回 data 中的集合名列表
@pytest.mark.anyio
async def test_list_mongodb_collections_returns_data(
    remote: AsyncMock, client: module.NestjsClient
) -> None:
    remote.return_value = {"code": 200, "data": ["apiLogs", "articleLogs"]}

    result: Any = await client.list_mongodb_collections()

    assert result == ["apiLogs", "articleLogs"]
    remote.assert_awaited_once_with(
        service_name="nestjs",
        path="/mongo-tools/internal/collections",
        method="GET",
    )


# 工厂函数返回经 lru_cache 缓存的同一 NestjsClient 实例
def test_factory_returns_lru_cached_singleton() -> None:
    module.get_nestjs_client.cache_clear()
    try:
        assert module.get_nestjs_client() is module.get_nestjs_client()
        assert isinstance(module.get_nestjs_client(), module.NestjsClient)
    finally:
        module.get_nestjs_client.cache_clear()


_NESTJS_GRPC_CASES: list[dict[str, Any]] = [
    {
        "method": "get_api_average_speed",
        "args": (),
        "rpc": "/nestjs.log.LogInternalService/GetApiAverageSpeed",
        "idempotent": True,
        "data": [{"avg": 10}],
        "expect": [{"avg": 10}],
    },
    {
        "method": "get_called_count",
        "args": (),
        "rpc": "/nestjs.log.LogInternalService/GetCalledCount",
        "idempotent": True,
        "data": [{"count": 5}],
        "expect": [{"count": 5}],
    },
    {
        "method": "get_article_view_distribution",
        "args": (7,),
        "rpc": "/nestjs.log.LogInternalService/GetArticleViewDistribution",
        "idempotent": True,
        "data": {"total_views": 3, "articles": []},
        "expect": {"total_views": 3, "articles": []},
        "params": {"user_id": 7},
    },
    {
        "method": "get_search_keywords",
        "args": (),
        "rpc": "/nestjs.log.LogInternalService/GetSearchKeywords",
        "idempotent": True,
        "data": [{"kw": "go"}],
        "expect": [{"kw": "go"}],
    },
    {
        "method": "list_mongodb_collections",
        "args": (),
        "rpc": "/nestjs.tool.ToolInternalService/ListMongodbCollections",
        "idempotent": True,
        "data": ["api_logs"],
        "expect": ["api_logs"],
    },
    {
        "method": "query_mongodb",
        "args": ("api_logs", {"status": 500}, 50),
        "rpc": "/nestjs.tool.ToolInternalService/QueryMongodb",
        "idempotent": True,
        "data": [{"id": 1}],
        "expect": [{"id": 1}],
        "body": {"collection_name": "api_logs", "filter": {"status": 500}, "limit": 50},
    },
    {
        "method": "aggregate_mongodb",
        "args": ("api_logs", [{"$limit": 1}], 10),
        "rpc": "/nestjs.tool.ToolInternalService/AggregateMongodb",
        "idempotent": True,
        "data": [{"total": 1}],
        "expect": [{"total": 1}],
        "body": {
            "collection_name": "api_logs",
            "pipeline": [{"$limit": 1}],
            "limit": 10,
        },
    },
    {
        "method": "sync_article_logs",
        "args": ("cur1", 500),
        "rpc": "/nestjs.log.LogInternalService/SyncArticleLogs",
        "idempotent": True,
        "data": {"list": [1], "nextCursor": "n1"},
        "expect": {"list": [1], "nextCursor": "n1"},
        "params": {"cursor": "cur1", "limit": 500},
    },
    {
        "method": "sync_api_logs",
        "args": (),
        "rpc": "/nestjs.log.LogInternalService/SyncApiLogs",
        "idempotent": True,
        "data": {"list": [], "nextCursor": None},
        "expect": {"list": [], "nextCursor": None},
        "params": {"cursor": "", "limit": 1000},
    },
    {
        "method": "sync_log_deletions",
        "args": ("c2", 10),
        "rpc": "/nestjs.log.LogInternalService/SyncLogDeletions",
        "idempotent": True,
        "data": {"list": [], "nextCursor": "c3"},
        "expect": {"list": [], "nextCursor": "c3"},
        "params": {"cursor": "c2", "limit": 10},
    },
    {
        "method": "upload_file",
        "args": ("/tmp/a.txt", "oss/a.txt"),
        "rpc": "/nestjs.file.FileInternalService/UploadFile",
        "idempotent": False,
        "data": "https://oss/a.txt",
        "expect": {"code": 200, "msg": "success", "data": "https://oss/a.txt"},
        "body": {"local_file": "/tmp/a.txt", "oss_file": "oss/a.txt"},
        "timeout": 300.0,
    },
    {
        "method": "get_tables",
        "args": ("t",),
        "rpc": "/nestjs.tool.ToolInternalService/GetSqlTables",
        "idempotent": True,
        "data": [{"name": "t"}],
        "expect": [{"name": "t"}],
        "params": {"table": "t"},
    },
    {
        "method": "execute_query",
        "args": ("SELECT 1", None),
        "rpc": "/nestjs.tool.ToolInternalService/ExecuteSqlQuery",
        "idempotent": True,
        "data": {"rows": [1]},
        "expect": {"rows": [1]},
        "body": {"query": "SELECT 1", "params": {}},
    },
]


def test_nestjs_grpc_cases_cover_all_13_public_methods() -> None:
    """验证映射表恰好覆盖 NestjsClient 全部 13 个公开业务方法"""
    public = {
        name
        for name, member in inspect.getmembers(module.NestjsClient)
        if not name.startswith("_") and inspect.iscoroutinefunction(member)
    }
    table = {case["method"] for case in _NESTJS_GRPC_CASES}
    assert len(public) == 13
    assert public == table


@pytest.mark.anyio
@pytest.mark.parametrize(
    "spec", _NESTJS_GRPC_CASES, ids=[c["method"] for c in _NESTJS_GRPC_CASES]
)
async def test_nestjs_methods_prefer_grpc_and_map_params_and_data(
    spec: dict[str, Any],
) -> None:
    """逐项验证 13 个 NestjsClient 方法的 gRPC 全路径、参数/请求体、幂等标记与返回后处理"""
    grpc_client = SimpleNamespace(
        enabled=True, call=AsyncMock(return_value=spec["data"])
    )
    client = module.NestjsClient(grpc_client=grpc_client)
    result = await getattr(client, spec["method"])(*spec["args"])

    assert result == spec["expect"]
    grpc_client.call.assert_awaited_once()
    call = grpc_client.call.await_args
    assert call.args[0] == "nestjs"
    assert call.args[1] == spec["rpc"]
    _assert_typed_request(call.args[2], spec)
    assert call.kwargs["idempotent"] is spec["idempotent"]
    if "timeout" in spec:
        assert call.kwargs["timeout_seconds"] == spec["timeout"]


@pytest.mark.anyio
async def test_nestjs_upload_file_write_failure_never_falls_back_http(
    remote: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证 upload_file 在 gRPC 失败时直接抛出业务异常且不调用 HTTP 上传"""
    remote.reset_mock()
    grpc_client = SimpleNamespace(
        enabled=True,
        call=AsyncMock(side_effect=BusinessException("upload failed", 502)),
    )
    client = module.NestjsClient(grpc_client=grpc_client)
    with pytest.raises(BusinessException):
        await client.upload_file("/tmp/a", "oss/a")
    remote.assert_not_awaited()


@pytest.mark.anyio
async def test_nestjs_upload_file_pure_http_keeps_full_result(
    remote: AsyncMock,
) -> None:
    """验证未启用 gRPC 时 upload_file 原样返回完整 HTTP 响应 dict"""
    original = {"code": 200, "msg": "ok", "data": "https://oss/u", "extra": 1}
    remote.return_value = original
    client = module.NestjsClient()
    assert await client.upload_file("/tmp/a", "oss/a") == original


@pytest.mark.anyio
async def test_nestjs_grpc_none_data_uses_http_default_values() -> None:
    """验证 gRPC 返回 null data 时列表与字典默认值口径与 HTTP 分支一致"""
    grpc_client = SimpleNamespace(enabled=True, call=AsyncMock(return_value=None))
    client = module.NestjsClient(grpc_client=grpc_client)
    assert await client.get_search_keywords() == []
    assert await client.get_article_view_distribution(1) == {
        "total_views": 0,
        "articles": [],
    }
    assert await client.sync_article_logs() == {"list": [], "nextCursor": None}


def _assert_subset(actual: Any, expected: Any) -> None:
    """递归断言实际字典或列表包含期望值子集，忽略强类型消息额外的默认值字段"""
    if isinstance(expected, dict):
        assert isinstance(actual, dict)
        for key, val in expected.items():
            assert key in actual
            _assert_subset(actual[key], val)
    elif isinstance(expected, list):
        assert isinstance(actual, list)
        assert len(actual) == len(expected)
        for actual_item, expected_item in zip(actual, expected, strict=True):
            _assert_subset(actual_item, expected_item)
    else:
        assert actual == expected


def _assert_typed_request(req: Any, spec: dict[str, Any]) -> None:
    """按 protobuf 描述符校验强类型请求的顶层参数与 body 子消息字段"""
    converted = pb_to_value(req)
    fields: dict[str, Any] = {f.name: f for f in req.DESCRIPTOR.fields}
    fields.update({f.json_name: f for f in req.DESCRIPTOR.fields})
    for key, val in spec.get("params", {}).items():
        f = fields[key]
        expected = str(val) if f.type == f.TYPE_STRING else val
        _assert_subset(converted[f.json_name], expected)
    if "body" in spec:
        body_field = req.DESCRIPTOR.fields_by_name.get("body")
        assert body_field is not None
        assert req.HasField("body")
        _assert_subset(converted[body_field.json_name], spec["body"])


@pytest.mark.anyio
@pytest.mark.parametrize(
    "method_name", ["sync_article_logs", "sync_api_logs", "sync_log_deletions"]
)
@pytest.mark.parametrize("remote_timeout", [45, None])
async def test_sync_log_methods_grpc_use_remote_call_http_timeout(
    monkeypatch: pytest.MonkeyPatch,
    method_name: str,
    remote_timeout: int | None,
) -> None:
    """验证日志批量游标同步三个 gRPC 方法显式传入与 HTTP 兜底一致的 remote_call.timeout 秒数"""
    cfg: dict[str, Any] = {} if remote_timeout is None else {"timeout": remote_timeout}
    monkeypatch.setattr(
        module,
        "load_config",
        lambda section=None: cfg if section == "remote_call" else {},
    )
    grpc_client = SimpleNamespace(
        enabled=True, call=AsyncMock(return_value={"list": []})
    )
    client = module.NestjsClient(grpc_client=grpc_client)
    result = await getattr(client, method_name)("cursor-1", 500)
    assert result == {"list": []}
    expected = float(remote_timeout if remote_timeout is not None else 30.0)
    assert grpc_client.call.await_args.kwargs["timeout_seconds"] == expected
