from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from tests.internal.api.router_test_support import RouterAuth, router_client

from app.dependencies import DbSession, McpAdminServiceDep
from app.internal.api.mcpAdmin import router
from app.internal.schemas import McpConfigItem, McpConfigPage, McpTestResult

_DB = "unit-test-db-session"


def _mcp_item(**overrides: Any) -> McpConfigItem:
    """构造满足响应模型的 MCP 档案项"""
    fields: dict[str, Any] = {
        "id": 5,
        "server_name": "fs-tools",
        "transport_type": "stdio",
        "command": "npx",
        "args": ["-y", "server-filesystem"],
        "url": None,
        "env": None,
        "headers": None,
        "description": "文件系统工具",
        "enabled": 1,
        "updated_at": datetime(2026, 12, 24, 12, 0, 0),
    }
    fields.update(overrides)
    return McpConfigItem(**fields)


def _input_body(**overrides: Any) -> dict[str, Any]:
    """构造合法的 MCP 档案写入请求体"""
    body: dict[str, Any] = {
        "server_name": "fs-tools",
        "transport_type": "stdio",
        "command": "npx",
        "args": ["-y", "server-filesystem"],
        "description": "文件系统工具",
    }
    body.update(overrides)
    return body


def _recording_mock(calls: list[tuple[Any, ...]], result: Any) -> AsyncMock:
    """构造记录位置实参的 AsyncMock，闭包不被依赖默认值的深拷贝隔离"""

    async def _impl(*args: Any) -> Any:
        calls.append(args)
        return result

    return AsyncMock(side_effect=_impl)


def _fake_service(calls: dict[str, list[tuple[Any, ...]]]) -> SimpleNamespace:
    """构造按方法名记录调用的 MCP 管理服务假对象"""
    for name in ("list", "write", "toggle", "remove", "test"):
        calls[name] = []
    return SimpleNamespace(
        list=_recording_mock(calls["list"], None),
        write=_recording_mock(calls["write"], None),
        toggle=_recording_mock(calls["toggle"], None),
        remove=_recording_mock(calls["remove"], None),
        test=_recording_mock(calls["test"], None),
    )


def _assert_no_service_calls(
    calls: dict[str, list[tuple[Any, ...]]],
) -> None:
    """断言所有 MCP 服务方法均未被调用"""
    assert all(not method_calls for method_calls in calls.values())


def test_list_servers_strips_keyword_and_returns_page(
    router_auth: RouterAuth,
) -> None:
    """查询档案时去除关键词首尾空白并返回分页列表"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.list = _recording_mock(
        calls["list"], McpConfigPage(items=[_mcp_item()], total=1)
    )

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.get(
            "/mcp-servers",
            params={"keyword": "  fs  "},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["total"] == 1
    assert body["data"]["list"][0]["server_name"] == "fs-tools"
    assert calls["list"] == [(_DB, "fs")]


def test_create_server_passes_request_to_service_write(
    router_auth: RouterAuth,
) -> None:
    """新增档案时不传 server_id 调用服务 write"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.write = _recording_mock(calls["write"], _mcp_item())

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/mcp-servers",
            json=_input_body(),
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"]["id"] == 5
    assert len(calls["write"]) == 1
    call_args = calls["write"][0]
    assert len(call_args) == 2
    assert call_args[0] == _DB
    assert call_args[1].server_name == "fs-tools"


def test_update_server_passes_server_id_to_service_write(
    router_auth: RouterAuth,
) -> None:
    """修改档案时把路径 server_id 作为第三参数传给服务 write"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.write = _recording_mock(
        calls["write"], _mcp_item(description="更新后的说明")
    )

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.put(
            "/mcp-servers/5",
            json=_input_body(description="更新后的说明"),
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"]["description"] == "更新后的说明"
    assert len(calls["write"]) == 1
    args = calls["write"][0]
    assert args[0] == _DB
    assert args[1].description == "更新后的说明"
    assert args[2] == 5


def test_toggle_server_passes_enabled_flag(
    router_auth: RouterAuth,
) -> None:
    """启停档案时把 server_id 与 enabled 传给服务 toggle"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.toggle = _recording_mock(calls["toggle"], _mcp_item(enabled=0))

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.patch(
            "/mcp-servers/enabled/5",
            json={"enabled": 0},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"]["enabled"] == 0
    assert calls["toggle"] == [(_DB, 5, 0)]


def test_remove_server_returns_empty_success(
    router_auth: RouterAuth,
) -> None:
    """删除档案成功后返回空 data 并调用服务 remove"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.delete("/mcp-servers/5", headers=router_auth.user_headers(1))

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] is None
    assert calls["remove"] == [(_DB, 5)]


def test_test_server_returns_connectivity_result(
    router_auth: RouterAuth,
) -> None:
    """测试档案接口返回工具数量与名称列表"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.test = _recording_mock(
        calls["test"],
        McpTestResult(
            success=True,
            tool_count=2,
            tool_names=["read_file", "write_file"],
            message="连接成功",
        ),
    )

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/mcp-servers/test/5", headers=router_auth.user_headers(1)
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["success"] is True
    assert body["data"]["tool_count"] == 2
    assert body["data"]["tool_names"] == ["read_file", "write_file"]
    assert calls["test"] == [(_DB, 5)]


def test_mcp_routes_without_login_return_401(
    router_auth: RouterAuth,
) -> None:
    """未登录访问 MCP 管理接口返回 401 且不调用服务"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.get("/mcp-servers")

    assert response.status_code == 401
    assert response.json()["code"] == 401
    _assert_no_service_calls(calls)


def test_mcp_routes_non_admin_returns_403(
    router_auth: RouterAuth,
) -> None:
    """非管理员访问 MCP 管理接口返回 403 且不调用服务"""
    router_auth.set_admin(is_admin=False)
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/mcp-servers",
            json=_input_body(),
            headers=router_auth.user_headers(2),
        )

    assert response.status_code == 403
    assert response.json()["code"] == 403
    _assert_no_service_calls(calls)


@pytest.mark.parametrize(
    "method,path,json_body,params",
    [
        ("GET", "/mcp-servers", None, {"keyword": "k" * 65}),
        (
            "POST",
            "/mcp-servers",
            {"server_name": "bad name!", "transport_type": "stdio"},
            None,
        ),
        (
            "POST",
            "/mcp-servers",
            {"server_name": "ok-name", "transport_type": "http"},
            None,
        ),
        ("PUT", "/mcp-servers/0", _input_body(), None),
        ("PATCH", "/mcp-servers/enabled/5", {"enabled": 9}, None),
        ("DELETE", "/mcp-servers/-2", None, None),
        ("POST", "/mcp-servers/test/0", None, None),
    ],
)
def test_mcp_routes_reject_invalid_params(
    router_auth: RouterAuth,
    method: str,
    path: str,
    json_body: dict[str, Any] | None,
    params: dict[str, Any] | None,
) -> None:
    """MCP 接口的路径、查询或请求体参数非法时返回 400 且不进入服务"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, McpAdminServiceDep: service}
    ) as client:
        response = client.request(
            method,
            path,
            json=json_body,
            params=params,
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    _assert_no_service_calls(calls)
