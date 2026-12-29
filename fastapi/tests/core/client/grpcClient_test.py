import asyncio
import time
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import grpc
import grpc.aio
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from prometheus_client import REGISTRY, generate_latest

import app.core.client.grpcClient as grpc_client_mod
from app.core.base import Logger
from app.core.client import (
    GrpcChannelPool,
    GrpcClientSettings,
    GrpcInternalClient,
    GrpcTargetNotFoundError,
    get_grpc_internal_client,
    load_grpc_client_settings,
    value_to_pb,
)
from app.core.constants import HttpCode
from app.core.errors import BusinessException
from app.core.middleware import (
    get_current_session_id,
    get_current_token,
    get_current_user_id,
    get_current_username,
)
from app.core.middleware.contextMiddleware import (
    session_id_ctx_var,
    token_ctx_var,
    user_id_ctx_var,
    username_ctx_var,
)
from app.core.telemetry.instrumentation import GrpcAioInstrumentorClient
from app.internal.rpc import (
    aiPb2 as ai_pb,
    aiPb2Grpc as ai_pb_grpc,
    searchPb2 as search_pb,
    searchPb2Grpc as search_pb_grpc,
)
from app.internal.rpc.spring import userPb2 as user_pb


class _FakeRpcError(grpc.RpcError):
    """模拟带状态码与详情的 gRPC 调用异常"""

    def __init__(self, code: grpc.StatusCode, details: str) -> None:
        """保存测试状态码与错误详情文本"""
        super().__init__(details)
        self._code: grpc.StatusCode = code
        self._details: str = details

    def code(self) -> grpc.StatusCode:
        """返回预置的 gRPC 状态码"""
        return self._code

    def details(self) -> str:
        """返回预置的错误详情"""
        return self._details


class _FakeTokenUtil:
    """生成固定假内部令牌并记录调用参数的工具桩"""

    def __init__(self) -> None:
        """初始化生成记录列表"""
        self.calls: list[tuple[int, str]] = []

    def generate_internal_token(self, user_id: int, service_name: str) -> str:
        """记录参数并返回不含真实密钥的假 JWT 字符串"""
        self.calls.append((user_id, service_name))
        return f"unit-fake-jwt-{user_id}-{service_name}"


class _FakeChannel:
    """记录调用参数并按预置响应或异常返回的假 aio Channel"""

    def __init__(
        self,
        response: Any = None,
        error: BaseException | None = None,
        side_effect: Any = None,
    ) -> None:
        """初始化响应、异常与可选回调配置"""
        self.response: Any = response
        self.error: BaseException | None = error
        self.side_effect: Any = side_effect
        self.calls: list[dict[str, Any]] = []
        self.closed: bool = False

    def unary_unary(
        self,
        method: str,
        request_serializer: Any = None,
        response_deserializer: Any = None,
    ) -> Any:
        """返回记录请求与关键字的异步一元调用函数"""

        async def invoke(
            req: Any,
            timeout: float | None = None,
            metadata: Any = None,
        ) -> Any:
            """记录调用参数后返回桩响应或抛出桩异常"""
            self.calls.append(
                {
                    "method": method,
                    "req": req,
                    "timeout": timeout,
                    "metadata": metadata,
                    "request_serializer": request_serializer,
                    "response_deserializer": response_deserializer,
                }
            )
            if self.error is not None:
                raise self.error
            if self.side_effect is not None:
                return self.side_effect(req, metadata, timeout)
            return self.response

        return invoke

    async def close(self) -> None:
        """标记 Channel 已关闭"""
        self.closed = True


def _response(ids: list[int]) -> user_pb.GetUsersByIdsResponse:
    """构造包含指定用户 ID 列表的强类型响应消息"""
    return value_to_pb(
        user_pb.GetUsersByIdsResponse, {"data": [{"id": uid} for uid in ids]}
    )


def _manager(
    channel: _FakeChannel,
    target: str = "10.0.0.1:18081",
    settings: GrpcClientSettings | None = None,
) -> GrpcInternalClient:
    """构造带假连接池与假令牌的 GrpcInternalClient"""
    pool = SimpleNamespace(
        resolve_target=AsyncMock(return_value=target),
        get_channel=Mock(return_value=channel),
        close=AsyncMock(),
    )
    return GrpcInternalClient(
        pool=pool,  # type: ignore[arg-type]
        settings=settings or GrpcClientSettings(enabled=True),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
    )


def test_load_grpc_client_settings_uses_yaml_defaults() -> None:
    """验证 YAML 默认客户端配置解析为 enabled、fallback、timeout 与 access_log 默认值"""
    settings = load_grpc_client_settings(
        {
            "client": {
                "enabled": True,
                "fallback_http": True,
                "timeout": 3000,
                "access_log": True,
            }
        }
    )
    assert settings == GrpcClientSettings(
        enabled=True, fallback_http=True, timeout_ms=3000.0, access_log=True
    )


