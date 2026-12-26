import re
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, Mock

import grpc
import jwt
import pytest
from opentelemetry.instrumentation.grpc import GrpcAioInstrumentorServer
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind, StatusCode
from prometheus_client import REGISTRY

import app.internal.rpc.server as server_mod
from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import Messages
from app.core.errors import BusinessException
from app.core.middleware import (
    get_current_internal_token,
    get_current_session_id,
    get_current_token,
    get_current_trace_id,
    get_current_user_id,
    get_current_username,
)
from app.core.telemetry.instrumentation import GrpcAioInstrumentorClient
from app.internal.rpc import (
    AiInternalServicer,
    AnalyzeInternalServicer,
    InternalTokenInterceptor,
    SearchInternalServicer,
    aiPb2 as ai_pb,
    aiPb2Grpc as ai_pb_grpc,
    analyzePb2 as analyze_pb,
    analyzePb2Grpc as analyze_pb_grpc,
    create_grpc_server,
    searchPb2 as pb2,
    searchPb2Grpc as pb2_grpc,
    start_grpc_server,
)
from app.internal.schemas import GraphSearchEnhanceResp, VectorSearchEnhanceResp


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
            req = pb2.EnhanceVectorRequest(
                body=pb2.VectorSearchEnhanceReq(keyword="gRPC", article_ids=[101])
            )

            resp = await stub.EnhanceVector(
                req, metadata=(("internal-token", "Bearer good-token"),)
            )
            assert resp.data.items[0].article_id == 101
            assert resp.data.items[0].vector_score == pytest.approx(0.81)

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
                pb2.EnhanceVectorRequest(
                    body=pb2.VectorSearchEnhanceReq(keyword="ok", article_ids=[101])
                ),
                metadata=(("internal-token", "good-token"),),
            )
            assert resp.data.items[0].article_id == 101
    finally:
        await server.stop(grace=0)


def test_grpc_config_section_loaded_from_yaml() -> None:
    """验证 application.yaml 的 grpc 配置段默认值可被正确解析"""
    cfg = load_config("grpc")
    assert int(cfg["server"]["port"]) == 18084
    assert cfg["server"]["enabled"] is True
    assert cfg["server"]["access_log"] is True


