from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import grpc
import grpc.aio
import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.core.base import Logger
from app.core.telemetry.instrumentation import GrpcAioInstrumentorClient
from app.internal.rpc import (
    aiPb2 as ai_pb,
    aiPb2Grpc as ai_pb_grpc,
    taskPb2 as task_pb,
    taskPb2Grpc as task_pb_grpc,
)
from app.core.client import (
    GrpcChannelPool,
    GrpcClientSettings,
    GrpcInternalClient,
    GrpcTargetNotFoundError,
    get_grpc_internal_client,
    load_grpc_client_settings,
    value_to_pb,
)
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
    assert settings.timeout_ms == 3000.0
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
    assert channel.calls[0]["timeout"] == pytest.approx(3.0)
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
async def test_call_addressing_failure_fallback_for_read_and_error_for_write(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证寻址失败时只读幂等回退 HTTP 并记 L6+L8，写接口直接抛错不回退"""
    warn = Mock()
    error = Mock()
    monkeypatch.setattr(Logger, "warning", warn)
    monkeypatch.setattr(Logger, "error", error)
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
    assert "fallbackPath=POST /users/internal/batch" in warn_text
    assert "result=success" in warn_text
    assert "duration=" in warn_text or "total_duration=" in warn_text

    write_fallback = AsyncMock(return_value={})
    with pytest.raises(BusinessException):
        await client.call(
            "spring",
            "/spring.user.UserInternalService/CreateAiUser",
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=False,
            fallback_http=write_fallback,
        )
    write_fallback.assert_not_awaited()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "code",
    [grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED],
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
async def test_call_non_idempotent_transient_failure_never_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证非幂等写接口遇到 UNAVAILABLE 或 DEADLINE_EXCEEDED 也绝不回退 HTTP"""
    monkeypatch.setattr(Logger, "warning", Mock())
    fallback = AsyncMock(return_value={})
    client = _manager(
        _FakeChannel(error=_FakeRpcError(grpc.StatusCode.UNAVAILABLE, "conn reset"))
    )
    with pytest.raises(BusinessException) as exc_info:
        await client.call(
            "spring",
            "/spring.user.UserInternalService/UpdateAiUser",
            user_pb.GetUsersByIdsRequest(),
            user_pb.GetUsersByIdsResponse,
            idempotent=False,
            fallback_http=fallback,
        )
    assert exc_info.value.status_code == 503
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
    received_force_full: list[bool] = []

    class _Server(task_pb_grpc.TaskInternalServiceServicer):
        """模拟下游触发接口读取入站 metadata 并返回空 pb 响应"""

        async def TriggerNeo4jSync(
            self,
            request: task_pb.TriggerNeo4jSyncRequest,
            context: grpc.aio.ServicerContext,
        ) -> task_pb.TriggerNeo4jSyncResponse:
            """记录服务端收到的 metadata 与 force_full 并回传空响应"""
            for k, v in context.invocation_metadata() or ():
                received_md[str(k)] = str(v)
            received_force_full.append(bool(request.force_full))
            return task_pb.TriggerNeo4jSyncResponse()

    server = grpc.aio.server()
    task_pb_grpc.add_TaskInternalServiceServicer_to_server(_Server(), server)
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
                "/fastapi.task.TaskInternalService/TriggerNeo4jSync",
                task_pb.TriggerNeo4jSyncRequest(force_full=True),
                idempotent=False,
            )
        finally:
            await client.close()
    finally:
        client_instr.uninstrument()
        await server.stop(grace=0)

    assert result is None
    assert received_force_full == [True]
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