def test_load_grpc_client_settings_warns_and_uses_defaults_on_missing_or_bad_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证配置键缺失或超时非法时输出 L3 WARNING 并采用默认值"""
    warn = Mock()
    monkeypatch.setattr(Logger, "warning", warn)
    settings = load_grpc_client_settings(
        {"client": {"enabled": "false", "timeout": "not-a-number"}}
    )
    assert settings.enabled is False
    assert settings.fallback_http is True
    assert settings.timeout_ms == 30000.0
    assert settings.access_log is True
    text = "\n".join(call.args[0] for call in warn.call_args_list)
    assert "[gRPC]" in text and "fallback_http" in text and "timeout" in text


@pytest.mark.anyio
async def test_pool_resolve_target_filters_valid_grpc_instances_and_round_robins() -> (
    None
):
    """验证 Channel 池只选健康且带合法 grpc_port 的实例并做轮询与去重"""
    nacos = SimpleNamespace(
        list_naming_instance=Mock(
            return_value={
                "hosts": [
                    {
                        "ip": "10.0.0.2",
                        "healthy": True,
                        "enable": True,
                        "metadata": {"grpc_port": "18082"},
                    },
                    {
                        "ip": "10.0.0.1",
                        "healthy": True,
                        "metadata": {"grpc_port": 18081},
                    },
                    {
                        "ip": "10.0.0.1",
                        "healthy": True,
                        "metadata": {"grpc_port": "18081"},
                    },
                    {
                        "ip": "10.0.0.3",
                        "healthy": False,
                        "metadata": {"grpc_port": 18083},
                    },
                    {
                        "ip": "10.0.0.4",
                        "enable": False,
                        "metadata": {"grpc_port": 18084},
                    },
                    {
                        "ip": "10.0.0.5",
                        "metadata": {"grpc_port": 70000},
                    },
                    {"ip": "10.0.0.6", "metadata": {"port": 8080}},
                ]
            }
        )
    )
    pool = GrpcChannelPool(nacos_client=nacos, group_name="TEST_GROUP")
    first = await pool.resolve_target("spring")
    second = await pool.resolve_target("spring")
    third = await pool.resolve_target("spring")

    assert {first, second} == {"10.0.0.1:18081", "10.0.0.2:18082"}
    assert third == first
    assert nacos.list_naming_instance.call_args.kwargs["group_name"] == "TEST_GROUP"


@pytest.mark.anyio
async def test_pool_resolve_target_raises_not_found_on_empty_or_nacos_error() -> None:
    """验证无合法 grpc_port 实例或 Nacos 异常时抛 GrpcTargetNotFoundError"""
    empty_nacos = SimpleNamespace(list_naming_instance=Mock(return_value={"hosts": []}))
    pool = GrpcChannelPool(nacos_client=empty_nacos)
    with pytest.raises(GrpcTargetNotFoundError):
        await pool.resolve_target("spring")

    err_nacos = SimpleNamespace(
        list_naming_instance=Mock(side_effect=RuntimeError("nacos down"))
    )
    pool2 = GrpcChannelPool(nacos_client=err_nacos)
    with pytest.raises(GrpcTargetNotFoundError):
        await pool2.resolve_target("spring")


@pytest.mark.anyio
async def test_pool_channel_reuse_and_close_all(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 Channel 按 target 缓存复用并在 close 时全部关闭且容忍单个关闭异常"""
    c1 = _FakeChannel()
    c2 = _FakeChannel()
    factory = Mock(side_effect=[c1, c2])
    pool = GrpcChannelPool(nacos_client=SimpleNamespace(), channel_factory=factory)

    assert pool.get_channel("a:1") is pool.get_channel("a:1")
    assert pool.get_channel("b:1") is pool.get_channel("b:1")
    assert factory.call_count == 2

    async def bad_close() -> None:
        """模拟单个 Channel 关闭失败"""
        raise RuntimeError("close failed")

    monkeypatch.setattr(Logger, "warning", Mock())
    monkeypatch.setattr(c1, "close", bad_close)
    await pool.close()

    assert c2.closed is True
    assert pool._channels == {}


