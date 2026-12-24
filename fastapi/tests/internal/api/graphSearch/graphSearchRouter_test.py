from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.dependencies import GraphSearchServiceDep
from app.internal.api.graphSearch import router
from app.internal.schemas import GraphSearchEnhanceResp
from tests.internal.api.router_test_support import RouterAuth, router_client


class _FakeDeps(SimpleNamespace):
    """假依赖容器，禁止被覆盖依赖的默认参数深拷贝替换实例"""

    def __deepcopy__(self, memo: dict[int, object]) -> "_FakeDeps":
        """深拷贝时返回自身以保留内部 AsyncMock 的调用记录"""
        return self


def _make_service() -> _FakeDeps:
    """构造图谱搜索服务假依赖，enhance 立即返回合法响应模型"""
    resp = GraphSearchEnhanceResp.model_validate(
        {
            "items": [
                {
                    "article_id": 10,
                    "graph_score": 0.86,
                    "reason": "分类与标签匹配",
                    "relations": [
                        {
                            "type": "HAS_TAG",
                            "name": "Python",
                            "score": 0.9,
                            "reason": "共同标签",
                        }
                    ],
                    "matched_tags": ["Python"],
                    "matched_paths": ["用户->标签->文章"],
                }
            ]
        }
    )
    return _FakeDeps(enhance=AsyncMock(return_value=resp))


def test_graph_search_enhance_with_valid_token_returns_items(
    router_auth: RouterAuth,
) -> None:
    """合法内部令牌调用图谱搜索增强成功并返回增强结果"""
    service = _make_service()
    payload = {
        "user_id": 5,
        "keyword": "Python",
        "article_ids": [10, 20],
        "limit": 10,
    }
    with router_client(router, overrides={GraphSearchServiceDep: service}) as client:
        response = client.post(
            "/graph-search/internal/enhance",
            json=payload,
            headers=router_auth.internal_headers(service_name="gozero"),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    item = body["data"]["items"][0]
    assert item["article_id"] == 10
    assert item["graph_score"] == 0.86
    assert item["matched_tags"] == ["Python"]
    assert item["relations"][0]["name"] == "Python"

    service.enhance.assert_awaited_once()
    req_arg = service.enhance.await_args.args[0]
    assert req_arg.userId == 5
    assert req_arg.keyword == "Python"
    assert req_arg.articleIds == [10, 20]
    assert req_arg.limit == 10


@pytest.mark.parametrize("auth_kind", ["missing", "invalid"])
def test_graph_search_enhance_without_valid_token_returns_401(
    router_auth: RouterAuth, auth_kind: str
) -> None:
    """图谱搜索增强缺少内部令牌或令牌非法时返回 401 且不调用服务"""
    service = _make_service()
    headers = (
        {}
        if auth_kind == "missing"
        else {"X-Internal-Token": "Bearer forged.token.value"}
    )
    with router_client(router, overrides={GraphSearchServiceDep: service}) as client:
        response = client.post(
            "/graph-search/internal/enhance",
            json={"keyword": "Python"},
            headers=headers,
        )

    assert response.status_code == 401
    assert response.json()["code"] == 401
    service.enhance.assert_not_awaited()


@pytest.mark.parametrize(
    "payload",
    [
        {"limit": "not-an-int"},
        {"article_ids": "not-a-list"},
        {"article_ids": [1, "bad-id"]},
    ],
)
def test_graph_search_enhance_with_invalid_params_returns_400(
    router_auth: RouterAuth, payload: dict[str, object]
) -> None:
    """图谱搜索增强参数类型非法时校验失败返回 400 且不调用服务"""
    service = _make_service()
    with router_client(router, overrides={GraphSearchServiceDep: service}) as client:
        response = client.post(
            "/graph-search/internal/enhance",
            json=payload,
            headers=router_auth.internal_headers(),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    service.enhance.assert_not_awaited()
