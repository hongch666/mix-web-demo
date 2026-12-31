from typing import Any

from strawberry.permission import BasePermission
from strawberry.types import Info

from app.core.auth import InternalTokenUtil
from app.core.constants import HttpCode, Messages
from app.core.errors import BusinessException
from app.core.middleware import get_current_internal_token, get_current_user_id


async def require_subgraph_token() -> None:
    """验证联邦调用方和透传的用户身份"""
    token = get_current_internal_token()
    if token:
        claims = InternalTokenUtil().validate_internal_token(token)
        if (
            claims.get("tokenType") == "internal"
            and claims.get("serviceName") == "graphql-gateway"
            and claims.get("userId") == (get_current_user_id() or -1)
            and type(claims.get("exp")) is int
        ):
            return
    raise BusinessException(
        Messages.INTERNAL_TOKEN_INVALID,
        HttpCode.UNAUTHORIZED,
        Messages.ERROR_INTERNAL_TOKEN_INVALID,
    )


class IsSelfOrAdmin(BasePermission):
    """允许本人和管理员读取用户统计"""

    async def has_permission(self, source: Any, info: Info, **kwargs: Any) -> bool:
        user_id = info.context.user_id
        if not user_id or user_id < 0:
            raise BusinessException(
                Messages.USER_NOT_LOGGED_IN_MESSAGE,
                HttpCode.UNAUTHORIZED,
                Messages.ERROR_USER_NOT_LOGIN,
            )
        if user_id == int(kwargs["user_id"]) or await info.context.is_admin(user_id):
            return True
        raise BusinessException(
            Messages.USER_SCOPE_FORBIDDEN_MESSAGE,
            HttpCode.FORBIDDEN,
            Messages.ERROR_USER_SCOPE_FORBIDDEN,
        )
