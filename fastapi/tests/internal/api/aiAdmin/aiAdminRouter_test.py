from datetime import datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from tests.internal.api.router_test_support import RouterAuth, router_client

from app.dependencies import AiServiceRegistryDep, AiUserAdminServiceDep, DbSession
from app.internal.api.aiAdmin import router
from app.internal.schemas import AiUserConfigData, AiUserItem, AiUserPage

_DB = "unit-test-db-session"
_NOW = datetime(2026, 12, 24, 12, 0, 0)


def _config_data(**overrides: Any) -> AiUserConfigData:
    """构造满足响应模型的 AI 模型配置快照"""
    fields: dict[str, Any] = {
        "id": 11,
        "service_key": "gpt_main",
        "user_id": 7,
        "closeai_model_id": "gpt-4o",
        "enabled": 1,
        "sort_order": 1,
        "remark": "默认配置",
        "created_at": _NOW,
        "updated_at": _NOW,
    }
    fields.update(overrides)
    return AiUserConfigData(**fields)


def _user_item(**overrides: Any) -> AiUserItem:
    """构造满足响应模型的 AI 用户列表项"""
    fields: dict[str, Any] = {
        "user_id": 7,
        "name": "AI 小助手",
        "configured": True,
        "config_id": 11,
        "service_key": "gpt_main",
    }
    fields.update(overrides)
    return AiUserItem(**fields)


def _recording_mock(calls: list[tuple[Any, ...]], result: Any) -> AsyncMock:
    """构造记录位置实参的 AsyncMock，闭包不被依赖默认值的深拷贝隔离"""

    async def _impl(*args: Any) -> Any:
        calls.append(args)
        return result

    return AsyncMock(side_effect=_impl)


def _fake_service(calls: dict[str, list[tuple[Any, ...]]]) -> SimpleNamespace:
    """构造按方法名记录调用的 AI 用户管理服务假对象"""
    for name in (
        "list_users",
        "create",
        "update",
        "toggle",
        "move",
        "create_config",
        "rebind",
        "remove",
    ):
        calls[name] = []
    return SimpleNamespace(
        list_users=_recording_mock(calls["list_users"], None),
        create=_recording_mock(calls["create"], None),
        update=_recording_mock(calls["update"], None),
        toggle=_recording_mock(calls["toggle"], None),
        move=_recording_mock(calls["move"], None),
        create_config=_recording_mock(calls["create_config"], None),
        rebind=_recording_mock(calls["rebind"], None),
        remove=_recording_mock(calls["remove"], None),
    )


def test_list_ai_users_with_filters_passes_stripped_and_typed_params(
    router_auth: RouterAuth,
) -> None:
    """带筛选条件的列表查询去除关键词空白并把启用状态转为整数"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    page = AiUserPage(total=1, items=[_user_item()])
    service.list_users = _recording_mock(calls["list_users"], page)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.get(
            "/ai-users",
            params={
                "keyword": "  bot  ",
                "enabled": "1",
                "configured": "true",
                "page": 2,
                "size": 30,
            },
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["total"] == 1
    assert body["data"]["list"][0]["user_id"] == 7
    assert calls["list_users"] == [(_DB, "bot", 1, True, 2, 30)]


def test_list_ai_users_default_filters_pass_none_enabled(
    router_auth: RouterAuth,
) -> None:
    """未传启用状态筛选时向服务传递 None"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.list_users = _recording_mock(
        calls["list_users"], AiUserPage(total=0, items=[])
    )

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.get("/ai-users", headers=router_auth.user_headers(1))

    assert response.status_code == 200
    assert response.json()["data"]["total"] == 0
    assert calls["list_users"] == [(_DB, "", None, None, 1, 20)]


@pytest.mark.parametrize(
    "params",
    [
        {"keyword": "x" * 65},
        {"page": 0},
        {"size": 0},
        {"size": 501},
        {"enabled": "2"},
    ],
)
def test_list_ai_users_rejects_invalid_query_params(
    router_auth: RouterAuth, params: dict[str, Any]
) -> None:
    """列表查询参数违反长度、范围或枚举约束时返回 400"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.get(
            "/ai-users",
            params=params,
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    assert all(not method_calls for method_calls in calls.values())


def test_list_ai_users_without_login_returns_401(
    router_auth: RouterAuth,
) -> None:
    """缺少登录用户头访问管理员接口时返回 401"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.get("/ai-users")

    assert response.status_code == 401
    assert response.json()["code"] == 401
    assert calls["list_users"] == []