@pytest.mark.anyio
async def test_call_success_injects_metadata_timeout_and_l5_log(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证成功 gRPC 调用返回解析 data、注入内部令牌与用户头并打印 L5 日志且不泄露 token"""
    channel = _FakeChannel(_response([1, 2]))
    token_util = _FakeTokenUtil()
    info = Mock()
    monkeypatch.setattr(Logger, "info", info)
    pool = SimpleNamespace(
        resolve_target=AsyncMock(return_value="10.0.0.1:18081"),
        get_channel=Mock(return_value=channel),
    )
    client = GrpcInternalClient(
        pool=pool,  # type: ignore[arg-type]
        settings=GrpcClientSettings(
            enabled=True, fallback_http=True, timeout_ms=2500, access_log=True
        ),
        token_util=token_util,  # type: ignore[arg-type]
    )

    t_user = user_id_ctx_var.set(42)
    t_name = username_ctx_var.set("tester")
    t_sess = session_id_ctx_var.set("sess-1")
    t_tok = token_ctx_var.set("unit-test-user-token")
    try:
        result = await client.call(
            "spring",
            "/spring.user.UserInternalService/GetUsersByIds",
            user_pb.GetUsersByIdsRequest(body={"ids": [1, 2]}),
            idempotent=True,
            timeout_seconds=None,
            fallback_http=AsyncMock(),
            fallback_path="POST /users/internal/batch",
        )
    finally:
        user_id_ctx_var.reset(t_user)
        username_ctx_var.reset(t_name)
        session_id_ctx_var.reset(t_sess)
        token_ctx_var.reset(t_tok)

    assert [item["id"] for item in result] == [1, 2]
    md = dict(channel.calls[0]["metadata"])
    assert md["internal-token"] == "Bearer unit-fake-jwt-42-fastapi"
    assert md["x-user-id"] == "42"
    assert md["x-username"] == "tester"
    assert md["x-session-id"] == "sess-1"
    assert md["authorization"] == "Bearer unit-test-user-token"
    assert "traceparent" not in md
    assert channel.calls[0]["timeout"] == pytest.approx(2.5)
    assert channel.calls[0]["request_serializer"] is not None
    assert (
        channel.calls[0]["request_serializer"](channel.calls[0]["req"])
        == channel.calls[0]["req"].SerializeToString()
    )

    info_logs = "\n".join(call.args[0] for call in info.call_args_list)
    assert (
        "[gRPC] client path=/spring.user.UserInternalService/GetUsersByIds" in info_logs
    )
    assert "target=10.0.0.1:18081" in info_logs
    assert "status=OK items=2" in info_logs
    assert "duration=" in info_logs
    assert "unit-fake-jwt" not in info_logs
    assert "unit-test-user-token" not in info_logs


@pytest.mark.anyio
async def test_call_system_user_id_defaults_to_minus_one_and_access_log_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证无登录用户时内部令牌 userId 为 -1 且 access_log=False 时不打成功日志"""
    channel = _FakeChannel(user_pb.GetAllAiUsersResponse())
    token_util = _FakeTokenUtil()
    info = Mock()
    monkeypatch.setattr(Logger, "info", info)
    client = GrpcInternalClient(
        pool=SimpleNamespace(  # type: ignore[arg-type]
            resolve_target=AsyncMock(return_value="10.0.0.1:18081"),
            get_channel=Mock(return_value=channel),
        ),
        settings=GrpcClientSettings(enabled=True, access_log=False),
        token_util=token_util,  # type: ignore[arg-type]
    )

    t_user = user_id_ctx_var.set(0)
    try:
        result = await client.call(
            "spring",
            "/spring.user.UserInternalService/GetAllAiUsers",
            user_pb.GetAllAiUsersRequest(),
            idempotent=True,
        )
    finally:
        user_id_ctx_var.reset(t_user)

    assert result is None
    assert token_util.calls[-1][0] == -1
    assert channel.calls[0]["timeout"] == pytest.approx(30.0)
    assert not [c for c in info.call_args_list if "status=OK" in str(c)]


@pytest.mark.anyio
async def test_call_disabled_uses_http_fallback_directly() -> None:
    """验证 enabled=False 时直接执行 HTTP 兜底函数"""
    fallback = AsyncMock(return_value=[{"id": 9}])
    client = GrpcInternalClient(
        pool=SimpleNamespace(resolve_target=AsyncMock()),  # type: ignore[arg-type]
        settings=GrpcClientSettings(enabled=False),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
    )
    result = await client.call(
        "spring",
        "/m",
        user_pb.GetUsersByIdsRequest(),
        user_pb.GetUsersByIdsResponse,
        idempotent=True,
        fallback_http=fallback,
    )
    assert result == [{"id": 9}]
    fallback.assert_awaited_once()


@pytest.mark.anyio
async def test_call_addressing_failure_fallback_for_read_and_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证寻址未发出请求时只读与非幂等写均允许回退 HTTP（reason=discovery_not_found），无兜底函数时抛 503"""
    warn = Mock()
    monkeypatch.setattr(Logger, "warning", warn)
    monkeypatch.setattr(Logger, "error", Mock())
    fallback = AsyncMock(return_value=[{"id": 7}])
    client = _manager(_FakeChannel())
    client._pool.resolve_target.side_effect = GrpcTargetNotFoundError(  # type: ignore[attr-defined]
        "无实例"
    )

    result = await client.call(
        "spring",
        "/spring.user.UserInternalService/GetUsersByIds",
        user_pb.GetUsersByIdsRequest(),
        user_pb.GetUsersByIdsResponse,
        idempotent=True,
        fallback_http=fallback,
        fallback_path="POST /users/internal/batch",
    )
    assert result == [{"id": 7}]
    warn_text = "\n".join(c.args[0] for c in warn.call_args_list)
    assert "target=none" in warn_text
    assert "reason=discovery_not_found" in warn_text
    assert "fallbackPath=POST /users/internal/batch" in warn_text
    assert "result=success" in warn_text

    write_fallback = AsyncMock(return_value={"written": True})
    write_result = await client.call(
        "spring",
        "/spring.user.UserInternalService/CreateAiUser",
        user_pb.GetUsersByIdsRequest(),
        user_pb.GetUsersByIdsResponse,
        idempotent=False,
        fallback_http=write_fallback,
    )
    assert write_result == {"written": True}
    write_fallback.assert_awaited_once()

    with pytest.raises(BusinessException) as exc_info:
        await client.call(
            "spring",
            "/spring.user.UserInternalService/CreateAiUser",
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=False,
        )
    assert exc_info.value.status_code == 503


@pytest.mark.anyio
@pytest.mark.parametrize(
    "code",
    [
        grpc.StatusCode.UNAVAILABLE,
        grpc.StatusCode.DEADLINE_EXCEEDED,
        grpc.StatusCode.RESOURCE_EXHAUSTED,
    ],
)
async def test_call_transient_read_errors_fallback_http(
    code: grpc.StatusCode, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证只读接口在 UNAVAILABLE 与 DEADLINE_EXCEEDED 下回退 HTTP 并记 L7 WARNING 与 L8"""
    warn = Mock()
    error = Mock()
    monkeypatch.setattr(Logger, "warning", warn)
    monkeypatch.setattr(Logger, "error", error)
    fallback = AsyncMock(return_value={"ok": True})
    client = _manager(_FakeChannel(error=_FakeRpcError(code, "downstream unavailable")))

    result = await client.call(
        "spring",
        "/spring.article.ArticleInternalService/GetArticlesByIds",
        user_pb.GetUsersByIdsRequest(),
        user_pb.GetUsersByIdsResponse,
        idempotent=True,
        timeout_seconds=0.8,
        fallback_http=fallback,
        fallback_path="POST /articles/internal/batch",
    )
    assert result == {"ok": True}
    assert client._pool.get_channel.call_args[0][0] == "10.0.0.1:18081"  # type: ignore[attr-defined]
    fallback.assert_awaited_once()
    warn_text = "\n".join(c.args[0] for c in warn.call_args_list)
    assert "code=" + code.name in warn_text
    assert "fallbackPath=POST /articles/internal/batch" in warn_text
    error.assert_not_called()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("code", "details", "expected_status"),
    [
        (grpc.StatusCode.NOT_FOUND, "[404] 文章不存在", 404),
        (grpc.StatusCode.INVALID_ARGUMENT, "[400] 参数错误", 400),
        (grpc.StatusCode.PERMISSION_DENIED, "[403] 禁止访问", 403),
        (grpc.StatusCode.ALREADY_EXISTS, "[409] 已存在", 409),
        (grpc.StatusCode.FAILED_PRECONDITION, "", 422),
        (grpc.StatusCode.INTERNAL, "[500] 内部错误", 500),
    ],
)
async def test_call_business_errors_never_fallback(
    code: grpc.StatusCode,
    details: str,
    expected_status: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证业务 4xx 与 INTERNAL 错误即使只读接口也不回退 HTTP，并按详情或 code 映射状态码"""
    error_log = Mock()
    monkeypatch.setattr(Logger, "error", error_log)
    fallback = AsyncMock(return_value=[])
    client = _manager(_FakeChannel(error=_FakeRpcError(code, details)))

    with pytest.raises(BusinessException) as exc_info:
        await client.call(
            "spring",
            "/spring.article.ArticleInternalService/GetArticlesByIds",
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=True,
            fallback_http=fallback,
            fallback_path="POST /articles/internal/batch",
        )
    assert exc_info.value.status_code == expected_status
    fallback.assert_not_awaited()
    error_text = "\n".join(c.args[0] for c in error_log.call_args_list)
    assert code.name in error_text
    assert "fallback=none" in error_text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "code",
    [
        grpc.StatusCode.UNAVAILABLE,
        grpc.StatusCode.DEADLINE_EXCEEDED,
        grpc.StatusCode.RESOURCE_EXHAUSTED,
    ],
)
async def test_call_non_idempotent_transient_failure_never_fallback(
    code: grpc.StatusCode, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证非幂等写接口遇到 UNAVAILABLE、DEADLINE_EXCEEDED 或 RESOURCE_EXHAUSTED 也绝不回退 HTTP"""
    monkeypatch.setattr(Logger, "warning", Mock())
    monkeypatch.setattr(Logger, "error", Mock())
    fallback = AsyncMock(return_value={})
    client = _manager(_FakeChannel(error=_FakeRpcError(code, "conn reset")))
    with pytest.raises(BusinessException):
        await client.call(
            "spring",
            "/spring.user.UserInternalService/UpdateAiUser",
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=False,
            fallback_http=fallback,
        )
    fallback.assert_not_awaited()


@pytest.mark.anyio
async def test_call_fallback_failure_logs_l8_error_and_reraises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 HTTP 回退本身失败时记 L8 ERROR 并原样抛出回退异常"""
    error_log = Mock()
    monkeypatch.setattr(Logger, "error", error_log)
    monkeypatch.setattr(Logger, "warning", Mock())
    fallback = AsyncMock(side_effect=RuntimeError("http fallback boom"))
    client = _manager(
        _FakeChannel(error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "gRPC down"))
    )

    with pytest.raises(RuntimeError, match="http fallback boom"):
        await client.call(
            "spring",
            "/spring.article.ArticleInternalService/GetArticlesByIds",
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=True,
            fallback_http=fallback,
            fallback_path="POST /articles/internal/batch",
        )
    text = "\n".join(c.args[0] for c in error_log.call_args_list)
    assert "fallback failed" in text and "result=RuntimeError" in text


@pytest.mark.anyio
async def test_close_delegates_to_pool() -> None:
    """验证 GrpcInternalClient.close 委托底层连接池释放 Channel"""
    client = _manager(_FakeChannel())
    await client.close()
    client._pool.close.assert_awaited_once()  # type: ignore[attr-defined]


def test_get_grpc_internal_client_is_cached_singleton(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 get_grpc_internal_client 工厂缓存单例且不受测试环境 enabled 影响构造"""
    get_grpc_internal_client.cache_clear()
    try:
        a = get_grpc_internal_client()
        b = get_grpc_internal_client()
        assert a is b
        assert get_current_user_id() is None
        assert get_current_token() is None
        assert get_current_session_id() is None
        assert get_current_username() is None
    finally:
        get_grpc_internal_client.cache_clear()


@pytest.mark.anyio
async def test_grpc_client_real_loopback_call_serializes_and_propagates_otel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """在回环真实 grpc.aio 服务端上验证 GrpcInternalClient 通用序列化、metadata 与 OTel traceparent 注入"""
    exporter = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(exporter))
    received_md: dict[str, str] = {}
    received_count: list[int] = []

    class _Server(search_pb_grpc.SearchInternalServiceServicer):
        """模拟下游搜索接口读取入站 metadata 并返回脚本响应"""

        async def GetSearchScript(
            self,
            request: search_pb.GetSearchScriptRequest,
            context: grpc.aio.ServicerContext,
        ) -> search_pb.GetSearchScriptResponse:
            """记录服务端收到的 metadata 并返回脚本响应"""
            for k, v in context.invocation_metadata() or ():
                received_md[str(k)] = str(v)
            received_count.append(1)
            return search_pb.GetSearchScriptResponse(
                data=search_pb.SearchScriptResponse(es_script="loopback_ok")
            )

    server = grpc.aio.server()
    search_pb_grpc.add_SearchInternalServiceServicer_to_server(_Server(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()

    client_instr = GrpcAioInstrumentorClient()
    client_instr.instrument(tracer_provider=tp)
    fake_token = _FakeTokenUtil()
    try:
        pool = GrpcChannelPool(nacos_client=SimpleNamespace())  # type: ignore[arg-type]
        pool.resolve_target = AsyncMock(return_value=f"127.0.0.1:{port}")  # type: ignore[method-assign]
        client = GrpcInternalClient(
            pool=pool,
            settings=GrpcClientSettings(enabled=True, access_log=False),
            token_util=fake_token,  # type: ignore[arg-type]
        )
        try:
            result = await client.call(
                "fastapi",
                "/fastapi.search.SearchInternalService/GetSearchScript",
                search_pb.GetSearchScriptRequest(),
                idempotent=False,
            )
        finally:
            await client.close()
    finally:
        client_instr.uninstrument()
        await server.stop(grace=0)

    assert result == {"es_script": "loopback_ok"}
    assert received_count == [1]
    assert received_md["internal-token"].startswith("Bearer unit-fake-jwt-")
    assert "traceparent" in received_md
    assert len(received_md["traceparent"].split("-")[1]) == 32
    spans = exporter.get_finished_spans()
    assert any(s.kind.name == "CLIENT" for s in spans)


@pytest.mark.anyio
async def test_grpc_client_loopback_parses_typed_message_response_data() -> None:
    """在真实回环 gRPC 通道上验证强类型响应消息经序列化后被解析为业务 data 字典"""

    class _AiServer(ai_pb_grpc.AiInternalServiceServicer):
        """返回固定强类型用户 ID 列表的模拟 AI 服务"""

        async def GetConfiguredUserIds(
            self, request: Any, context: grpc.aio.ServicerContext
        ) -> Any:
            """忽略入参返回固定列表响应"""
            return ai_pb.GetConfiguredUserIdsResponse(data=[11, 22, 33])

    server = grpc.aio.server()
    ai_pb_grpc.add_AiInternalServiceServicer_to_server(_AiServer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        pool = GrpcChannelPool(nacos_client=SimpleNamespace())  # type: ignore[arg-type]
        pool.resolve_target = AsyncMock(return_value=f"127.0.0.1:{port}")  # type: ignore[method-assign]
        client = GrpcInternalClient(
            pool=pool,
            settings=GrpcClientSettings(enabled=True, access_log=False),
            token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
        )
        try:
            result = await client.call(
                "fastapi",
                "/fastapi.ai.AiInternalService/GetConfiguredUserIds",
                ai_pb.GetConfiguredUserIdsRequest(),
                idempotent=True,
            )
        finally:
            await client.close()
    finally:
        await server.stop(grace=0)

    assert result == [11, 22, 33]


def _metric_val(name: str, labels: dict[str, str]) -> float:
    """读取 Prometheus 指定指标的样本值，缺失时返回 0"""
    value = REGISTRY.get_sample_value(name, labels)
    return float(value) if value is not None else 0.0


def test_pool_default_channel_options_and_small_helpers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证默认明文 Channel 携带 32 MiB 收发上限配置且各类配置辅助函数分支正确"""
    fake_channel = _FakeChannel()
    factory = Mock(return_value=fake_channel)
    monkeypatch.setattr(grpc_client_mod.grpc.aio, "insecure_channel", factory)
    pool = GrpcChannelPool(nacos_client=SimpleNamespace())
    ch = pool.get_channel("10.0.0.9:18081")
    assert ch is fake_channel
    opts = dict(factory.call_args.kwargs["options"])
    assert opts["grpc.max_send_message_length"] == 32 * 1024 * 1024
    assert opts["grpc.max_receive_message_length"] == 32 * 1024 * 1024

    assert grpc_client_mod._as_bool("YES", False) is True
    assert grpc_client_mod._as_bool("off", True) is False
    assert grpc_client_mod._as_bool(1, False) is True
    assert grpc_client_mod._as_bool("unknown", True) is True
    assert grpc_client_mod._flag_enabled(None) is True
    assert grpc_client_mod._flag_enabled("FALSE") is False
    assert grpc_client_mod._flag_enabled("on") is True
    assert grpc_client_mod._response_items_count(None) == 0
    assert grpc_client_mod._response_items_count([1, 2]) == 2
    assert grpc_client_mod._response_items_count({"list": [1, 2, 3]}) == 3
    assert grpc_client_mod._response_items_count({"x": 1}) == 1


@pytest.mark.anyio
async def test_pool_target_cache_hit_concurrent_refresh_and_stale_eviction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 5 秒内缓存命中不重复查 Nacos、并发过期只查一次并关闭淘汰消失实例的旧 Channel"""
    clock = [1000.0]
    monkeypatch.setattr(
        grpc_client_mod,
        "time",
        SimpleNamespace(monotonic=lambda: clock[0], perf_counter=time.perf_counter),
    )
    hosts_state: list[Any] = [
        {
            "ip": "10.0.0.1",
            "healthy": True,
            "metadata": {"grpc_port": "18081"},
        },
        {
            "ip": "10.0.0.2",
            "healthy": True,
            "metadata": {"grpc_port": "18081"},
        },
    ]
    nacos = SimpleNamespace(
        list_naming_instance=Mock(side_effect=lambda *a, **kw: {"hosts": hosts_state})
    )
    channels: dict[str, _FakeChannel] = {}

    def make_channel(target: str) -> _FakeChannel:
        """按 target 创建并登记假 Channel"""
        ch = _FakeChannel()
        channels[target] = ch
        return ch

    pool = GrpcChannelPool(nacos_client=nacos, channel_factory=make_channel)
    first = await pool.resolve_target("spring")
    pool.get_channel("10.0.0.1:18081")
    pool.get_channel("10.0.0.2:18081")
    assert first in ("10.0.0.1:18081", "10.0.0.2:18081")
    assert nacos.list_naming_instance.call_count == 1

    second = await pool.resolve_target("spring")
    assert {first, second} == {"10.0.0.1:18081", "10.0.0.2:18081"}
    assert nacos.list_naming_instance.call_count == 1

    clock[0] += 6.0
    hosts_state[:] = [
        {
            "ip": "10.0.0.2",
            "healthy": True,
            "metadata": {"grpc_port": "18081"},
        },
        "not-a-dict",
        {"ip": "", "metadata": {"grpc_port": 18081}},
        {"ip": "10.0.0.8", "healthy": "no", "metadata": {"grpc_port": 18081}},
    ]
    results = await asyncio.gather(*(pool.resolve_target("spring") for _ in range(5)))
    assert set(results) == {"10.0.0.2:18081"}
    assert nacos.list_naming_instance.call_count == 2
    assert channels["10.0.0.1:18081"].closed is True
    assert channels["10.0.0.2:18081"].closed is False
    assert "10.0.0.1:18081" not in pool._channels
    assert "10.0.0.2:18081" in pool._channels

    clock[0] += 6.0
    hosts_state.clear()
    with pytest.raises(GrpcTargetNotFoundError):
        await pool.resolve_target("spring")
    assert channels["10.0.0.2:18081"].closed is True
    assert pool._channels == {}
    await pool.close()
    assert pool._targets_cache == {}


@pytest.mark.anyio
async def test_call_disabled_without_fallback_and_non_rpc_error_and_infer_type() -> (
    None
):
    """验证关闭 gRPC 无 HTTP 兜底抛 502、非 RpcError 原样抛出并记指标、响应类型缓存与非 Request 名称推导"""
    disabled = GrpcInternalClient(
        pool=SimpleNamespace(),  # type: ignore[arg-type]
        settings=GrpcClientSettings(enabled=False),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
    )
    with pytest.raises(BusinessException) as exc_info:
        await disabled.call(
            "spring",
            "/m",
            user_pb.GetUsersByIdsRequest(),
            idempotent=False,
        )
    assert exc_info.value.status_code == 502

    bad_client = _manager(_FakeChannel(error=ValueError("payload bad")))
    with pytest.raises(ValueError, match="payload bad"):
        await bad_client.call(
            "spring",
            "/spring.user.UserInternalService/GetUsersByIds",
            user_pb.GetUsersByIdsRequest(),
            idempotent=False,
        )
    assert bad_client.pool is not None

    req = user_pb.GetUsersByIdsRequest()
    cls1 = GrpcInternalClient._infer_response_type(req)
    cls2 = GrpcInternalClient._infer_response_type(req)
    assert cls1 is cls2 is user_pb.GetUsersByIdsResponse
    same_cls = GrpcInternalClient._infer_response_type(user_pb.GetUsersByIdsResponse())
    assert same_cls is user_pb.GetUsersByIdsResponse


@pytest.mark.anyio
async def test_metadata_non_ascii_control_filter_and_token_failure_alignment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证非 ASCII 与 CR/LF 过滤省略并告警不泄露原值，内部令牌签发异常记错后继续调用对齐 HTTP 401 语义"""
    warn = Mock()
    error_log = Mock()
    monkeypatch.setattr(Logger, "warning", warn)
    monkeypatch.setattr(Logger, "error", error_log)
    monkeypatch.setattr(
        grpc_client_mod, "load_config", lambda key: {"service_name": "fastapi"}
    )

    t_name = username_ctx_var.set("张三alice\r\n")
    t_sess = session_id_ctx_var.set("纯中文会话")
    t_tok = token_ctx_var.set("ab中cd")
    t_user = user_id_ctx_var.set(9)
    try:
        bad_token_util = SimpleNamespace(
            generate_internal_token=Mock(side_effect=RuntimeError("sign boom"))
        )
        client = GrpcInternalClient(
            pool=SimpleNamespace(  # type: ignore[arg-type]
                resolve_target=AsyncMock(return_value="10.0.0.1:18081"),
                get_channel=Mock(
                    return_value=_FakeChannel(user_pb.GetAllAiUsersResponse())
                ),
            ),
            settings=GrpcClientSettings(enabled=True, access_log=False),
            token_util=bad_token_util,  # type: ignore[arg-type]
        )
        md = dict(client._build_metadata())
        assert "internal-token" not in md
        assert md["x-username"] == "alice"
        assert "\r" not in str(md) and "\n" not in str(md)
        assert "x-session-id" not in md
        assert md["authorization"] == "Bearer abcd"
        assert md["x-user-id"] == "9"

        result = await client.call(
            "spring",
            "/spring.user.UserInternalService/GetAllAiUsers",
            user_pb.GetAllAiUsersRequest(),
            idempotent=True,
        )
        assert result is None
    finally:
        username_ctx_var.reset(t_name)
        session_id_ctx_var.reset(t_sess)
        token_ctx_var.reset(t_tok)
        user_id_ctx_var.reset(t_user)

    warn_text = "\n".join(str(c.args[0]) for c in warn.call_args_list)
    assert "x-session-id" in warn_text
    assert "纯中文会话" not in warn_text and "ab中cd" not in warn_text
    err_text = "\n".join(str(c.args[0]) for c in error_log.call_args_list)
    assert "生成内部令牌失败" in err_text and "internal-token" in err_text

    pure_token_md_client = GrpcInternalClient(
        pool=SimpleNamespace(),  # type: ignore[arg-type]
        settings=GrpcClientSettings(enabled=True),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
    )
    lazy_fake = _FakeTokenUtil()
    monkeypatch.setattr(
        grpc_client_mod, "InternalTokenUtil", Mock(return_value=lazy_fake)
    )
    lazy_client = GrpcInternalClient(
        pool=SimpleNamespace(),  # type: ignore[arg-type]
        settings=GrpcClientSettings(enabled=True),
        token_util=None,
    )
    lazy_md = dict(lazy_client._build_metadata())
    assert "internal-token" in lazy_md
    assert pure_token_md_client.pool is not None

    t_pure_tok = token_ctx_var.set("纯中文令牌")
    try:
        md2 = dict(pure_token_md_client._build_metadata())
        assert "authorization" not in md2
    finally:
        token_ctx_var.reset(t_pure_tok)


@pytest.mark.anyio
async def test_grpc_client_metrics_record_success_failure_and_fallback_labels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 gRPC 客户端成功、RPC 失败回退与寻址失败回退时专属指标及 client_requests method=gRPC 指标同步打点"""
    monkeypatch.setattr(Logger, "warning", Mock())
    monkeypatch.setattr(Logger, "error", Mock())
    monkeypatch.setattr(Logger, "info", Mock())
    method = "/spring.user.UserInternalService/GetUsersByIds"

    def ok_labels(outcome: str, code: str) -> tuple[dict[str, str], dict[str, str]]:
        """构造客户端告警指标与专属指标各自的合法标签组合"""
        c_labels = {"target_service": "spring", "method": "gRPC", "outcome": outcome}
        g_labels = {
            "target_service": "spring",
            "rpc_method": method,
            "grpc_code": code,
        }
        return c_labels, g_labels

    # 成功尝试
    c_ok, g_ok = ok_labels("success", "ok")
    before_c_ok = _metric_val("mix_client_requests_total", c_ok)
    before_g_ok = _metric_val("mix_grpc_client_requests_total", g_ok)
    client = _manager(_FakeChannel(_response([1])))
    assert (
        await client.call(
            "spring", method, user_pb.GetUsersByIdsRequest(), idempotent=True
        )
        is not None
    )
    assert _metric_val("mix_client_requests_total", c_ok) == before_c_ok + 1
    assert _metric_val("mix_grpc_client_requests_total", g_ok) == before_g_ok + 1

    # 只读 UNAVAILABLE 回退 HTTP 成功，本次 gRPC 尝试仍记 failure 与 unavailable 并记 fallback
    c_fail, g_unavail = ok_labels("failure", "unavailable")
    fb_labels = {"target_service": "spring", "rpc_method": method}
    before_c_fail = _metric_val("mix_client_requests_total", c_fail)
    before_g_unavail = _metric_val("mix_grpc_client_requests_total", g_unavail)
    before_fb = _metric_val("mix_grpc_fallback_total", fb_labels)
    fallback = AsyncMock(return_value=["http-ok"])
    fail_client = _manager(
        _FakeChannel(error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down"))
    )
    res = await fail_client.call(
        "spring",
        method,
        user_pb.GetUsersByIdsRequest(),
        idempotent=True,
        fallback_http=fallback,
    )
    assert res == ["http-ok"]
    assert _metric_val("mix_client_requests_total", c_fail) == before_c_fail + 1
    assert _metric_val("mix_grpc_client_requests_total", g_unavail) == (
        before_g_unavail + 1
    )
    assert _metric_val("mix_grpc_fallback_total", fb_labels) == before_fb + 1

    # 寻址失败回退记 unavailable 与 fallback
    before_disc_fb = _metric_val("mix_grpc_fallback_total", fb_labels)
    disc_client = _manager(_FakeChannel())
    disc_client._pool.resolve_target.side_effect = GrpcTargetNotFoundError("none")  # type: ignore[attr-defined]
    assert await disc_client.call(
        "spring",
        method,
        user_pb.GetUsersByIdsRequest(),
        idempotent=False,
        fallback_http=AsyncMock(return_value={"ok": 1}),
    ) == {"ok": 1}
    assert _metric_val("mix_grpc_fallback_total", fb_labels) == before_disc_fb + 1
    assert _metric_val("mix_grpc_client_requests_total", g_unavail) >= (
        before_g_unavail + 2
    )
    exported = generate_latest(REGISTRY).decode("utf-8")
    assert 'method="gRPC"' in exported
    assert "mix_grpc_client_requests_total{" in exported


@pytest.mark.anyio
async def test_grpc_settings_and_channel_pool_use_max_message_size_from_yaml(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证客户端设置读取 yaml max_message_size 并应用到新建 Channel options"""
    monkeypatch.setattr(
        "app.core.client.grpcClient.load_config",
        lambda key: {"client": {"max_message_size": 12345678}} if key == "grpc" else {},
    )
    settings = load_grpc_client_settings()
    assert settings.max_message_size == 12345678

    fake_ch = SimpleNamespace(close=AsyncMock(return_value=None))
    insecure = Mock(return_value=fake_ch)
    monkeypatch.setattr(
        "app.core.client.grpcClient.grpc.aio.insecure_channel", insecure
    )
    pool = GrpcChannelPool(nacos_client=SimpleNamespace())
    try:
        pool.get_channel("127.0.0.1:18081")
    finally:
        await pool.close()

    opts = insecure.call_args.kwargs["options"]
    assert ("grpc.max_receive_message_length", 12345678) in opts
    assert ("grpc.max_send_message_length", 12345678) in opts


def _multi_target_client(
    channels: dict[str, _FakeChannel],
    fallback_http_enabled: bool = True,
) -> tuple[GrpcInternalClient, dict[str, str]]:
    """按目标地址构造两个健康 gRPC 实例的真实连接池与客户端，返回客户端与排序后的目标映射"""
    targets: list[str] = sorted(channels)
    labels: dict[str, str] = {"first": targets[0], "second": targets[1]}
    hosts: list[dict[str, Any]] = [
        {
            "ip": target.split(":")[0],
            "healthy": True,
            "enabled": True,
            "metadata": {"grpc_port": target.split(":")[1]},
        }
        for target in targets
    ]
    nacos = SimpleNamespace(list_naming_instance=Mock(return_value={"hosts": hosts}))
    pool = GrpcChannelPool(
        nacos_client=nacos,
        group_name="TEST_GROUP",
        channel_factory=lambda target: channels[target],
    )
    client = GrpcInternalClient(
        pool=pool,
        settings=GrpcClientSettings(
            enabled=True,
            fallback_http=fallback_http_enabled,
            access_log=False,
        ),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
    )
    return client, labels


@pytest.mark.anyio
@pytest.mark.parametrize(
    "code",
    [
        grpc.StatusCode.UNAVAILABLE,
        grpc.StatusCode.DEADLINE_EXCEEDED,
        grpc.StatusCode.RESOURCE_EXHAUSTED,
    ],
)
async def test_call_idempotent_transient_error_switches_target_without_http_fallback(
    code: grpc.StatusCode, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证幂等调用首目标瞬时错误后切换第二目标成功，且跨目标重试不依赖也不触发 HTTP 回退"""
    monkeypatch.setattr(Logger, "warning", Mock())
    fallback_http_enabled = code != grpc.StatusCode.DEADLINE_EXCEEDED
    ch_first = _FakeChannel(error=_FakeRpcError(code, "first target down"))
    ch_second = _FakeChannel(_response([2]))
    client, labels = _multi_target_client(
        {"10.0.0.1:18081": ch_first, "10.0.0.2:18081": ch_second},
        fallback_http_enabled=fallback_http_enabled,
    )
    method = "/spring.user.UserInternalService/GetUsersByIds"
    fallback = AsyncMock(return_value=[{"id": 99}])
    before_fb = _metric_val(
        "mix_grpc_fallback_total",
        {"target_service": "spring", "rpc_method": method},
    )

    try:
        result = await client.call(
            "spring",
            method,
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=True,
            fallback_http=fallback,
        )
    finally:
        await client.pool.close()

    assert [item["id"] for item in result] == [2]
    assert len(ch_first.calls) == 1
    assert len(ch_second.calls) == 1
    fallback.assert_not_awaited()
    assert labels["first"] == "10.0.0.1:18081"
    assert labels["second"] == "10.0.0.2:18081"
    assert (
        _metric_val(
            "mix_grpc_fallback_total",
            {"target_service": "spring", "rpc_method": method},
        )
        == before_fb
    )


@pytest.mark.anyio
async def test_call_non_idempotent_failure_never_switches_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证非幂等写首目标瞬时失败时既不切换目标也不回退 HTTP"""
    monkeypatch.setattr(Logger, "warning", Mock())
    ch_first = _FakeChannel(error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down"))
    ch_second = _FakeChannel(_response([2]))
    client, _ = _multi_target_client(
        {"10.0.0.1:18081": ch_first, "10.0.0.2:18081": ch_second}
    )
    fallback = AsyncMock(return_value=[{"id": 99}])

    try:
        with pytest.raises(BusinessException) as exc_info:
            await client.call(
                "spring",
                "/spring.user.UserInternalService/UpdateAiUser",
                user_pb.GetUsersByIdsRequest(),
                user_pb.GetUsersByIdsResponse,
                idempotent=False,
                fallback_http=fallback,
            )
    finally:
        await client.pool.close()

    assert exc_info.value.status_code == HttpCode.SERVICE_UNAVAILABLE
    assert len(ch_first.calls) == 1
    assert ch_second.calls == []
    fallback.assert_not_awaited()


@pytest.mark.anyio
async def test_call_all_targets_failed_idempotent_falls_back_http_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证幂等调用所有候选目标均瞬时失败后只回退 HTTP 一次且只累加一次回退指标"""
    monkeypatch.setattr(Logger, "warning", Mock())
    ch_first = _FakeChannel(error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down-a"))
    ch_second = _FakeChannel(error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down-b"))
    client, _ = _multi_target_client(
        {"10.0.0.1:18081": ch_first, "10.0.0.2:18081": ch_second}
    )
    method = "/spring.user.UserInternalService/GetUsersByIds"
    fallback = AsyncMock(return_value=[{"via": "http"}])
    fb_labels = {"target_service": "spring", "rpc_method": method}
    fail_labels = {
        "target_service": "spring",
        "rpc_method": method,
        "grpc_code": "unavailable",
    }
    before_fb = _metric_val("mix_grpc_fallback_total", fb_labels)
    before_fail = _metric_val("mix_grpc_client_requests_total", fail_labels)

    try:
        result = await client.call(
            "spring",
            method,
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=True,
            fallback_http=fallback,
            fallback_path="POST /users/internal/batch",
        )
        assert result == [{"via": "http"}]
        assert len(ch_first.calls) == 1
        assert len(ch_second.calls) == 1
        fallback.assert_awaited_once()
        assert _metric_val("mix_grpc_fallback_total", fb_labels) == before_fb + 1
        assert (
            _metric_val("mix_grpc_client_requests_total", fail_labels)
            == before_fail + 2
        )

        client_no_fb, _ = _multi_target_client(
            {
                "10.0.0.1:18081": _FakeChannel(
                    error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down-a")
                ),
                "10.0.0.2:18081": _FakeChannel(
                    error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "down-b")
                ),
            },
            fallback_http_enabled=False,
        )
        no_fb_cb = AsyncMock(return_value=[])
        try:
            with pytest.raises(BusinessException):
                await client_no_fb.call(
                    "spring",
                    method,
                    user_pb.GetUsersByIdsRequest(),
                    user_pb.GetUsersByIdsResponse,
                    idempotent=True,
                    fallback_http=no_fb_cb,
                )
        finally:
            await client_no_fb.pool.close()
        no_fb_cb.assert_not_awaited()
        assert _metric_val("mix_grpc_fallback_total", fb_labels) == before_fb + 1
    finally:
        await client.pool.close()


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("code", "expected_status"),
    [
        (grpc.StatusCode.INVALID_ARGUMENT, 400),
        (grpc.StatusCode.UNAUTHENTICATED, 401),
        (grpc.StatusCode.PERMISSION_DENIED, 403),
        (grpc.StatusCode.NOT_FOUND, 404),
    ],
)
async def test_call_business_code_never_switches_target_or_fallback(
    code: grpc.StatusCode, expected_status: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证业务类 gRPC 错误码在幂等场景下也不切换目标且不回退 HTTP"""
    monkeypatch.setattr(Logger, "error", Mock())
    ch_first = _FakeChannel(error=_FakeRpcError(code, "business rejected"))
    ch_second = _FakeChannel(_response([2]))
    client, _ = _multi_target_client(
        {"10.0.0.1:18081": ch_first, "10.0.0.2:18081": ch_second}
    )
    fallback = AsyncMock(return_value=[{"id": 99}])

    try:
        with pytest.raises(BusinessException) as exc_info:
            await client.call(
                "spring",
                "/spring.user.UserInternalService/GetUsersByIds",
                user_pb.GetUsersByIdsRequest(),
                user_pb.GetUsersByIdsResponse,
                idempotent=True,
                fallback_http=fallback,
            )
    finally:
        await client.pool.close()

    assert exc_info.value.status_code == expected_status
    assert len(ch_first.calls) == 1
    assert ch_second.calls == []
    fallback.assert_not_awaited()


@pytest.mark.anyio
async def test_pool_resolve_targets_rotates_full_candidate_list() -> None:
    """验证连接池 resolve_targets 每次返回全部去重候选并按轮询游标轮转起点"""
    nacos = SimpleNamespace(
        list_naming_instance=Mock(
            return_value={
                "hosts": [
                    {"ip": "10.0.0.2", "metadata": {"grpc_port": "18081"}},
                    {"ip": "10.0.0.1", "metadata": {"grpc_port": "18081"}},
                    {"ip": "10.0.0.1", "metadata": {"grpc_port": "18081"}},
                ]
            }
        )
    )
    pool = GrpcChannelPool(nacos_client=nacos)
    first = await pool.resolve_targets("spring")
    second = await pool.resolve_targets("spring")
    assert first == ["10.0.0.1:18081", "10.0.0.2:18081"]
    assert second == ["10.0.0.2:18081", "10.0.0.1:18081"]
    assert nacos.list_naming_instance.call_count == 1
