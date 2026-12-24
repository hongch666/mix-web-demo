from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.constants import Messages
from app.dependencies import GenerateServiceDep, TagGenerateServiceDep
from app.internal.api.generate.generateRouter import router
from tests.internal.api.router_test_support import RouterAuth, router_client


class _FakeDeps(SimpleNamespace):
    """假依赖容器，禁止被覆盖依赖的默认参数深拷贝替换实例"""

    def __deepcopy__(self, memo: dict[int, object]) -> "_FakeDeps":
        """深拷贝时返回自身以保留内部 AsyncMock 的调用记录"""
        return self


def _make_tag_service(tags: list[str] | None = None) -> _FakeDeps:
    """构造标签生成服务假依赖，extract_tags 立即返回预设标签"""
    return _FakeDeps(
        extract_tags=AsyncMock(
            return_value=tags if tags is not None else ["python", "fastapi"]
        )
    )


def _make_generate_service() -> _FakeDeps:
    """构造评论生成服务假依赖，后台协程立即完成不产生真实任务"""
    return _FakeDeps(
        generate_ai_comments_in_background=AsyncMock(return_value=None),
        generate_ai_comments_with_reference_in_background=AsyncMock(return_value=None),
    )


def test_generate_tags_with_valid_text_returns_tag_list(
    router_auth: RouterAuth,
) -> None:
    """提交合法文本生成标签成功并返回标签数组"""
    tag_service = _make_tag_service(["python", "fastapi"])
    with router_client(
        router, overrides={TagGenerateServiceDep: tag_service}
    ) as client:
        response = client.post("/generate/tags", json={"text": "Python FastAPI 实战"})

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] == ["python", "fastapi"]
    tag_service.extract_tags.assert_awaited_once_with("Python FastAPI 实战")


@pytest.mark.parametrize("payload", [{}, {"text": ""}, {"text": "   "}])
def test_generate_tags_with_invalid_text_returns_400_and_skips_service(
    payload: dict[str, str],
) -> None:
    """文本缺失或为空白时参数校验失败返回 400 且不调用标签服务"""
    tag_service = _make_tag_service()
    with router_client(
        router, overrides={TagGenerateServiceDep: tag_service}
    ) as client:
        response = client.post("/generate/tags", json=payload)

    assert response.status_code == 400
    assert response.json()["code"] == 400
    tag_service.extract_tags.assert_not_called()


def test_create_article_ai_comment_submits_background_task(
    router_auth: RouterAuth,
) -> None:
    """为指定文章提交 AI 评论后台任务成功并立即返回任务响应"""
    generate_service = _make_generate_service()
    with router_client(
        router, overrides={GenerateServiceDep: generate_service}
    ) as client:
        response = client.post("/generate/ai_comment/42")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] == {
        "message": Messages.AI_COMMENT_TASK_SUBMITTED,
        "article_id": 42,
    }
    generate_service.generate_ai_comments_in_background.assert_awaited_once_with(42)
    generate_service.generate_ai_comments_with_reference_in_background.assert_not_called()


def test_create_ai_comment_with_reference_submits_background_task(
    router_auth: RouterAuth,
) -> None:
    """为指定文章提交参考文本 AI 评论任务成功并返回任务响应"""
    generate_service = _make_generate_service()
    with router_client(
        router, overrides={GenerateServiceDep: generate_service}
    ) as client:
        response = client.post("/generate/ai_comment_with_reference/88")

    assert response.status_code == 200
    body = response.json()
    assert body["code"] == 200
    assert body["data"] == {
        "message": Messages.AI_COMMENT_WITH_REFERENCE_TASK_SUBMITTED,
        "article_id": 88,
    }
    (
        generate_service.generate_ai_comments_with_reference_in_background.assert_awaited_once_with(
            88
        )
    )
    generate_service.generate_ai_comments_in_background.assert_not_called()


@pytest.mark.parametrize(
    "path",
    [
        "/generate/ai_comment/not-an-int",
        "/generate/ai_comment_with_reference/not-an-int",
    ],
)
def test_ai_comment_endpoints_with_invalid_article_id_return_400(path: str) -> None:
    """文章 ID 路径参数非整数时返回 400 且不提交后台任务"""
    generate_service = _make_generate_service()
    with router_client(
        router, overrides={GenerateServiceDep: generate_service}
    ) as client:
        response = client.post(path)

    assert response.status_code == 400
    assert response.json()["code"] == 400
    generate_service.generate_ai_comments_in_background.assert_not_called()
    generate_service.generate_ai_comments_with_reference_in_background.assert_not_called()