def test_list_ai_users_non_admin_returns_403(
    router_auth: RouterAuth,
) -> None:
    """已登录但非管理员访问管理员接口时返回 403"""
    router_auth.set_admin(is_admin=False)
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.get("/ai-users", headers=router_auth.user_headers(2))

    assert response.status_code == 403
    assert response.json()["code"] == 403
    assert calls["list_users"] == []


def test_list_candidates_returns_unconfigured_items(
    router_auth: RouterAuth,
) -> None:
    """候选列表接口返回分页结果中的列表字段并按固定参数查询"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.list_users = _recording_mock(
        calls["list_users"],
        AiUserPage(
            total=1,
            items=[_user_item(user_id=9, configured=False, config_id=None)],
        ),
    )

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.get(
            "/ai-users/spring-candidates",
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert len(body["data"]) == 1
    assert body["data"][0]["user_id"] == 9
    assert calls["list_users"] == [(_DB, "", None, False, 1, 500)]


def test_configured_users_with_internal_token_returns_ids(
    router_auth: RouterAuth,
) -> None:
    """持有合法内部令牌时返回注册表中的已配置用户 ID 列表"""
    registry_calls: list[tuple[Any, ...]] = []
    registry = SimpleNamespace(
        configs=_recording_mock(
            registry_calls,
            [SimpleNamespace(user_id=101), SimpleNamespace(user_id=102)],
        )
    )

    with router_client(router, overrides={AiServiceRegistryDep: registry}) as client:
        response = client.get(
            "/ai-users/internal/configured-user-ids",
            headers=router_auth.internal_headers(service_name="spring"),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] == [101, 102]
    assert registry_calls == [()]


@pytest.mark.parametrize(
    "headers",
    [None, {"X-Internal-Token": "Bearer forged.token.value"}],
)
def test_configured_users_without_or_invalid_token_returns_401(
    router_auth: RouterAuth, headers: dict[str, str] | None
) -> None:
    """缺少内部令牌或令牌签名非法时返回 401 且不调用注册表"""
    registry_calls: list[tuple[Any, ...]] = []
    registry = SimpleNamespace(configs=_recording_mock(registry_calls, []))

    with router_client(router, overrides={AiServiceRegistryDep: registry}) as client:
        response = client.get("/ai-users/internal/configured-user-ids", headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == 401
    assert registry_calls == []


def test_create_ai_user_validates_and_creates_config(
    router_auth: RouterAuth,
) -> None:
    """合法新增请求去除名称首尾空白后调用服务并返回配置快照"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.create = _recording_mock(calls["create"], _config_data())

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/ai-users",
            json={
                "name": "  AI 小助手  ",
                "service_key": "gpt_main",
                "closeai_model_id": "gpt-4o",
                "email": "bot@example.com",
            },
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["id"] == 11
    assert body["data"]["service_key"] == "gpt_main"
    assert len(calls["create"]) == 1
    db_arg, request_arg = calls["create"][0]
    assert db_arg == _DB
    assert request_arg.name == "AI 小助手"
    assert request_arg.email == "bot@example.com"


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "Bot", "service_key": "9bad", "closeai_model_id": "m"},
        {"name": "Bot", "service_key": "ok_bot", "closeai_model_id": "   "},
        {"name": "   ", "service_key": "ok_bot", "closeai_model_id": "m"},
        {"service_key": "ok_bot", "closeai_model_id": "m"},
        {
            "name": "Bot",
            "service_key": "ok_bot",
            "closeai_model_id": "m",
            "enabled": 2,
        },
    ],
)
def test_create_ai_user_rejects_invalid_body(
    router_auth: RouterAuth, payload: dict[str, Any]
) -> None:
    """新增请求体字段格式非法时返回 400 且不进入服务层"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/ai-users",
            json=payload,
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    assert calls["create"] == []


def test_create_ai_user_non_admin_returns_403(
    router_auth: RouterAuth,
) -> None:
    """非管理员提交新增请求时被装饰器拒绝且不调用服务"""
    router_auth.set_admin(is_admin=False)
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/ai-users",
            json={
                "name": "Bot",
                "service_key": "ok_bot",
                "closeai_model_id": "m",
            },
            headers=router_auth.user_headers(2),
        )

    assert response.status_code == 403
    assert response.json()["code"] == 403
    assert calls["create"] == []


def test_update_ai_user_passes_id_and_payload(
    router_auth: RouterAuth,
) -> None:
    """修改接口把路径用户 ID 与请求模型透传给服务 update"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.update = _recording_mock(
        calls["update"],
        _config_data(enabled=0, closeai_model_id="gpt-5"),
    )

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.put(
            "/ai-users/7",
            json={"closeai_model_id": "gpt-5", "enabled": 0, "remark": "升级"},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"]["closeai_model_id"] == "gpt-5"
    assert len(calls["update"]) == 1
    db_arg, user_id_arg, request_arg = calls["update"][0]
    assert db_arg == _DB
    assert user_id_arg == 7
    assert request_arg.enabled == 0
    assert request_arg.remark == "升级"


@pytest.mark.parametrize("path", ["/ai-users/0", "/ai-users/-3"])
def test_update_ai_user_rejects_non_positive_id(
    router_auth: RouterAuth, path: str
) -> None:
    """路径用户 ID 非正整数时返回 400"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.put(
            path,
            json={"closeai_model_id": "gpt-5"},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    assert calls["update"] == []


def test_toggle_ai_user_passes_enabled_flag(
    router_auth: RouterAuth,
) -> None:
    """启停接口只把 enabled 布尔语义对应的 0/1 值传给服务 toggle"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.toggle = _recording_mock(calls["toggle"], _config_data(enabled=0))

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.patch(
            "/ai-users/enabled/7",
            json={"enabled": 0},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"]["enabled"] == 0
    assert calls["toggle"] == [(_DB, 7, 0)]


def test_toggle_ai_user_rejects_invalid_enabled(
    router_auth: RouterAuth,
) -> None:
    """启停请求 enabled 非 0 或 1 时返回 400"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.patch(
            "/ai-users/enabled/7",
            json={"enabled": 5},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 400
    assert calls["toggle"] == []


def test_move_ai_user_passes_direction(
    router_auth: RouterAuth,
) -> None:
    """排序接口把方向字符串透传给服务 move"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.move = _recording_mock(calls["move"], _config_data(sort_order=2))

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.patch(
            "/ai-users/sort/7",
            json={"direction": "down"},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"]["sort_order"] == 2
    assert calls["move"] == [(_DB, 7, "down")]


def test_move_ai_user_rejects_unknown_direction(
    router_auth: RouterAuth,
) -> None:
    """排序方向不在 up/down 内时返回 400"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.patch(
            "/ai-users/sort/7",
            json={"direction": "top"},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 400
    assert calls["move"] == []


def test_create_model_config_passes_payload(
    router_auth: RouterAuth,
) -> None:
    """补建配置接口把用户 ID 与模型参数传给服务 create_config"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.create_config = _recording_mock(calls["create_config"], _config_data())

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/ai-users/config/7",
            json={"service_key": "gpt_main", "closeai_model_id": "gpt-4o-mini"},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["code"] == 200
    assert len(calls["create_config"]) == 1
    db_arg, user_id_arg, request_arg = calls["create_config"][0]
    assert db_arg == _DB
    assert user_id_arg == 7
    assert request_arg.closeai_model_id == "gpt-4o-mini"


def test_create_model_config_rejects_invalid_model_id(
    router_auth: RouterAuth,
) -> None:
    """补建配置缺少合法模型 ID 时返回 400"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.post(
            "/ai-users/config/7",
            json={"service_key": "gpt_main", "closeai_model_id": ""},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 400
    assert calls["create_config"] == []


def test_rebind_model_passes_target_user_id(
    router_auth: RouterAuth,
) -> None:
    """改绑接口把配置 ID 与目标用户 ID 传给服务 rebind"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)
    service.rebind = _recording_mock(calls["rebind"], _config_data(user_id=99))

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.put(
            "/ai-users/config/binding/12",
            json={"user_id": 99},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"]["user_id"] == 99
    assert calls["rebind"] == [(_DB, 12, 99)]


@pytest.mark.parametrize(
    "path,payload",
    [
        ("/ai-users/config/binding/0", {"user_id": 99}),
        ("/ai-users/config/binding/12", {"user_id": 0}),
    ],
)
def test_rebind_model_rejects_non_positive_ids(
    router_auth: RouterAuth, path: str, payload: dict[str, int]
) -> None:
    """改绑配置 ID 或目标用户 ID 非正整数时返回 400"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.put(path, json=payload, headers=router_auth.user_headers(1))

    assert response.status_code == 400
    assert calls["rebind"] == []


def test_remove_model_returns_empty_success(
    router_auth: RouterAuth,
) -> None:
    """移除配置成功后返回 code=200 且 data 为 None"""
    calls: dict[str, list[tuple[Any, ...]]] = {}
    service = _fake_service(calls)

    with router_client(
        router, overrides={DbSession: _DB, AiUserAdminServiceDep: service}
    ) as client:
        response = client.delete(
            "/ai-users/config/7", headers=router_auth.user_headers(1)
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] is None
    assert calls["remove"] == [(_DB, 7)]
