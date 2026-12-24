from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.dependencies import ApiLogServiceDep
from app.internal.api.apiLog.apiLogRouter import router
from tests.internal.api.router_test_support import RouterAuth, router_client


class _FakeDeps(SimpleNamespace):
    """假依赖容器，禁止被覆盖依赖的默认参数深拷贝替换实例"""

    def __deepcopy__(self, memo: dict[int, object]) -> "_FakeDeps":
        """深拷贝时返回自身以保留内部 AsyncMock 的调用记录"""
        return self


def _make_service() -> _FakeDeps:
    """构造 API 日志服务假依赖，返回符合 ApiLogResponse 的数据"""
    rows = [
        {
            "api_path": "/articles",
            "api_method": "GET",
            "api_description": "文章列表",
            "avg_response_time": 12.5,
            "call_count": 100,
        }
    ]
    return _FakeDeps(
        get_api_average_response_time_service=AsyncMock(return_value=rows),
        get_called_count_apis_service=AsyncMock(return_value=rows),
    )


def test_get_api_average_speed_as_admin_returns_metrics(
    router_auth: RouterAuth,
) -> None:
    """管理员获取接口平均响应速度成功并返回统计列表"""
    service = _make_service()
    with router_client(router, overrides={ApiLogServiceDep: service}) as client:
        response = client.get(
            "/analyze/api/average-speed",
            headers=router_auth.user_headers(),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"][0]["api_path"] == "/articles"
    assert body["data"][0]["avg_response_time"] == 12.5
    assert body["data"][0]["call_count"] == 100
    service.get_api_average_response_time_service.assert_awaited_once_with()


def test_get_called_count_apis_as_admin_returns_metrics(
    router_auth: RouterAuth,
) -> None:
    """管理员获取接口调用次数成功并返回调用统计列表"""
    service = _make_service()
    with router_client(router, overrides={ApiLogServiceDep: service}) as client:
        response = client.get(
            "/analyze/api/called-count",
            headers=router_auth.user_headers(),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] == [
        {
            "api_path": "/articles",
            "api_method": "GET",
            "api_description": "文章列表",
            "avg_response_time": 12.5,
            "call_count": 100,
        }
    ]
    service.get_called_count_apis_service.assert_awaited_once_with()


@pytest.mark.parametrize(
    ("path", "method_name"),
    [
        ("/analyze/api/average-speed", "get_api_average_response_time_service"),
        ("/analyze/api/called-count", "get_called_count_apis_service"),
    ],
)
def test_api_log_endpoints_without_login_return_401_and_skip_service(
    path: str, method_name: str
) -> None:
    """未携带用户身份访问日志统计接口返回 401 且不调用服务"""
    service = _make_service()
    with router_client(router, overrides={ApiLogServiceDep: service}) as client:
        response = client.get(path)

    assert response.status_code == 401
    assert response.json()["code"] == 401
    getattr(service, method_name).assert_not_called()


@pytest.mark.parametrize(
    ("path", "method_name"),
    [
        ("/analyze/api/average-speed", "get_api_average_response_time_service"),
        ("/analyze/api/called-count", "get_called_count_apis_service"),
    ],
)
def test_api_log_endpoints_for_non_admin_return_403_and_skip_service(
    router_auth: RouterAuth, path: str, method_name: str
) -> None:
    """非管理员访问日志统计接口返回 403 且不调用服务"""
    router_auth.set_admin(is_admin=False)
    service = _make_service()
    with router_client(router, overrides={ApiLogServiceDep: service}) as client:
        response = client.get(path, headers=router_auth.user_headers())

    assert response.status_code == 403
    assert response.json()["code"] == 403
    getattr(service, method_name).assert_not_called()
