from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.dependencies import VectorSearchServiceDep
from app.internal.api.vectorSearch import router
from app.internal.schemas import VectorSearchEnhanceResp
from tests.internal.api.router_test_support import RouterAuth, router_client


class _FakeDeps(SimpleNamespace):
    """假依赖容器，禁止被覆盖依赖的默认参数深拷贝替换实例"""

    def __deepcopy__(self, memo: dict[int, object]) -> "_FakeDeps":
        """深拷贝时返回自身以保留内部 AsyncMock 的调用记录"""
        return self


def _make_service() -> _FakeDeps:
    """构造向量搜索服务假依赖，enhance 为立即返回响应模型的异步桩"""
    resp = VectorSearchEnhanceResp.model_validate(
        {
            "items": [
                {
                    "article_id": 7,
                    "vector_score": 0.93,
                    "reason": "语义高度相似",
                    "matched_chunks": [
                        {
                            "article_id": 7,
                            "title": "向量检索入门",
                            "chunk_index": 0,
                            "score": 0.95,
                            "content": "向量相似度计算片段",
                        }
                    ],
                }
            ]
        }
    )
    return _FakeDeps(enhance=AsyncMock(return_value=resp))


def test_vector_search_enhance_with_valid_token_returns_items(
    router_auth: RouterAuth,
) -> None:
    """合法内部令牌调用向量搜索增强成功并返回语义分与匹配片段"""
    service = _make_service()
    payload = {
        "user_id": 3,
        "keyword": "向量检索",
        "article_ids": [7, 8],
        "top_k": 5,
    }
    with router_client(router, overrides={VectorSearchServiceDep: service}) as client:
        response = client.post(
            "/vector-search/internal/enhance",
            json=payload,
            headers=router_auth.internal_headers(service_name="gozero"),
        )

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    item = body["data"]["items"][0]
    assert item["article_id"] == 7
    assert item["vector_score"] == 0.93
    assert item["matched_chunks"][0]["chunk_index"] == 0
    assert item["matched_chunks"][0]["score"] == 0.95

    service.enhance.assert_awaited_once()
    req_arg = service.enhance.await_args.args[0]
    assert req_arg.userId == 3
    assert req_arg.keyword == "向量检索"
    assert req_arg.articleIds == [7, 8]
    assert req_arg.topK == 5


@pytest.mark.parametrize("auth_kind", ["missing", "invalid"])
def test_vector_search_enhance_without_valid_token_returns_401(
    router_auth: RouterAuth, auth_kind: str
) -> None:
    """向量搜索增强缺少内部令牌或令牌非法时返回 401 且不调用服务"""
    service = _make_service()
    headers = (
        {}
        if auth_kind == "missing"
        else {"X-Internal-Token": "Bearer forged.token.value"}
    )
    with router_client(router, overrides={VectorSearchServiceDep: service}) as client:
        response = client.post(
            "/vector-search/internal/enhance",
            json={"keyword": "向量检索"},
            headers=headers,
        )

    assert response.status_code == 401
    assert response.json()["code"] == 401
    service.enhance.assert_not_awaited()


@pytest.mark.parametrize(
    "payload",
    [
        {"top_k": "not-an-int"},
        {"article_ids": "not-a-list"},
        {"article_ids": [1, "bad-id"]},
    ],
)
def test_vector_search_enhance_with_invalid_params_returns_400(
    router_auth: RouterAuth, payload: dict[str, object]
) -> None:
    """向量搜索增强参数类型非法时校验失败返回 400 且不调用服务"""
    service = _make_service()
    with router_client(router, overrides={VectorSearchServiceDep: service}) as client:
        response = client.post(
            "/vector-search/internal/enhance",
            json=payload,
            headers=router_auth.internal_headers(),
        )

    assert response.status_code == 400
    assert response.json()["code"] == 400
    service.enhance.assert_not_awaited()