@pytest.mark.anyio
@pytest.mark.parametrize("access_log", [True, False])
async def test_server_access_log_switch_controls_only_success_logs(
    access_log: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """验证 access_log=True 打 L9 成功日志、False 不打成功日志但业务与内部异常日志仍打且异常不重复打"""
    info = Mock()
    warning = Mock()
    error = Mock()
    monkeypatch.setattr(Logger, "info", info)
    monkeypatch.setattr(Logger, "warning", warning)
    monkeypatch.setattr(Logger, "error", error)

    vector_service = _fake_vector_service()
    servicer = SearchInternalServicer(vector_service=vector_service)
    server = create_grpc_server(
        servicer=servicer, token_util=_FakeTokenUtil(), access_log=access_log
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            req = pb2.EnhanceVectorRequest(
                body=pb2.VectorSearchEnhanceReq(keyword="gRPC", article_ids=[101])
            )
            md = (("internal-token", "Bearer good-token"),)
            resp = await stub.EnhanceVector(req, metadata=md)
            assert resp.data.items[0].article_id == 101

            vector_service.enhance.side_effect = BusinessException("资源不存在", 404)
            with pytest.raises(grpc.RpcError) as not_found_exc:
                await stub.EnhanceVector(req, metadata=md)
            assert not_found_exc.value.code() == grpc.StatusCode.NOT_FOUND

            vector_service.enhance.side_effect = RuntimeError("engine broken")
            with pytest.raises(grpc.RpcError) as internal_exc:
                await stub.EnhanceVector(req, metadata=md)
            assert internal_exc.value.code() == grpc.StatusCode.INTERNAL
    finally:
        await server.stop(grace=0)

    info_text = "\n".join(c.args[0] for c in info.call_args_list)
    rpc_path = "/fastapi.search.SearchInternalService/EnhanceVector"
    if access_log:
        assert f"[gRPC] server path={rpc_path}" in info_text
        assert "code=OK items=1" in info_text
        assert "duration=" in info_text
    else:
        assert "code=OK" not in info_text

    warn_text = "\n".join(c.args[0] for c in warning.call_args_list)
    assert f"path={rpc_path}" in warn_text
    assert "code=NOT_FOUND" in warn_text and "http_status=404" in warn_text
    assert "duration=" in warn_text

    internal_lines = [
        c.args[0] for c in error.call_args_list if "code=INTERNAL" in str(c.args[0])
    ]
    assert len(internal_lines) == 1
    assert rpc_path in internal_lines[0] and "RuntimeError" in internal_lines[0]


@pytest.mark.anyio
async def test_start_grpc_server_logs_l1_start_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 L1 启动成功日志带 [gRPC]、服务名 fastapi 与监听地址"""
    info = Mock()
    monkeypatch.setattr(Logger, "info", info)
    server = await start_grpc_server(port=0)
    try:
        text = "\n".join(c.args[0] for c in info.call_args_list)
        assert "[gRPC] server started service=fastapi listen=0.0.0.0:" in text
    finally:
        await server.stop(grace=0)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("metadata", "expected_category"),
    [
        (None, "missing"),
        ((("internal-token", "Bearer bad-secret-token-xyz"),), "invalid"),
        (
            (("internal-token", "Bearer expired-secret-token-xyz"),),
            "expired",
        ),
    ],
)
async def test_auth_failure_l12_log_has_category_and_no_token_leak(
    metadata: Any,
    expected_category: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证鉴权失败 L12 WARNING 包含 rpcPath、peer 与失败类别且绝不包含传入 token 原文"""

    class _CategorizedTokenUtil:
        """按测试令牌内容区分过期与无效的令牌工具桩"""

        def validate_internal_token(self, token: str) -> dict[str, Any]:
            """拒绝非法与过期假令牌，接受 good-token"""
            if token == "good-token":
                return {"userId": 5, "serviceName": "spring"}
            if token.startswith("expired-"):
                raise BusinessException(
                    "令牌已过期",
                    401,
                    Messages.ERROR_INTERNAL_TOKEN_EXPIRED,
                )
            raise ValueError("bad signature")

    warning = Mock()
    monkeypatch.setattr(Logger, "warning", warning)
    server = create_grpc_server(
        servicer=SearchInternalServicer(vector_service=_fake_vector_service()),
        token_util=_CategorizedTokenUtil(),  # type: ignore[arg-type]
        access_log=False,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            with pytest.raises(grpc.RpcError) as exc_info:
                await stub.EnhanceVector(
                    pb2.EnhanceVectorRequest(
                        body=pb2.VectorSearchEnhanceReq(keyword="k", article_ids=[1])
                    ),
                    metadata=metadata,
                )
            assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED
    finally:
        await server.stop(grace=0)

    auth_lines = [
        c.args[0]
        for c in warning.call_args_list
        if "server auth failed" in str(c.args[0])
    ]
    assert len(auth_lines) == 1
    line = auth_lines[0]
    assert "[gRPC]" in line
    assert "path=/fastapi.search.SearchInternalService/EnhanceVector" in line
    assert "peer=" in line
    assert f"category={expected_category}" in line
    all_logs = "\n".join(str(c.args[0]) for m in (warning,) for c in m.call_args_list)
    assert "bad-secret-token-xyz" not in all_logs
    assert "expired-secret-token-xyz" not in all_logs
    assert "good-token" not in all_logs


@pytest.mark.anyio
async def test_contextvars_set_from_metadata_and_reset_after_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 gRPC 拦截器把用户、会话、令牌写入 contextvars 供 Service 读取并在调用后恢复"""
    seen: list[dict[str, Any]] = []

    async def fake_enhance(_req: Any) -> VectorSearchEnhanceResp:
        """记录 Service 内读取到的上下文变量后返回固定结果"""
        seen.append(
            {
                "user_id": get_current_user_id(),
                "username": get_current_username(),
                "session_id": get_current_session_id(),
                "token": get_current_token(),
                "internal_token": get_current_internal_token(),
            }
        )
        return VectorSearchEnhanceResp(items=[])

    raw_jwt = jwt.encode(
        {"userId": 77, "serviceName": "gozero"},
        "unit-test-jwt-secret-32-bytes-padding-key",
        algorithm="HS256",
    )

    def _validate(token: str) -> dict[str, Any]:
        """接受 good-token 与测试 JWT，其余拒绝"""
        if token in ("good-token", raw_jwt):
            return {"userId": 77 if token == raw_jwt else 88}
        raise ValueError("invalid")

    svc = SimpleNamespace(enhance=AsyncMock(side_effect=fake_enhance))
    server = create_grpc_server(
        servicer=SearchInternalServicer(vector_service=svc),
        token_util=SimpleNamespace(validate_internal_token=_validate),  # type: ignore[arg-type]
        access_log=False,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            req = pb2.EnhanceVectorRequest(
                body=pb2.VectorSearchEnhanceReq(keyword="ctx", article_ids=[1])
            )
            await stub.EnhanceVector(
                req,
                metadata=(
                    ("internal-token", "Bearer good-token"),
                    ("x-user-id", "88"),
                    ("x-username", "bob"),
                    ("x-session-id", "sess-9"),
                    ("authorization", "Bearer user-access-jwt"),
                ),
            )
            assert seen[-1] == {
                "user_id": 88,
                "username": "bob",
                "session_id": "sess-9",
                "token": "user-access-jwt",
                "internal_token": "good-token",
            }

            await stub.EnhanceVector(
                req,
                metadata=(
                    ("internal-token", raw_jwt),
                    ("x-user-id", "not-int"),
                ),
            )
            assert seen[-1]["user_id"] == 77
            assert seen[-1]["internal_token"] == raw_jwt
            assert seen[-1]["username"] is None
            assert seen[-1]["token"] is None
    finally:
        await server.stop(grace=0)

    assert get_current_user_id() is None
    assert get_current_username() is None
    assert get_current_session_id() is None
    assert get_current_token() is None
    assert get_current_internal_token() is None


class _MetadataCaptureInterceptor(grpc.aio.ServerInterceptor):
    """记录入站调用 metadata 键值的测试拦截器"""

    def __init__(self) -> None:
        """初始化 metadata 列表"""
        self.records: list[dict[str, str]] = []

    async def intercept_service(
        self, continuation: Any, details: grpc.HandlerCallDetails
    ) -> Any:
        """记录本次调用 metadata 后放行原 handler"""
        self.records.append(
            {str(k): str(v) for k, v in (details.invocation_metadata or ())}
        )
        return await continuation(details)


@pytest.mark.anyio
async def test_otel_grpc_propagates_trace_id_and_ends_spans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 OTel Aio 拦截器恢复父 trace、业务内 get_current_trace_id 一致且 server/client span 无泄漏"""
    exporter = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(exporter))
    capture = _MetadataCaptureInterceptor()
    trace_ids_in_biz: list[str | None] = []

    async def fake_enhance(_req: Any) -> VectorSearchEnhanceResp:
        """记录业务执行时的当前 trace_id 并触发一次业务日志"""
        trace_ids_in_biz.append(get_current_trace_id())
        Logger.info("inside-grpc-biz")
        return VectorSearchEnhanceResp(
            items=[
                {"articleId": 1, "vectorScore": 0.5, "reason": "", "matchedChunks": []}
            ]
        )

    svc = SimpleNamespace(enhance=AsyncMock(side_effect=fake_enhance))
    server = create_grpc_server(
        servicer=SearchInternalServicer(vector_service=svc),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
        access_log=True,
        otel_tracer_provider=tp,
        extra_interceptors=[capture],
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()

    log_trace_ids: list[str | None] = []
    original_info = Logger.info

    def fake_logger_info(msg: str) -> None:
        """捕获业务日志调用时的 OTel trace_id"""
        log_trace_ids.append(get_current_trace_id())
        original_info(msg)

    monkeypatch.setattr(Logger, "info", fake_logger_info)
    client_instr = GrpcAioInstrumentorClient()
    client_instr.instrument(tracer_provider=tp)
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            with tp.get_tracer("test").start_as_current_span("client-root") as root:
                root_tid: int = root.get_span_context().trace_id
                resp = await stub.EnhanceVector(
                    pb2.EnhanceVectorRequest(
                        body=pb2.VectorSearchEnhanceReq(keyword="otel", article_ids=[1])
                    ),
                    metadata=(("internal-token", "Bearer good-token"),),
                )
                assert resp.data.items[0].article_id == 1
    finally:
        client_instr.uninstrument()
        await server.stop(grace=0)

    expected_hex = format(root_tid, "032x")
    assert re.fullmatch(r"[0-9a-f]{32}", expected_hex) is not None
    assert trace_ids_in_biz and all(t == expected_hex for t in trace_ids_in_biz)
    assert expected_hex in log_trace_ids
    assert capture.records and "traceparent" in capture.records[0]
    assert re.fullmatch(
        rf"00-{expected_hex}-[0-9a-f]{{16}}-[0-9a-f]{{2}}",
        capture.records[0]["traceparent"],
    )

    spans = exporter.get_finished_spans()
    server_spans = [s for s in spans if s.kind == SpanKind.SERVER]
    client_spans = [s for s in spans if s.kind == SpanKind.CLIENT]
    assert len(server_spans) == 1
    assert len(client_spans) == 1
    for span in server_spans + client_spans:
        assert span.end_time is not None
        assert span.context is not None and span.context.trace_id == root_tid
    assert dict(server_spans[0].attributes or {})["rpc.grpc.status_code"] == 0
    assert client_spans[0].status.status_code in (StatusCode.UNSET, StatusCode.OK)


@pytest.mark.anyio
async def test_otel_auth_abort_ends_server_spans_without_leak() -> None:
    """验证鉴权提前 abort 路径 SERVER span 正常结束、记录 UNAUTHENTICATED 且 Servicer 未执行"""
    exporter = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(exporter))
    svc = _fake_vector_service()
    server = create_grpc_server(
        servicer=SearchInternalServicer(vector_service=svc),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
        access_log=False,
        otel_tracer_provider=tp,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            for _ in range(2):
                with pytest.raises(grpc.RpcError) as exc_info:
                    await stub.EnhanceVector(
                        pb2.EnhanceVectorRequest(
                            body=pb2.VectorSearchEnhanceReq(
                                keyword="x", article_ids=[1]
                            )
                        )
                    )
                assert exc_info.value.code() == grpc.StatusCode.UNAUTHENTICATED
    finally:
        await server.stop(grace=0)

    server_spans = [
        s for s in exporter.get_finished_spans() if s.kind == SpanKind.SERVER
    ]
    assert len(server_spans) == 2
    for span in server_spans:
        assert span.end_time is not None
        assert (
            dict(span.attributes or {})["rpc.grpc.status_code"]
            == (grpc.StatusCode.UNAUTHENTICATED.value[0])
        )
        assert span.status.status_code != StatusCode.OK
    svc.enhance.assert_not_awaited()


@pytest.mark.anyio
async def test_create_grpc_server_serves_seven_rpcs_over_wire() -> None:
    """通过真实回环通道调用 FastAPI 7 个内部业务 gRPC（不含供调度器走 HTTP 的任务触发）验证三个 Servicer 注册与序列化"""
    vector = _fake_vector_service()
    graph = SimpleNamespace(
        enhance=AsyncMock(return_value=GraphSearchEnhanceResp(items=[]))
    )
    algo = SimpleNamespace(
        get_weights=lambda: {"weights": []},
        get_es_script=lambda: {"es_script": "return 1"},
        get_script_params=lambda: {"script_params": []},
    )
    search_servicer = SearchInternalServicer(
        vector_service=vector, graph_service=graph, algorithm_service=algo
    )
    ai_servicer = AiInternalServicer(
        registry=SimpleNamespace(  # type: ignore[arg-type]
            configs=AsyncMock(return_value=[SimpleNamespace(user_id=5)])
        )
    )
    analyze_servicer = AnalyzeInternalServicer(
        analyze_service=SimpleNamespace(  # type: ignore[arg-type]
            get_current_wordcloud_url=AsyncMock(return_value="https://oss/wc.png")
        )
    )
    server = create_grpc_server(
        servicer=search_servicer,
        ai_servicer=ai_servicer,  # type: ignore[arg-type]
        analyze_servicer=analyze_servicer,  # type: ignore[arg-type]
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
        access_log=False,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    md = (("internal-token", "Bearer good-token"),)
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            ss = pb2_grpc.SearchInternalServiceStub(channel)
            v = await ss.EnhanceVector(
                pb2.EnhanceVectorRequest(
                    body=pb2.VectorSearchEnhanceReq(keyword="v", article_ids=[101])
                ),
                metadata=md,
            )
            g = await ss.EnhanceGraph(
                pb2.EnhanceGraphRequest(
                    body=pb2.GraphSearchEnhanceReq(keyword="g", article_ids=[1])
                ),
                metadata=md,
            )
            w = await ss.GetSearchWeights(pb2.GetSearchWeightsRequest(), metadata=md)
            sc = await ss.GetSearchScript(pb2.GetSearchScriptRequest(), metadata=md)
            sp = await ss.GetSearchScriptParams(
                pb2.GetSearchScriptParamsRequest(), metadata=md
            )
            assert len(v.data.items) == 1 and v.data.items[0].article_id == 101
            assert g.data.items == []
            assert (
                w.data.weights == []
                and sc.data.es_script == "return 1"
                and sp.data.script_params == []
            )

            ai_stub = ai_pb_grpc.AiInternalServiceStub(channel)
            ai_resp = await ai_stub.GetConfiguredUserIds(
                ai_pb.GetConfiguredUserIdsRequest(), metadata=md
            )
            assert list(ai_resp.data) == [5]

            an_stub = analyze_pb_grpc.AnalyzeInternalServiceStub(channel)
            an_resp = await an_stub.GetWordcloudUrl(
                analyze_pb.GetWordcloudUrlRequest(), metadata=md
            )
            assert an_resp.HasField("data") is True
            assert an_resp.data == "https://oss/wc.png"
    finally:
        await server.stop(grace=0)


def _server_metric_val(name: str, labels: dict[str, str]) -> float:
    """读取服务端指标样本值，不存在时返回 0"""
    v = REGISTRY.get_sample_value(name, labels)
    return float(v) if v is not None else 0.0


@pytest.mark.anyio
async def test_production_auto_otel_instrument_access_log_has_traceparent_trace_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """生产路径由 GrpcAioInstrumentorServer 自动插桩且 create_grpc_server 不传 tp 时，访问日志 trace_id 与上游 traceparent 一致"""
    tp = TracerProvider()
    exporter = InMemorySpanExporter()
    tp.add_span_processor(SimpleSpanProcessor(exporter))
    instrumentor = GrpcAioInstrumentorServer()
    instrumentor.instrument(tracer_provider=tp)
    access_lines: list[str] = []

    def capture_info(msg: str) -> None:
        """捕获访问日志并按 Logger 格式化器同一来源提取当前 trace_id"""
        if "[gRPC] server path=" in msg:
            access_lines.append(f"trace_id={get_current_trace_id() or '-'} {msg}")

    monkeypatch.setattr(Logger, "info", capture_info)
    monkeypatch.setattr(Logger, "warning", Mock())
    rpc_path = "/fastapi.search.SearchInternalService/EnhanceVector"
    ok_labels = {"rpc_method": rpc_path, "grpc_code": "ok"}
    unauth_labels = {"rpc_method": rpc_path, "grpc_code": "unauthenticated"}
    before_ok = _server_metric_val("mix_grpc_server_requests_total", ok_labels)
    before_unauth = _server_metric_val("mix_grpc_server_requests_total", unauth_labels)

    server = create_grpc_server(
        servicer=SearchInternalServicer(vector_service=_fake_vector_service()),
        token_util=_FakeTokenUtil(),  # type: ignore[arg-type]
        access_log=True,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            stub = pb2_grpc.SearchInternalServiceStub(channel)
            with tp.get_tracer("upstream").start_as_current_span(
                "upstream-root"
            ) as parent:
                sc = parent.get_span_context()
                expected_tid = format(sc.trace_id, "032x")
                traceparent = f"00-{expected_tid}-{format(sc.span_id, '016x')}-01"
                resp = await stub.EnhanceVector(
                    pb2.EnhanceVectorRequest(
                        body=pb2.VectorSearchEnhanceReq(
                            keyword="otel-auto", article_ids=[1]
                        )
                    ),
                    metadata=(
                        ("internal-token", "Bearer good-token"),
                        ("traceparent", traceparent),
                    ),
                )
                assert resp.data.items[0].article_id == 101

            with pytest.raises(grpc.RpcError):
                await stub.EnhanceVector(
                    pb2.EnhanceVectorRequest(
                        body=pb2.VectorSearchEnhanceReq(keyword="no-token")
                    ),
                    metadata=(("traceparent", traceparent),),
                )
    finally:
        await server.stop(grace=0)
        instrumentor.uninstrument()
        tp.shutdown()

    assert access_lines, "自动插桩下未捕获到成功访问日志"
    assert any(f"trace_id={expected_tid} " in line for line in access_lines)
    assert not any("trace_id=- " in line for line in access_lines)
    assert (
        _server_metric_val("mix_grpc_server_requests_total", ok_labels) == before_ok + 1
    )
    assert (
        _server_metric_val("mix_grpc_server_requests_total", unauth_labels)
        == before_unauth + 1
    )


@pytest.mark.anyio
async def test_access_log_interceptor_non_ok_context_code_and_helper_branches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 AccessLogServerInterceptor 处理 handler 未抛异常但 context.code 非 OK 的 4xx/5xx 分支与工具函数边界"""
    warn = Mock()
    err = Mock()
    monkeypatch.setattr(Logger, "warning", warn)
    monkeypatch.setattr(Logger, "error", err)

    interceptor = server_mod.AccessLogServerInterceptor(access_log=True)
    details = SimpleNamespace(method="/m")
    resp_sentinel = SimpleNamespace(items=[1, 2, 3])

    class _Ctx:
        """模拟直接设置返回码而不抛异常的上下文"""

        def __init__(self, code: grpc.StatusCode | None, detail: str) -> None:
            """保存预置的状态码与详情文本"""
            self._code = code
            self._detail = detail

        def peer(self) -> str:
            """模拟 peer 查询抛错以覆盖 unknown 回退分支"""
            raise RuntimeError("no peer")

        def code(self) -> grpc.StatusCode | None:
            """返回预置的状态码"""
            return self._code

        def details(self) -> str:
            """返回预置的详情文本"""
            return self._detail

    for code, detail in (
        (grpc.StatusCode.NOT_FOUND, "[404] 找不到"),
        (grpc.StatusCode.INTERNAL, "internal boom"),
    ):

        async def handler(req: Any, ctx: Any) -> Any:
            """返回普通响应对象由拦截器检查 context.code"""
            return resp_sentinel

        cont = AsyncMock(return_value=grpc.unary_unary_rpc_method_handler(handler))
        wrapped = await interceptor.intercept_service(cont, details)
        out = await wrapped.unary_unary(None, _Ctx(code, detail))
        assert out is resp_sentinel

    # context.code() 为 None 按 OK 处理且 response.items 统计
    async def ok_handler(req: Any, ctx: Any) -> Any:
        """返回带列表字段的响应"""
        return resp_sentinel

    info = Mock()
    monkeypatch.setattr(Logger, "info", info)
    cont_ok = AsyncMock(return_value=grpc.unary_unary_rpc_method_handler(ok_handler))
    wrapped_ok = await interceptor.intercept_service(cont_ok, details)
    assert await wrapped_ok.unary_unary(None, _Ctx(None, "")) is resp_sentinel
    assert server_mod._response_items(resp_sentinel) == 3
    assert server_mod._response_items(object()) == 1
    assert server_mod._response_items(SimpleNamespace(items="str")) == 1

    assert warn.called and err.called
    assert server_mod._as_bool("false", True) is False
    assert server_mod._as_bool("1", False) is True
    assert server_mod._as_bool(123, True) is True
    assert server_mod._strip_bearer("  ") is None
    assert server_mod._strip_bearer("raw-token") is None
    assert server_mod._strip_bearer("Bearer ") is None
    assert server_mod._strip_bearer("Bearer abc") == "abc"
    assert server_mod._internal_token_value(None) is None
    assert server_mod._internal_token_value("  ") is None
    assert server_mod._internal_token_value("raw") == "raw"
    assert server_mod._metadata_map([("K", 1), ("empty", None)]) == {"k": "1"}
    assert server_mod._unverified_user_id(None) is None
    assert server_mod._unverified_user_id("bad.jwt") is None
    assert (
        server_mod._unverified_user_id(
            jwt.encode(
                {"a": 1},
                "unit-test-jwt-secret-32-bytes-padding-key",
                algorithm="HS256",
            )
        )
        is None
    )

    def raise_cfg(key: str) -> Any:
        """抛出配置读取异常"""
        raise RuntimeError("cfg down")

    monkeypatch.setattr(server_mod, "load_config", raise_cfg)
    assert server_mod._default_access_log() is True

    # _safe_peer 异常分支
    assert server_mod._safe_peer(_Ctx(None, "")) == "unknown"


@pytest.mark.anyio
async def test_server_exception_interceptor_without_code_defaults_internal_and_server_32mib(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证拦截器捕获异常时 context.code 为 None 回落 INTERNAL 并输出 error 指标与日志，且 server 工厂传入 32 MiB options"""
    err = Mock()
    monkeypatch.setattr(Logger, "error", err)
    interceptor = server_mod.AccessLogServerInterceptor(access_log=False)

    class _NoneCodeCtx:
        """模拟 context.code() 与 details() 均为空"""

        def peer(self) -> str:
            """返回固定对端地址字符串"""
            return "ipv4:1.1.1.1:1"

        def code(self) -> None:
            """返回空状态码触发 INTERNAL 兜底"""
            return None

        def details(self) -> str:
            """返回空详情字符串"""
            return ""

    async def boom_handler(req: Any, ctx: Any) -> Any:
        """抛出普通异常触发拦截器 except 分支"""
        raise ValueError("unexpected detail")

    cont = AsyncMock(return_value=grpc.unary_unary_rpc_method_handler(boom_handler))
    wrapped = await interceptor.intercept_service(
        cont, SimpleNamespace(method="/fastapi.test/X")
    )
    with pytest.raises(ValueError):
        await wrapped.unary_unary(None, _NoneCodeCtx())
    assert "code=INTERNAL" in str(err.call_args_list[-1].args[0])
    assert (
        _server_metric_val(
            "mix_grpc_server_requests_total",
            {"rpc_method": "/fastapi.test/X", "grpc_code": "internal"},
        )
        >= 1.0
    )

    real_server_factory = server_mod.grpc.aio.server
    captured: list[Any] = []

    def spy_server(*args: Any, **kwargs: Any) -> Any:
        """记录创建参数并委托真实 grpc.aio.server"""
        captured.append(kwargs.get("options"))
        return real_server_factory(*args, **kwargs)

    monkeypatch.setattr(server_mod.grpc.aio, "server", spy_server)
    s = create_grpc_server(
        servicer=SearchInternalServicer(vector_service=_fake_vector_service())
    )
    await s.stop(grace=0)
    opts = dict(captured[0])
    assert opts["grpc.max_send_message_length"] == 32 * 1024 * 1024
    assert opts["grpc.max_receive_message_length"] == 32 * 1024 * 1024


@pytest.mark.anyio
async def test_create_grpc_server_applies_yaml_max_message_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证服务端未显式传参时按 yaml grpc.max_message_size 组装 server options"""
    monkeypatch.setattr(
        "app.internal.rpc.server.load_config",
        lambda key: {"server": {"max_message_size": 23456789}} if key == "grpc" else {},
    )
    fake_server = MagicMock()
    factory = Mock(return_value=fake_server)
    monkeypatch.setattr("app.internal.rpc.server.grpc.aio.server", factory)

    server = create_grpc_server(max_message_size=None)
    assert server is fake_server
    opts = factory.call_args.kwargs["options"]
    assert ("grpc.max_receive_message_length", 23456789) in opts
    assert ("grpc.max_send_message_length", 23456789) in opts
