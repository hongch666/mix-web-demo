from __future__ import annotations

import importlib
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Annotated, Any, TYPE_CHECKING, get_args, get_origin

from fastapi import FastAPI, params
from fastapi.routing import APIRouter
from fastapi.testclient import TestClient

from app.core.auth import InternalTokenUtil
from app.core.errors import exception_handlers
from app.core.middleware import ContextMiddleware

if TYPE_CHECKING:
    import pytest

UNIT_TEST_TOKEN_SECRET = "router-unit-test-hs256-secret-key-32bytes"

_admin_module = importlib.import_module("app.core.decorators.adminCheck")


class RouterAuth:
    """路由鉴权上下文：固定假密钥签发内部令牌并支持切换管理员结果"""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._monkeypatch = monkeypatch
        monkeypatch.setattr(InternalTokenUtil, "_initialized", True)
        monkeypatch.setattr(InternalTokenUtil, "_secret", UNIT_TEST_TOKEN_SECRET)
        monkeypatch.setattr(InternalTokenUtil, "_expiration", 60000)
        self.set_admin(is_admin=True)

    def set_admin(self, *, is_admin: bool) -> None:
        """设置当前请求用户的管理员判定结果"""

        async def fake_checker(user_id: int) -> bool:
            return is_admin

        self._monkeypatch.setattr(_admin_module, "_default_admin_checker", fake_checker)

    def internal_headers(
        self, *, user_id: int = -1, service_name: str = "unit-test"
    ) -> dict[str, str]:
        """签发合法内部令牌请求头（userId=-1 代表系统调用）"""
        token: str = InternalTokenUtil().generate_internal_token(
            user_id=user_id, service_name=service_name
        )
        return {"X-Internal-Token": f"Bearer {token}"}

    def user_headers(
        self, user_id: int = 1, username: str = "unit-user"
    ) -> dict[str, str]:
        """构造网关透传的用户身份请求头"""
        return {"X-User-Id": str(user_id), "X-Username": username}


def _override_key(dependency: Any) -> Callable[..., Any]:
    """兼容传入 Depends(fn) 的 Annotated 别名或直接传入底层依赖函数"""
    if get_origin(dependency) is Annotated:
        for metadata in get_args(dependency)[1:]:
            if isinstance(metadata, params.Depends) and metadata.dependency is not None:
                return metadata.dependency
    return dependency


def _constant_override(value: Any) -> Callable[[], Any]:
    """生成零参数依赖函数直接返回原对象，避免默认形参被 FastAPI 当查询参数 deepcopy"""

    def override() -> Any:
        return value

    return override


@contextmanager
def router_client(
    router: APIRouter,
    overrides: dict[Any, Any] | None = None,
) -> Generator[TestClient, None, None]:
    """创建只挂载目标 Router 的隔离 FastAPI TestClient

    - 挂载真实 ContextMiddleware 与 exception_handlers，请求经真实 ASGI 路由、参数校验与装饰器
    - overrides 的键为 XxxDep 的 Annotated 别名或 Depends 底层函数，值为要注入的 Fake 实例（也可为可调用工厂对象）
    - 退出时显式清空 dependency_overrides，不残留到其它测试
    """
    app = FastAPI()
    app.add_middleware(ContextMiddleware)
    for exc_class, handler in exception_handlers.items():
        app.add_exception_handler(exc_class, handler)
    app.include_router(router)

    if overrides:
        for key, fake in overrides.items():
            target = _override_key(key)
            app.dependency_overrides[target] = _constant_override(fake)

    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
