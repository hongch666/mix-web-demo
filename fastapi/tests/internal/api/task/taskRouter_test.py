from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import BackgroundTasks

from app.dependencies import TaskServiceDep
from app.internal.api.task import router
from tests.internal.api.router_test_support import RouterAuth, router_client

_TRIGGER_METHODS = (
    "trigger_update_analyze_caches",
    "trigger_vector_sync",
    "trigger_init_hash_cache",
    "trigger_clear_analyze_caches",
    "trigger_neo4j_sync",
    "trigger_warehouse_sync",
)


class _FakeDeps(SimpleNamespace):
    """假依赖容器，禁止被覆盖依赖的默认参数深拷贝替换实例"""

    def __deepcopy__(self, memo: dict[int, object]) -> "_FakeDeps":
        """深拷贝时返回自身以保留内部 MagicMock 的调用记录"""
        return self


def _make_task_service() -> _FakeDeps:
    """构造任务服务假依赖，所有触发方法均为同步空实现不投递后台任务"""
    return _FakeDeps(
        **{name: MagicMock(return_value=None) for name in _TRIGGER_METHODS}
    )


def _assert_only_trigger_called(
    service: _FakeDeps, called_method: str, *expected_args: object
) -> None:
    """断言只有目标触发方法被调用一次且参数符合预期，其余方法未触发"""
    for name in _TRIGGER_METHODS:
        method = getattr(service, name)
        if name == called_method:
            method.assert_called_once()
            args = method.call_args.args
            assert isinstance(args[0], BackgroundTasks)
            assert args[1:] == expected_args
        else:
            method.assert_not_called()


@pytest.mark.parametrize(
    ("path", "method_name"),
    [
        ("/task/update-analyze-caches", "trigger_update_analyze_caches"),
        ("/task/vector", "trigger_vector_sync"),
        ("/task/init-hash-cache", "trigger_init_hash_cache"),
        ("/task/clear-analyze-caches", "trigger_clear_analyze_caches"),
        ("/task/sync-warehouse", "trigger_warehouse_sync"),
    ],
)
def test_manual_task_with_valid_token_triggers_expected_method(
    router_auth: RouterAuth, path: str, method_name: str
) -> None:
    """合法内部令牌手动触发任务成功并仅调用对应的任务触发方法"""
    service = _make_task_service()
    with router_client(router, overrides={TaskServiceDep: service}) as client:
        response = client.post(path, headers=router_auth.internal_headers())

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] is None
    _assert_only_trigger_called(service, method_name)


@pytest.mark.parametrize(
    ("query", "expected_force_full"),
    [
        ({}, False),
        ({"force_full": "true"}, True),
        ({"force_full": "false"}, False),
    ],
)
def test_task_sync_neo4j_passes_force_full_flag(
    router_auth: RouterAuth, query: dict[str, str], expected_force_full: bool
) -> None:
    """手动触发 Neo4j 同步按 query 参数传递 force_full 并默认增量同步"""
    service = _make_task_service()
    with router_client(router, overrides={TaskServiceDep: service}) as client:
        response = client.post(
            "/task/sync-neo4j",
            params=query,
            headers=router_auth.internal_headers(),
        )

    assert response.status_code == 200
    assert response.json()["code"] == 200
    _assert_only_trigger_called(service, "trigger_neo4j_sync", expected_force_full)


def test_task_sync_neo4j_with_invalid_force_full_returns_400(
    router_auth: RouterAuth,
) -> None:
    """Neo4j 同步 force_full 参数非法布尔值时返回 400 且不触发任务"""
    service = _make_task_service()
    with router_client(router, overrides={TaskServiceDep: service}) as client:
        response = client.post(
            "/task/sync-neo4j",
            params={"force_full": "not-a-bool"},
            headers=router_auth.internal_headers(),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    for name in _TRIGGER_METHODS:
        getattr(service, name).assert_not_called()


@pytest.mark.parametrize(
    "path",
    [
        "/task/update-analyze-caches",
        "/task/vector",
        "/task/init-hash-cache",
        "/task/clear-analyze-caches",
        "/task/sync-neo4j",
        "/task/sync-warehouse",
    ],
)
@pytest.mark.parametrize("auth_kind", ["missing", "invalid"])
def test_manual_task_without_valid_token_returns_401_and_skips_trigger(
    router_auth: RouterAuth, path: str, auth_kind: str
) -> None:
    """手动任务接口缺少内部令牌或令牌非法时返回 401 且不触发任何任务"""
    service = _make_task_service()
    headers = (
        {}
        if auth_kind == "missing"
        else {"X-Internal-Token": "Bearer forged.token.value"}
    )
    with router_client(router, overrides={TaskServiceDep: service}) as client:
        response = client.post(path, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == 401
    for name in _TRIGGER_METHODS:
        getattr(service, name).assert_not_called()
