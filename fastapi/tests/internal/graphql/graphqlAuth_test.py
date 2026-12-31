import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.constants import HttpCode, Messages
from app.core.errors import BusinessException
import app.internal.graphql.graphqlAuth as graphql_auth


def run_require_subgraph_token() -> None:
    """同步执行内部子图令牌依赖校验"""
    asyncio.run(graphql_auth.require_subgraph_token())


def configure_token(
    monkeypatch: pytest.MonkeyPatch,
    token: str,
    claims: dict[str, Any],
    user_id: int | None = 42,
) -> None:
    """注入当前请求的内部令牌、用户上下文与解析结果"""
    monkeypatch.setattr(graphql_auth, "get_current_internal_token", lambda: token)
    monkeypatch.setattr(graphql_auth, "get_current_user_id", lambda: user_id)
    monkeypatch.setattr(
        graphql_auth,
        "InternalTokenUtil",
        lambda: SimpleNamespace(validate_internal_token=lambda _value: claims),
    )


def test_require_subgraph_token_accepts_bound_gateway_claims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """校验服务名、令牌类型、用户绑定与过期时间齐全时放行"""
    configure_token(
        monkeypatch,
        "token",
        {
            "tokenType": "internal",
            "serviceName": "graphql-gateway",
            "userId": 42,
            "exp": 4_102_444_800,
        },
    )
    run_require_subgraph_token()


@pytest.mark.parametrize(
    ("token", "claims", "user_id"),
    [
        ("", {"tokenType": "internal"}, 42),
        (
            "token",
            {
                "tokenType": "access",
                "serviceName": "graphql-gateway",
                "userId": 42,
                "exp": 4_102_444_800,
            },
            42,
        ),
        (
            "token",
            {
                "tokenType": "internal",
                "serviceName": "spring",
                "userId": 42,
                "exp": 4_102_444_800,
            },
            42,
        ),
        (
            "token",
            {
                "tokenType": "internal",
                "serviceName": "graphql-gateway",
                "userId": 43,
                "exp": 4_102_444_800,
            },
            42,
        ),
        (
            "token",
            {
                "tokenType": "internal",
                "serviceName": "graphql-gateway",
                "userId": 42,
                "exp": None,
            },
            42,
        ),
        (
            "token",
            {
                "tokenType": "internal",
                "serviceName": "graphql-gateway",
                "userId": 42,
                "exp": "never",
            },
            42,
        ),
    ],
)
def test_require_subgraph_token_rejects_invalid_claims(
    monkeypatch: pytest.MonkeyPatch,
    token: str,
    claims: dict[str, Any],
    user_id: int | None,
) -> None:
    """缺少令牌或声明不满足网关绑定时返回 401 业务异常"""
    configure_token(monkeypatch, token, claims, user_id)
    with pytest.raises(BusinessException) as exc_info:
        run_require_subgraph_token()
    assert exc_info.value.status_code == HttpCode.UNAUTHORIZED
    assert exc_info.value.message == Messages.INTERNAL_TOKEN_INVALID
    assert exc_info.value.error == Messages.ERROR_INTERNAL_TOKEN_INVALID


def _permission_info(
    user_id: int | None,
    admin_results: dict[int, bool] | None = None,
) -> tuple[SimpleNamespace, list[int]]:
    """构造权限检查所需的 Strawberry info 替身并返回管理员检查调用记录"""
    admin_calls: list[int] = []
    admin_results = admin_results or {}

    async def is_admin(target_user_id: int) -> bool:
        """模拟管理员权限查询"""
        admin_calls.append(target_user_id)
        return admin_results.get(target_user_id, False)

    context = SimpleNamespace(user_id=user_id, is_admin=is_admin)
    return SimpleNamespace(context=context), admin_calls


def test_is_self_or_admin_allows_self_without_admin_lookup() -> None:
    """本人访问用户统计数据直接放行且不查询管理员权限"""
    info, admin_calls = _permission_info(2)
    allowed = asyncio.run(
        graphql_auth.IsSelfOrAdmin().has_permission(None, info, user_id="2")
    )
    assert allowed is True
    assert admin_calls == []


def test_is_self_or_admin_allows_admin_for_other_user() -> None:
    """管理员访问其他用户统计数据时查询管理员权限后放行"""
    info, admin_calls = _permission_info(99, {99: True})
    allowed = asyncio.run(
        graphql_auth.IsSelfOrAdmin().has_permission(None, info, user_id="1")
    )
    assert allowed is True
    assert admin_calls == [99]


def test_is_self_or_admin_rejects_other_user() -> None:
    """普通用户访问他人统计数据返回 403 业务异常"""
    info, admin_calls = _permission_info(2, {1: False})
    with pytest.raises(BusinessException) as exc_info:
        asyncio.run(
            graphql_auth.IsSelfOrAdmin().has_permission(None, info, user_id="1")
        )
    assert exc_info.value.status_code == HttpCode.FORBIDDEN
    assert exc_info.value.message == Messages.USER_SCOPE_FORBIDDEN_MESSAGE
    assert admin_calls == [2]


@pytest.mark.parametrize("user_id", [None, -1, 0])
def test_is_self_or_admin_rejects_missing_user(user_id: int | None) -> None:
    """未登录或无有效用户上下文时返回 401 业务异常"""
    info, _ = _permission_info(user_id)
    with pytest.raises(BusinessException) as exc_info:
        asyncio.run(
            graphql_auth.IsSelfOrAdmin().has_permission(None, info, user_id="1")
        )
    assert exc_info.value.status_code == HttpCode.UNAUTHORIZED
    assert exc_info.value.message == Messages.USER_NOT_LOGGED_IN_MESSAGE
