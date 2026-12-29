from collections.abc import Generator
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.core.client import client as client_module, nacos as nacos_module
from app.core.constants import Messages
from app.core.errors import BusinessException
from app.core.middleware.contextMiddleware import (
    session_id_ctx_var,
    token_ctx_var,
    user_id_ctx_var,
    username_ctx_var,
)


@pytest.fixture(autouse=True)
def reset_client_state(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    client_module._SERVICE_BREAKERS.clear()
    monkeypatch.setattr(client_module, "wait_exponential", lambda **_: lambda _: 0)
    yield
    client_module._SERVICE_BREAKERS.clear()


# 合并上下文头生成用户、会话、授权与内部令牌并允许显式覆盖
def test_merge_headers_propagates_context_and_allows_explicit_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeTokenUtil:
        def generate_internal_token(self, user_id: int, service_name: str) -> str:
            assert user_id == 7
            assert service_name == "fastapi"
            return "internal-token"

    monkeypatch.setattr(client_module, "InternalTokenUtil", FakeTokenUtil)
    monkeypatch.setattr(
        client_module,
        "load_config",
        lambda section: {"service_name": "fastapi"},
    )
    tokens = [
        (user_id_ctx_var, user_id_ctx_var.set(7)),
        (username_ctx_var, username_ctx_var.set("alice")),
        (session_id_ctx_var, session_id_ctx_var.set("session-1")),
        (token_ctx_var, token_ctx_var.set("access-token")),
    ]
    try:
        headers = client_module._merge_headers({"X-Username": "override"})
    finally:
        for variable, token in reversed(tokens):
            variable.reset(token)

    assert headers == {
        "X-User-Id": "7",
        "X-Username": "override",
        "X-Session-Id": "session-1",
        "Authorization": "Bearer access-token",
        "X-Internal-Token": "Bearer internal-token",
    }


# 匿名调用生成内部令牌使用系统用户 id -1
def test_internal_token_uses_system_user_for_anonymous_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    class FakeTokenUtil:
        def generate_internal_token(self, user_id: int, service_name: str) -> str:
            captured.update(user_id=user_id, service_name=service_name)
            return "system-token"

    monkeypatch.setattr(client_module, "InternalTokenUtil", FakeTokenUtil)
    monkeypatch.setattr(
        client_module,
        "load_config",
        lambda section: {"service_name": "fastapi"},
    )

    assert client_module._build_internal_token_header("") == {
        "X-Internal-Token": "Bearer system-token"
    }
    assert captured == {"user_id": -1, "service_name": "fastapi"}


# 遇到 503 重试至第三次成功后返回数据且不计熔断失败
@pytest.mark.anyio
async def test_call_with_client_retries_503_then_returns_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, request=request, json={"message": "busy"})
        return httpx.Response(
            200, request=request, json={"code": 200, "data": {"id": 1}}
        )

    monkeypatch.setattr(
        client_module,
        "_resolve_service_url",
        AsyncMock(return_value="http://service.local/resource"),
    )
    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        result = await client_module._call_with_client(
            http_client,
            "spring",
            "/resource",
            "GET",
            {},
            None,
            None,
            None,
            3,
            breaker,
            1,
        )

    assert result["data"] == {"id": 1}
    assert attempts == 3
    assert breaker.failure_count == 0


# 4xx 响应不重试只请求一次并返回 502，且不计入熔断失败
@pytest.mark.anyio
@pytest.mark.parametrize("status_code", [400, 401, 403, 404])
async def test_call_with_client_does_not_retry_4xx(
    status_code: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status_code, request=request, json={"message": "invalid"})

    monkeypatch.setattr(
        client_module,
        "_resolve_service_url",
        AsyncMock(return_value="http://service.local/resource"),
    )
    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(BusinessException) as caught:
            await client_module._call_with_client(
                http_client,
                "spring",
                "/resource",
                "GET",
                {},
                None,
                None,
                None,
                3,
                breaker,
                1,
            )

    assert caught.value.status_code == 502
    assert attempts == 1
    # 参数类错误不应打开熔断器，否则模型连续写错参数就会让整个服务被降级
    assert breaker.failure_count == 0


# 4xx 且下游返回统一错误体时，异常消息带上游说明供调用方自行调整参数
@pytest.mark.anyio
async def test_call_with_client_surfaces_downstream_error_detail_on_4xx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            request=request,
            json={"code": 400, "msg": "返回条数最大为50", "data": None},
        )

    monkeypatch.setattr(
        client_module,
        "_resolve_service_url",
        AsyncMock(return_value="http://service.local/mongo-tools/internal/query"),
    )
    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(BusinessException) as caught:
            await client_module._call_with_client(
                http_client,
                "nestjs",
                "/mongo-tools/internal/query",
                "POST",
                {},
                None,
                None,
                {"limit": 100},
                3,
                breaker,
                1,
            )

    assert caught.value.status_code == 502
    assert caught.value.message == Messages.REMOTE_SERVICE_REJECTED(
        "nestjs", 400, "返回条数最大为50"
    )


# 4xx 响应体不是统一错误结构时回落到通用文案
@pytest.mark.anyio
async def test_call_with_client_falls_back_when_4xx_body_has_no_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            request=request,
            content=b"bad request",
            headers={"content-type": "text/plain"},
        )

    monkeypatch.setattr(
        client_module,
        "_resolve_service_url",
        AsyncMock(return_value="http://service.local/resource"),
    )
    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(BusinessException) as caught:
            await client_module._call_with_client(
                http_client,
                "spring",
                "/resource",
                "GET",
                {},
                None,
                None,
                None,
                3,
                breaker,
                1,
            )

    assert caught.value.message == Messages.REMOTE_SERVICE_UNAVAILABLE("spring")


