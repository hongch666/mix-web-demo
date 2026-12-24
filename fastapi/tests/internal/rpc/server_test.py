from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import grpc
import pytest

from app.internal.rpc import (
    SearchInternalServicer,
    create_grpc_server,
    searchInternalPb2 as pb2,
    searchInternalPb2Grpc as pb2_grpc,
    start_grpc_server,
)
from app.core.config import load_config
from app.internal.rpc.server import InternalTokenInterceptor
from app.internal.schemas import VectorSearchEnhanceResp
import app.internal.rpc.server as server_mod


class _FakeTokenUtil:
    """只接受固定测试令牌的内部令牌工具桩"""

    def validate_internal_token(self, token: str) -> dict[str, Any]:
        """校验 token 等于预设值，否则抛出 ValueError"""
        if token != "good-token":
            raise ValueError("invalid token")
        return {"userId": -1, "serviceName": "gozero"}


class _FakeTokenHolder:
    """包装带断言记录的内部令牌工具桩"""

    def __init__(self) -> None:
        self.validate_internal_token = Mock(
            side_effect=_FakeTokenUtil().validate_internal_token
        )


def _fake_vector_service() -> Any:
    """构造返回固定向量增强结果的 Service 桩"""
    return SimpleNamespace(
        enhance=AsyncMock(
            return_value=VectorSearchEnhanceResp(
                items=[
                    {
                        "articleId": 101,
                        "vectorScore": 0.81,
                        "reason": "ok",
                        "matchedChunks": [],
                    }
                ]
            )
        )
    )


@pytest.mark.anyio
async def test_grpc_server_end_to_end_auth_and_business_flow() -> None:
    """启动真实回环 gRPC 服务端验证令牌拦截、正常 RPC 与业务错误码透传"""
    vector_service = _fake_vector_service()
    servicer = SearchInternalServicer(vector_service=vector_service)
    token_util = _FakeTokenHolder()
    server = create_grpc_server(servicer=servicer, token_util=token_util)  # type: ignore[arg-type]
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            req = pb2.EnhanceVectorRequest(keyword="gRPC", article_ids=[101])

            resp = await stub.EnhanceVector(
                req, metadata=(("internal-token", "Bearer good-token"),)
            )
            assert resp.items[0].article_id == 101
            assert resp.items[0].vector_score == pytest.approx(0.81)

            with pytest.raises(grpc.RpcError) as bad_exc:
                await stub.EnhanceVector(
                    req, metadata=(("internal-token", "bad-token"),)
                )
            assert bad_exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

            with pytest.raises(grpc.RpcError) as missing_exc:
                await stub.EnhanceVector(req)
            assert missing_exc.value.code() == grpc.StatusCode.UNAUTHENTICATED

            vector_service.enhance.side_effect = RuntimeError("engine error")
            with pytest.raises(grpc.RpcError) as internal_exc:
                await stub.EnhanceVector(
                    req, metadata=(("x-internal-token", "good-token"),)
                )
            assert internal_exc.value.code() == grpc.StatusCode.INTERNAL
    finally:
        await server.stop(grace=0)


def test_token_interceptor_extract_token_variants() -> None:
    """验证内部令牌提取兼容 Bearer 前缀、裸令牌与空值"""
    interceptor = InternalTokenInterceptor(token_util=_FakeTokenUtil())  # type: ignore[arg-type]
    assert interceptor._extract_token([("internal-token", "Bearer abc")]) == "abc"
    assert interceptor._extract_token([("X-Internal-Token", "raw")]) == "raw"
    assert interceptor._extract_token([("internal-token", "  ")]) is None
    assert interceptor._extract_token([("other", "abc")]) is None


@pytest.mark.anyio
async def test_interceptor_passthrough_when_handler_missing_or_non_unary() -> None:
    """验证无匹配 handler 或非一元调用时拦截器直接放行原始结果"""
    interceptor = InternalTokenInterceptor(token_util=_FakeTokenUtil())  # type: ignore[arg-type]

    async def none_continuation(_details: Any) -> Any:
        return None

    details = SimpleNamespace(
        invocation_metadata=[("internal-token", "bad")], method="/m"
    )
    assert await interceptor.intercept_service(none_continuation, details) is None

    sentinel_handler = SimpleNamespace(unary_unary=None)

    async def stream_continuation(_details: Any) -> Any:
        return sentinel_handler

    assert (
        await interceptor.intercept_service(stream_continuation, details)
        is sentinel_handler
    )


@pytest.mark.anyio
async def test_create_grpc_server_with_default_servicer() -> None:
    """验证默认构造 Servicer 时服务端工厂仍能创建实例"""
    server = create_grpc_server()
    assert isinstance(server, grpc.aio.Server)


@pytest.mark.anyio
async def test_start_grpc_server_binds_ephemeral_port_and_stops() -> None:
    """验证启动监听临时端口成功并可在测试结束后优雅关闭"""
    server = await start_grpc_server(
        port=0, servicer=SearchInternalServicer(vector_service=_fake_vector_service())
    )
    try:
        assert isinstance(server, grpc.aio.Server)
    finally:
        await server.stop(grace=0)


@pytest.mark.anyio
async def test_start_grpc_server_raises_when_port_bind_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证底层端口绑定返回 0 时抛出异常并关闭服务端"""
    fake_server = SimpleNamespace(
        add_insecure_port=Mock(return_value=0), stop=AsyncMock(return_value=None)
    )
    monkeypatch.setattr(server_mod, "create_grpc_server", lambda **kwargs: fake_server)

    with pytest.raises(RuntimeError, match="端口绑定失败"):
        await server_mod.start_grpc_server(port=18084)

    fake_server.stop.assert_awaited_once_with(grace=0)


@pytest.mark.anyio
async def test_servicer_registered_directly_on_grpc_server() -> None:
    """验证显式传入自定义 Servicer 到工厂函数能够正常注册并响应调用"""
    servicer = SearchInternalServicer(vector_service=_fake_vector_service())
    server = create_grpc_server(servicer=servicer, token_util=_FakeTokenUtil())  # type: ignore[arg-type]
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            resp = await stub.EnhanceVector(
                pb2.EnhanceVectorRequest(keyword="ok", article_ids=[101]),
                metadata=(("internal-token", "good-token"),),
            )
            assert resp.items[0].article_id == 101
    finally:
        await server.stop(grace=0)


def test_grpc_config_section_loaded_from_yaml() -> None:
    """验证 application.yaml 的 grpc 配置段默认值可被正确解析"""
    cfg = load_config("grpc")
    assert int(cfg["port"]) == 18084
    assert cfg["enabled"] is True
