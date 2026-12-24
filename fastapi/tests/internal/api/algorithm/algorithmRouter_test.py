from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.dependencies import AlgorithmServiceDep
from app.internal.api.algorithm.algorithmRouter import router
from tests.internal.api.router_test_support import RouterAuth, router_client


class _FakeDeps(SimpleNamespace):
    """假依赖容器，禁止被覆盖依赖的默认参数深拷贝替换实例"""

    def __deepcopy__(self, memo: dict[int, object]) -> "_FakeDeps":
        """深拷贝时返回自身以保留内部 MagicMock 的调用记录"""
        return self


def _make_service() -> _FakeDeps:
    """构造算法服务假依赖，返回符合各响应 Schema 的数据"""
    return _FakeDeps(
        get_weights=MagicMock(
            return_value={
                "weights": [
                    {"key": "title_weight", "value": 2.5, "description": "标题权重"}
                ]
            }
        ),
        get_es_script=MagicMock(
            return_value={"es_script": "doc['views'].value * params.title_weight"}
        ),
        get_script_params=MagicMock(
            return_value={
                "script_params": [
                    {
                        "weight_key": "title_weight",
                        "param_name": "titleWeight",
                        "description": "标题权重参数",
                    }
                ]
            }
        ),
    )


def test_get_search_weights_with_valid_token_returns_weights(
    router_auth: RouterAuth,
) -> None:
    """合法内部令牌获取搜索排序权重成功并返回完整权重列表"""
    service = _make_service()
    with router_client(router, overrides={AlgorithmServiceDep: service}) as client:
        response = client.get(
            "/algorithm/internal/search/weights",
            headers=router_auth.internal_headers(),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["weights"] == [
        {"key": "title_weight", "value": 2.5, "description": "标题权重"}
    ]
    service.get_weights.assert_called_once_with()


def test_get_search_script_with_valid_token_returns_script(
    router_auth: RouterAuth,
) -> None:
    """合法内部令牌获取 ES 搜索脚本成功并返回脚本内容"""
    service = _make_service()
    with router_client(router, overrides={AlgorithmServiceDep: service}) as client:
        response = client.get(
            "/algorithm/internal/search/script",
            headers=router_auth.internal_headers(service_name="gozero"),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["es_script"] == "doc['views'].value * params.title_weight"
    service.get_es_script.assert_called_once_with()


def test_get_script_params_with_valid_token_returns_mapping(
    router_auth: RouterAuth,
) -> None:
    """合法内部令牌获取脚本参数名映射成功并返回映射列表"""
    service = _make_service()
    with router_client(router, overrides={AlgorithmServiceDep: service}) as client:
        response = client.get(
            "/algorithm/internal/search/script-params",
            headers=router_auth.internal_headers(),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"]["script_params"] == [
        {
            "weight_key": "title_weight",
            "param_name": "titleWeight",
            "description": "标题权重参数",
        }
    ]
    service.get_script_params.assert_called_once_with()


@pytest.mark.parametrize(
    "path",
    [
        "/algorithm/internal/search/weights",
        "/algorithm/internal/search/script",
        "/algorithm/internal/search/script-params",
    ],
)
@pytest.mark.parametrize("auth_kind", ["missing", "invalid"])
def test_internal_search_endpoints_without_valid_token_return_401(
    router_auth: RouterAuth, path: str, auth_kind: str
) -> None:
    """内部接口缺少令牌或令牌非法时返回 401 且不调用算法服务"""
    service = _make_service()
    headers = (
        {}
        if auth_kind == "missing"
        else {"X-Internal-Token": "Bearer forged.token.value"}
    )
    with router_client(router, overrides={AlgorithmServiceDep: service}) as client:
        response = client.get(path, headers=headers)

    assert response.status_code == 401
    assert response.json()["code"] == 401
    service.get_weights.assert_not_called()
    service.get_es_script.assert_not_called()
    service.get_script_params.assert_not_called()
