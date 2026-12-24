import inspect
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.client import pb_to_value
from app.internal.clients import gozeroClient as module


@pytest.fixture
def remote(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    call = AsyncMock(return_value={"code": 200, "data": {}})
    monkeypatch.setattr(module, "call_remote_service", call)
    return call


@pytest.fixture
def client() -> module.GozeroClient:
    return module.GozeroClient()


# GozeroClient 的 SERVICE_NAME 常量固定为 gozero
def test_service_name_is_gozero(client: module.GozeroClient) -> None:
    assert client.SERVICE_NAME == "gozero"


# 取表列表仅在传入表名时携带 params 过滤，否则为 None
@pytest.mark.anyio
async def test_get_tables_passes_filter_only_when_provided(
    remote: AsyncMock, client: module.GozeroClient
) -> None:
    remote.return_value = {"code": 200, "data": [{"name": "user"}]}

    assert await client.get_tables("user") == [{"name": "user"}]
    remote.assert_awaited_once_with(
        service_name="gozero",
        path="/sql-tools/internal/tables",
        method="GET",
        params={"table": "user"},
    )

    remote.reset_mock()
    remote.return_value = {"code": 200, "data": []}

    assert await client.get_tables() == []
    assert remote.await_args.kwargs["params"] is None


# 执行 SQL 用 POST 提交 query 并在缺省时补空 params
@pytest.mark.anyio
async def test_execute_query_posts_query_and_defaults_params(
    remote: AsyncMock, client: module.GozeroClient
) -> None:
    remote.return_value = {"code": 200, "data": {"rows": 1}}

    assert await client.execute_query("SELECT 1") == {"rows": 1}
    remote.assert_awaited_once_with(
        service_name="gozero",
        path="/sql-tools/internal/query",
        method="POST",
        json={"query": "SELECT 1", "params": {}},
    )


# 执行 SQL 显式传入 params 时原样转发到请求体
@pytest.mark.anyio
async def test_execute_query_forwards_explicit_params(
    remote: AsyncMock, client: module.GozeroClient
) -> None:
    remote.return_value = {"code": 200, "data": {"rows": 0}}

    assert await client.execute_query("SELECT :id", {"id": 7}) == {"rows": 0}
    assert remote.await_args.kwargs["json"] == {
        "query": "SELECT :id",
        "params": {"id": 7},
    }


# 远程调用抛异常时原样向上抛出给调用方
@pytest.mark.anyio
async def test_downstream_failure_propagates_to_caller(
    remote: AsyncMock, client: module.GozeroClient
) -> None:
    remote.side_effect = RuntimeError("downstream boom")

    with pytest.raises(RuntimeError, match="downstream boom"):
        await client.get_tables()


# 工厂函数返回经 lru_cache 缓存的同一 GozeroClient 实例
def test_factory_returns_lru_cached_singleton() -> None:
    module.get_gozero_client.cache_clear()
    try:
        assert module.get_gozero_client() is module.get_gozero_client()
        assert isinstance(module.get_gozero_client(), module.GozeroClient)
    finally:
        module.get_gozero_client.cache_clear()


_GOZERO_GRPC_CASES: list[dict[str, Any]] = [
    {
        "method": "get_tables",
        "args": ("user",),
        "rpc": "/gozero.sqltools.SqlToolsInternalService/GetTables",
        "body": {"table": "user"},
        "data": [{"name": "user"}],
        "expect": [{"name": "user"}],
    },
    {
        "method": "get_tables",
        "args": (),
        "rpc": "/gozero.sqltools.SqlToolsInternalService/GetTables",
        "body": {},
        "data": None,
        "expect": [],
    },
    {
        "method": "execute_query",
        "args": ("SELECT 1", None),
        "rpc": "/gozero.sqltools.SqlToolsInternalService/ExecuteQuery",
        "body": {"query": "SELECT 1", "params": {}},
        "data": {"rows": []},
        "expect": {"rows": []},
    },
    {
        "method": "execute_query",
        "args": ("SELECT :a", {"a": 3}),
        "rpc": "/gozero.sqltools.SqlToolsInternalService/ExecuteQuery",
        "body": {"query": "SELECT :a", "params": {"a": "3"}},
        "data": {"rows": [{"a": 3}]},
        "expect": {"rows": [{"a": 3}]},
    },
]


def test_gozero_grpc_cases_cover_all_2_public_methods() -> None:
    """验证 GozeroClient 2 个公开业务方法全部纳入 gRPC 映射测试"""
    public = {
        name
        for name, member in inspect.getmembers(module.GozeroClient)
        if not name.startswith("_") and inspect.iscoroutinefunction(member)
    }
    assert public == {"get_tables", "execute_query"}


@pytest.mark.anyio
@pytest.mark.parametrize(
    "spec",
    _GOZERO_GRPC_CASES,
    ids=[f"{i}-{c['method']}" for i, c in enumerate(_GOZERO_GRPC_CASES)],
)
async def test_gozero_methods_prefer_grpc_and_map_params_and_data(
    spec: dict[str, Any],
) -> None:
    """验证 GozeroClient get_tables 与 execute_query 的 gRPC 请求与响应映射"""
    grpc_client = SimpleNamespace(
        enabled=True, call=AsyncMock(return_value=spec["data"])
    )
    client = module.GozeroClient(grpc_client=grpc_client)
    result = await getattr(client, spec["method"])(*spec["args"])

    assert result == spec["expect"]
    call = grpc_client.call.await_args
    assert call.args[0] == "gozero"
    assert call.args[1] == spec["rpc"]
    _assert_typed_request(call.args[2], spec)
    assert call.kwargs["idempotent"] is True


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
