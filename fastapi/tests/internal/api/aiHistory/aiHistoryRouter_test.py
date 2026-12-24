import importlib
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from tests.internal.api.router_test_support import RouterAuth, router_client

from app.dependencies import AiHistoryServiceDep, DbSession
from app.internal.api.aiHistory.aiHistoryRouter import router
from app.internal.schemas import AiHistoryResponse

_DB = "unit-test-db-session"
_REQUIRE_SELF_MODULE = importlib.import_module("app.core.decorators.requireSelf")


def _patch_is_admin(monkeypatch: pytest.MonkeyPatch, is_admin: bool) -> AsyncMock:
    """打桩 requireSelf 内部的默认管理员查询函数，避免访问真实 Spring 服务"""
    checker = AsyncMock(return_value=is_admin)
    monkeypatch.setattr(_REQUIRE_SELF_MODULE, "_is_admin", checker)
    return checker


def _recording_mock(calls: list[tuple[Any, ...]], result: Any) -> AsyncMock:
    """构造记录位置实参的 AsyncMock，闭包不被依赖默认值的深拷贝隔离"""

    async def _impl(*args: Any) -> Any:
        calls.append(args)
        return result

    return AsyncMock(side_effect=_impl)


def _history_item() -> AiHistoryResponse:
    """构造满足响应模型的 AI 历史记录"""
    return AiHistoryResponse(
        id=1,
        user_id=7,
        ask="今天天气如何",
        reply="晴",
        thinking="查询天气",
        ai_type="gpt_main",
        created_at="2026-12-24 10:00:00",
    )


def test_get_all_ai_history_for_self_returns_records_without_admin_query(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """查询本人历史时直接放行且不调用管理员查询函数"""
    checker = _patch_is_admin(monkeypatch, False)
    list_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        get_all_ai_history=_recording_mock(list_calls, [_history_item()])
    )

    with router_client(
        router, overrides={DbSession: _DB, AiHistoryServiceDep: service}
    ) as client:
        response = client.get(
            "/ai_history/list",
            params={"user_id": 7},
            headers=router_auth.user_headers(7),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"][0]["ask"] == "今天天气如何"
    assert body["data"][0]["user_id"] == 7
    assert list_calls == [(7, _DB)]
    checker.assert_not_awaited()


def test_get_all_ai_history_admin_can_access_other_user(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """管理员查询他人历史时通过管理员判定并返回数据"""
    _patch_is_admin(monkeypatch, True)
    list_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(get_all_ai_history=_recording_mock(list_calls, []))

    with router_client(
        router, overrides={DbSession: _DB, AiHistoryServiceDep: service}
    ) as client:
        response = client.get(
            "/ai_history/list",
            params={"user_id": 7},
            headers=router_auth.user_headers(1),
        )

    assert response.status_code == 200
    assert response.json()["data"] == []
    assert list_calls == [(7, _DB)]


def test_get_all_ai_history_other_user_forbidden(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """普通用户查询他人历史时返回 403 且不调用历史服务"""
    checker = _patch_is_admin(monkeypatch, False)
    list_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(get_all_ai_history=_recording_mock(list_calls, []))

    with router_client(
        router, overrides={DbSession: _DB, AiHistoryServiceDep: service}
    ) as client:
        response = client.get(
            "/ai_history/list",
            params={"user_id": 7},
            headers=router_auth.user_headers(8),
        )

    assert response.status_code == 403
    assert response.json()["code"] == 403
    checker.assert_awaited_once_with(8)
    assert list_calls == []


def test_get_all_ai_history_unauthenticated_returns_401(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """未登录访问历史列表时返回 401"""
    checker = _patch_is_admin(monkeypatch, False)
    list_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(get_all_ai_history=_recording_mock(list_calls, []))

    with router_client(
        router, overrides={DbSession: _DB, AiHistoryServiceDep: service}
    ) as client:
        response = client.get("/ai_history/list", params={"user_id": 7})

    assert response.status_code == 401
    assert response.json()["code"] == 401
    checker.assert_not_awaited()
    assert list_calls == []


@pytest.mark.parametrize("params", [{}, {"user_id": "not-a-number"}])
def test_get_all_ai_history_invalid_query_returns_400(
    router_auth: RouterAuth, params: dict[str, Any]
) -> None:
    """user_id 查询参数缺失或不是整数时返回 400 且不进入服务"""
    list_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(get_all_ai_history=_recording_mock(list_calls, []))

    with router_client(
        router, overrides={DbSession: _DB, AiHistoryServiceDep: service}
    ) as client:
        response = client.get(
            "/ai_history/list",
            params=params,
            headers=router_auth.user_headers(7),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    assert list_calls == []


def test_delete_ai_history_for_self_returns_empty_success(
    router_auth: RouterAuth, monkeypatch: pytest.MonkeyPatch
) -> None:
    """删除本人历史时返回空成功响应并把用户 ID 与会话传给服务"""
    checker = _patch_is_admin(monkeypatch, False)
    delete_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        delete_ai_history_by_userid=_recording_mock(delete_calls, None)
    )

    with router_client(
        router, overrides={DbSession: _DB, AiHistoryServiceDep: service}
    ) as client:
        response = client.delete("/ai_history/7", headers=router_auth.user_headers(7))

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] is None
    assert delete_calls == [(7, _DB)]
    checker.assert_not_awaited()


@pytest.mark.parametrize(
    "headers,expected_status",
    [
        (None, 401),
        ({"X-User-Id": "8", "X-Username": "other"}, 403),
    ],
)
def test_delete_ai_history_unauthorized_or_other_user_denied(
    router_auth: RouterAuth,
    monkeypatch: pytest.MonkeyPatch,
    headers: dict[str, str] | None,
    expected_status: int,
) -> None:
    """未登录删除返回 401、普通用户删除他人历史返回 403，均不调用删除方法"""
    _patch_is_admin(monkeypatch, False)
    delete_calls: list[tuple[Any, ...]] = []
    service = SimpleNamespace(
        delete_ai_history_by_userid=_recording_mock(delete_calls, None)
    )

    with router_client(
        router, overrides={DbSession: _DB, AiHistoryServiceDep: service}
    ) as client:
        response = client.delete("/ai_history/7", headers=headers)

    assert response.status_code == expected_status
    assert response.json()["code"] == expected_status
    assert delete_calls == []