# 5xx 保持通用文案，服务端故障无需调用方调整参数
@pytest.mark.anyio
async def test_call_with_client_keeps_generic_message_on_5xx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            500,
            request=request,
            json={"code": 500, "msg": "内部异常", "data": None},
        )

    monkeypatch.setattr(
        client_module,
        "_resolve_service_url",
        AsyncMock(return_value="http://service.local/resource"),
    )
    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(BusinessException) as caught:
            await client_module._call_with_client(
                http_client,
                "spring",
                "/resource",
                "GET",
                {},
                None,
                None,
                None,
                1,
                breaker,
                1,
            )

    assert caught.value.message == Messages.REMOTE_SERVICE_UNAVAILABLE("spring")


# 熔断打开时快速失败返回 503 且不发起 HTTP 请求
@pytest.mark.anyio
async def test_open_circuit_fails_fast_without_http_request(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_mock = AsyncMock()
    http_client = AsyncMock(spec=httpx.AsyncClient)
    http_client.request = request_mock
    breaker = client_module.SimpleCircuitBreaker(1, 30)
    breaker.record_failure()

    with pytest.raises(BusinessException) as caught:
        await client_module._call_with_client(
            http_client,
            "spring",
            "/resource",
            "GET",
            {},
            None,
            None,
            None,
            3,
            breaker,
            1,
        )

    assert caught.value.status_code == 503
    request_mock.assert_not_awaited()


# 响应体业务错误码不重试只请求一次，也不计入熔断失败
@pytest.mark.anyio
async def test_business_error_is_not_retried(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(
            200, request=request, json={"code": 400, "msg": "invalid"}
        )

    monkeypatch.setattr(
        client_module,
        "_resolve_service_url",
        AsyncMock(return_value="http://service.local/resource"),
    )
    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(BusinessException):
            await client_module._call_with_client(
                http_client,
                "spring",
                "/resource",
                "GET",
                {},
                None,
                None,
                None,
                3,
                breaker,
                1,
            )

    assert attempts == 1
    assert breaker.failure_count == 0


# 5xx 属于服务端故障，计入熔断失败
@pytest.mark.anyio
async def test_call_with_client_counts_5xx_as_breaker_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, request=request, json={"code": 500, "msg": "boom"})

    monkeypatch.setattr(
        client_module,
        "_resolve_service_url",
        AsyncMock(return_value="http://service.local/resource"),
    )
    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(BusinessException):
            await client_module._call_with_client(
                http_client,
                "spring",
                "/resource",
                "GET",
                {},
                None,
                None,
                None,
                1,
                breaker,
                1,
            )

    assert breaker.failure_count == 1


@pytest.mark.anyio
async def test_call_with_client_prefers_untried_instances_on_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证单次调用重试时优先选择尚未尝试过的健康实例，2 实例 1 坏在第 2 次尝试即成功"""
    fake_nacos = SimpleNamespace(
        list_naming_instance=lambda *args, **kwargs: {
            "hosts": [
                {"ip": "10.0.0.1", "port": 8081, "healthy": True, "enabled": True},
                {"ip": "10.0.0.2", "port": 8082, "healthy": True, "enabled": True},
                {
                    "ip": "10.0.0.3",
                    "port": 8083,
                    "healthy": False,
                    "enabled": True,
                },
            ]
        }
    )
    monkeypatch.setattr(nacos_module, "client", fake_nacos)
    nacos_module._round_robin_counters["spring"] = 0
    seen_hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_hosts.append(request.url.host)
        if request.url.host == "10.0.0.1":
            return httpx.Response(503, request=request, json={"message": "busy"})
        return httpx.Response(200, request=request, json={"code": 200, "data": "ok"})

    breaker = client_module.SimpleCircuitBreaker(5, 30)
    try:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as http_client:
            result = await client_module._call_with_client(
                http_client,
                "spring",
                "/resource",
                "GET",
                {},
                None,
                None,
                None,
                3,
                breaker,
                1,
            )
    finally:
        nacos_module._round_robin_counters.pop("spring", None)

    assert result["data"] == "ok"
    assert seen_hosts == ["10.0.0.1", "10.0.0.2"]
    assert breaker.failure_count == 0


@pytest.mark.anyio
async def test_call_with_client_reuses_instances_only_after_candidates_exhausted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证重试次数多于实例数时先遍历未尝试实例，耗尽后才重访已失败实例"""
    fake_nacos = SimpleNamespace(
        list_naming_instance=lambda *args, **kwargs: {
            "hosts": [
                {"ip": "10.0.0.1", "port": 8081},
                {"ip": "10.0.0.2", "port": 8082},
            ]
        }
    )
    monkeypatch.setattr(nacos_module, "client", fake_nacos)
    nacos_module._round_robin_counters["spring"] = 0
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """记录每次请求 URL 并固定返回 503 触发重试"""
        seen_urls.append(str(request.url))
        return httpx.Response(503, request=request, json={"message": "busy"})

    breaker = client_module.SimpleCircuitBreaker(5, 30)
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(BusinessException):
            await client_module._call_with_client(
                http_client,
                "spring",
                "/resource",
                "GET",
                {},
                None,
                None,
                None,
                3,
                breaker,
                1,
            )

    assert len(seen_urls) == 3
    assert {seen_urls[0], seen_urls[1]} == {
        "http://10.0.0.1:8081/resource",
        "http://10.0.0.2:8082/resource",
    }
