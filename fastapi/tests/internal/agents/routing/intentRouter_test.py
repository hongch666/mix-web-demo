"""IntentRouter 意图识别与权限校验的单元测试"""

import asyncio
import warnings
from typing import Any, Generic, Optional
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.runnables import Runnable
from pydantic import BaseModel
from typing_extensions import TypeVar

from app.core.constants import Messages
import app.internal.agents.routing.intentRouter as intent_router_module
from app.internal.agents.routing.intentRouter import (
    IntentRouter,
    StructuredIntent,
    format_intent_expression,
    install_serializer_warning_filter,
    is_direct_ai_chat_intent,
    parse_intent_expression,
)


class _FakeRunnable(Runnable):
    """可控结果的 Runnable，用于替换 LLM 与结构化输出链"""

    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self._result = result
        self._error = error

    def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        if self._error is not None:
            raise self._error
        return self._result

    async def ainvoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
        if self._error is not None:
            raise self._error
        return self._result


class _FakeLLM(_FakeRunnable):
    """模拟 LangChain LLM，支持文本输出与结构化输出两条链路"""

    def __init__(
        self,
        text_result: Any = "article_search",
        text_error: Exception | None = None,
        structured_result: Any = None,
        structured_error: Exception | None = None,
        structured_supported: bool = True,
    ) -> None:
        super().__init__(result=text_result, error=text_error)
        self._structured_result = structured_result
        self._structured_error = structured_error
        self._structured_supported = structured_supported
        self.structured_calls = 0

    def with_structured_output(self, schema: Any, **kwargs: Any) -> _FakeRunnable:
        self.structured_calls += 1
        if not self._structured_supported:
            raise RuntimeError("with_structured_output 不可用")
        return _FakeRunnable(
            result=self._structured_result, error=self._structured_error
        )


class _FakePermissionManager:
    """权限管理器替身，便于观察工具作用域与权限分支"""

    def __init__(
        self,
        role: str = "user",
        sql_result: tuple[bool, str] = (True, ""),
        mongodb_result: tuple[bool, str] = (True, ""),
    ) -> None:
        self.role = role
        self.get_user_role_async = AsyncMock(return_value=role)
        self.apply_tool_scope = Mock()
        self.can_access_sql_tools_async = AsyncMock(return_value=sql_result)
        self.can_access_mongodb_logs_async = AsyncMock(return_value=mongodb_result)


def _router_with_intent(intent: str, resolution: str = "structured") -> IntentRouter:
    router = IntentRouter(llm=_FakeLLM(), use_structured_output=False)
    router.route_async = AsyncMock(return_value=(intent, resolution))  # type: ignore[method-assign]
    return router


def _patch_permission_manager(
    monkeypatch: pytest.MonkeyPatch, manager: _FakePermissionManager
) -> None:
    monkeypatch.setattr(
        intent_router_module, "get_user_permission_manager", lambda: manager
    )


# 结构化输出可用时返回结构化意图且只绑定一次结构化链
@pytest.mark.anyio
async def test_route_async_returns_structured_intent_when_available() -> None:
    llm = _FakeLLM(
        structured_result=StructuredIntent(types=["knowledge_query"], confidence=0.9)
    )
    router = IntentRouter(llm=llm)

    assert await router.route_async("有哪些相关文章") == (
        "knowledge_query",
        "structured",
    )
    assert llm.structured_calls == 1


# 模型一次给出多个领域时直接组合路由，不再依赖关键词表扩写
@pytest.mark.anyio
async def test_route_async_combines_multiple_model_intents() -> None:
    llm = _FakeLLM(
        structured_result=StructuredIntent(
            types=["database_query", "log_analysis"], confidence=0.8
        )
    )
    router = IntentRouter(llm=llm)

    assert await router.route_async("查询数据库里的错误日志") == (
        "database_query|log_analysis",
        "structured",
    )


# 模型未给出的领域不会被关键词表追加，避免“相关文章”被扩成组合意图
@pytest.mark.anyio
async def test_route_async_keeps_model_intents_without_keyword_expansion() -> None:
    llm = _FakeLLM(structured_result=StructuredIntent(types=["log_analysis"]))
    router = IntentRouter(llm=llm)

    assert await router.route_async("分析API日志并查找相关技术文章") == (
        "log_analysis",
        "structured",
    )


# 模型把闲聊与其它领域一起返回时剔除闲聊，保留需要工具的领域
@pytest.mark.anyio
async def test_route_async_drops_general_chat_when_combined_with_tools() -> None:
    llm = _FakeLLM(
        structured_result=StructuredIntent(
            types=["general_chat", "article_search"], confidence=0.7
        )
    )
    router = IntentRouter(llm=llm)

    assert await router.route_async("你好，帮我找一下RAG文章") == (
        "article_search",
        "structured",
    )


# 模型未给出可用领域时回落默认意图并标记为默认兜底
@pytest.mark.anyio
async def test_route_async_falls_back_to_default_intent_when_model_returns_empty() -> (
    None
):
    llm = _FakeLLM(structured_result=StructuredIntent(types=[]))
    router = IntentRouter(llm=llm)

    assert await router.route_async("任意问题") == (
        "article_search",
        "default_fallback",
    )


# 结构化结果为纯文本时降级为 text_fallback 并解析文本意图
@pytest.mark.anyio
async def test_route_async_degrades_when_structured_returns_plain_text() -> None:
    llm = _FakeLLM(structured_result="数据库相关")
    router = IntentRouter(llm=llm)

    assert await router.route_async("查数据库") == ("database_query", "text_fallback")


# 结构化链抛异常时回退到文本匹配解析意图
@pytest.mark.anyio
async def test_route_async_falls_back_to_text_match_on_structured_failure() -> None:
    llm = _FakeLLM(
        text_result="知识图谱",
        structured_error=RuntimeError("structured boom"),
    )
    router = IntentRouter(llm=llm)

    assert await router.route_async("推荐关系") == ("knowledge_query", "text_fallback")


# 文本匹配也失败时返回 article_search 默认兜底
@pytest.mark.anyio
async def test_route_async_returns_default_fallback_when_text_match_fails() -> None:
    llm = _FakeLLM(text_error=RuntimeError("llm down"))
    router = IntentRouter(llm=llm, use_structured_output=False)

    assert await router.route_async("任意问题") == (
        "article_search",
        "default_fallback",
    )


# 传入主链路 runnable_config 时继承 tags/metadata，但 Run 名称固定为 intent.route
@pytest.mark.anyio
async def test_route_async_keeps_intent_route_name_with_parent_config() -> None:
    router = IntentRouter(llm=_FakeLLM(), use_structured_output=False)
    captured: dict[str, Any] = {}

    class _CapturingRunnable(Runnable):
        def invoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
            captured.update(config or {})
            return "article_search"

        async def ainvoke(self, input: Any, config: Any = None, **kwargs: Any) -> Any:
            captured.update(config or {})
            return "article_search"

    router.chain = _CapturingRunnable()
    parent_metadata = {"intent": "x"}

    intent, _resolution = await router.route_async(
        "查数据库",
        {
            "run_name": "ai_chat.direct",
            "tags": ["env:prod"],
            "metadata": parent_metadata,
        },
    )

    assert intent == "article_search"
    assert captured["run_name"] == "intent.route"
    assert captured["tags"] == ["env:prod"]
    assert captured["metadata"] == {"intent": "x", "scene": "intent_route"}
    assert parent_metadata == {"intent": "x"}


# 关闭结构化输出时不绑定结构化链
def test_structured_output_disabled_skips_structured_binding() -> None:
    llm = _FakeLLM()
    router = IntentRouter(llm=llm, use_structured_output=False)

    assert router._use_structured_output is False
    assert llm.structured_calls == 0


# 结构化输出绑定失败时隔离异常并关闭该能力
def test_structured_output_binding_failure_is_isolated() -> None:
    llm = _FakeLLM(structured_supported=False)

    router = IntentRouter(llm=llm)

    assert router._use_structured_output is False
    assert llm.structured_calls == 1


# ===== 第三方序列化告警过滤 =====


_WrappedT = TypeVar("_WrappedT", default=None)


class _Envelope(BaseModel, Generic[_WrappedT]):
    """等价复现 openai 用 default=None 的未绑定 TypeVar 构造的 ParsedChatCompletion"""

    parsed: Optional[_WrappedT] = None


class _Payload(BaseModel):
    value: int = 0


def _dump_unbound_generic_envelope() -> None:
    """绕过校验填入 parsed 再序列化，等价 langchain 对该响应的 model_dump"""
    _Envelope[_WrappedT].model_construct(parsed=_Payload()).model_dump()


# 结构化输出的第三方序列化告警被过滤器抑制，过滤器被删除或改坏时本用例失败
def test_serializer_warning_filter_suppresses_unbound_generic_dump_noise() -> None:
    with warnings.catch_warnings(record=True) as unfiltered:
        _dump_unbound_generic_envelope()

    # 未安装过滤器时确实会产生该告警，作为过滤器有效性的前置证据
    assert [
        item
        for item in unfiltered
        if "Pydantic serializer warnings" in str(item.message)
    ]

    with warnings.catch_warnings(record=True) as filtered:
        # catch_warnings(record=True) 会把告警捕获插到过滤器最前面，需在块内重新安装
        install_serializer_warning_filter()
        _dump_unbound_generic_envelope()

    assert not [
        item for item in filtered if "Pydantic serializer warnings" in str(item.message)
    ]


# 文本意图解析按关键词映射到对应意图
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("database", "database_query"),
        ("查询数据库", "database_query"),
        ("article", "article_search"),
        ("SEARCH", "article_search"),
        ("日志分析", "log_analysis"),
        ("knowledge", "knowledge_query"),
        ("图谱推荐", "knowledge_query"),
        ("general chat", "general_chat"),
        ("完全无关", "article_search"),
    ],
)
def test_resolve_text_intent_maps_keywords(text: str, expected: str) -> None:
    assert IntentRouter._resolve_text_intent(text) == expected


# 纯 ASCII 关键词按词边界匹配，避免 log 命中 blog、login 这类无关词
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("分析系统日志", ["log_analysis"]),
        ("查询 mysql 表结构", ["database_query"]),
        ("我的 blog 更新了", []),
        ("请帮我 login 一下", []),
    ],
)
def test_resolve_text_intents_matches_ascii_markers_by_word_boundary(
    text: str, expected: list[str]
) -> None:
    assert IntentRouter._resolve_text_intents(text) == expected


def test_merge_text_intents_keeps_single_domain_compatible() -> None:
    assert IntentRouter._merge_text_intents("有哪些相关文章", "knowledge_query") == [
        "knowledge_query"
    ]


def test_merge_text_intents_detects_multiple_tool_domains() -> None:
    assert IntentRouter._merge_text_intents(
        "分析API日志并查找相关技术文章", "log_analysis"
    ) == ["log_analysis", "article_search"]


# 闲聊要被关键词接管需要两个能力信号，单词命中保持闲聊
def test_merge_text_intents_keeps_general_chat_on_single_signal() -> None:
    assert IntentRouter._merge_text_intents("推荐一首歌", "general_chat") == [
        "general_chat"
    ]


def test_merge_text_intents_takes_over_general_chat_with_two_signals() -> None:
    assert IntentRouter._merge_text_intents(
        "帮我推荐相关文章并查看知识图谱", "general_chat"
    ) == ["article_search", "knowledge_query"]


def test_format_and_parse_combined_intents() -> None:
    encoded = format_intent_expression(["log_analysis", "article_search"])
    assert encoded == "log_analysis|article_search"
    assert parse_intent_expression(encoded) == [
        "log_analysis",
        "article_search",
    ]


# 表达式编解码过滤未知值、去重，并在无可识别意图时回落默认意图
def test_parse_intent_expression_filters_unknown_and_duplicates() -> None:
    assert parse_intent_expression(
        "database_query|unknown|database_query|log_analysis"
    ) == [
        "database_query",
        "log_analysis",
    ]


def test_parse_intent_expression_falls_back_to_default_intent() -> None:
    assert parse_intent_expression("") == ["article_search"]
    assert parse_intent_expression("unknown") == ["article_search"]


def test_format_intent_expression_falls_back_to_default_intent() -> None:
    assert format_intent_expression(["unknown"]) == "article_search"


# 只有闲聊单独出现时才走直连对话
@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("general_chat", True),
        ("general_chat|article_search", False),
        ("article_search", False),
        ("", False),
    ],
)
def test_is_direct_chat_intent_only_accepts_pure_general_chat(
    expression: str, expected: bool
) -> None:
    assert is_direct_ai_chat_intent(expression) is expected


# 未登录请求 database_query 意图被拒绝并返回无权限消息
@pytest.mark.anyio
async def test_database_query_without_login_is_rejected() -> None:
    router = _router_with_intent("database_query")

    result = await router.route_with_permission_check_async("查一下表")

    assert result == (
        "database_query",
        False,
        Messages.INTENT_ROUTER_NO_PERMISSION_ERROR,
        "structured",
    )


# 未登录请求 log_analysis 意图被拒绝并保留解析方式
@pytest.mark.anyio
async def test_log_analysis_without_login_is_rejected() -> None:
    router = _router_with_intent("log_analysis", "text_fallback")

    result = await router.route_with_permission_check_async("看日志")

    assert result == (
        "log_analysis",
        False,
        Messages.INTENT_ROUTER_NO_PERMISSION_ERROR,
        "text_fallback",
    )


# 未登录请求 article_search 意图仍放行
@pytest.mark.anyio
async def test_article_search_without_login_is_allowed() -> None:
    router = _router_with_intent("article_search")

    assert await router.route_with_permission_check_async("找文章") == (
        "article_search",
        True,
        "",
        "structured",
    )


# 危险自然语言写请求在权限校验前被拦截且不查 SQL 权限
@pytest.mark.anyio
async def test_dangerous_write_request_blocks_database_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        Messages, "is_dangerous_nl_request", staticmethod(lambda question: True)
    )
    manager = _FakePermissionManager()
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("database_query")

    result = await router.route_with_permission_check_async(
        "删除所有用户", user_id=7, db=Mock()
    )

    assert result == (
        "database_query",
        False,
        Messages.SQL_NATURAL_LANGUAGE_WRITE_BLOCK_MESSAGE,
        "structured",
    )
    manager.can_access_sql_tools_async.assert_not_awaited()


# 数据库意图写入工具作用域并按角色校验 SQL 权限
@pytest.mark.anyio
async def test_database_query_applies_scope_and_checks_sql_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _FakePermissionManager(role="user", sql_result=(True, ""))
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("database_query")
    session = Mock()

    result = await router.route_with_permission_check_async(
        "查询统计", user_id=7, db=session
    )

    assert result == ("database_query", True, "", "structured")
    manager.get_user_role_async.assert_awaited_once_with(7, session)
    manager.apply_tool_scope.assert_called_once_with(7, "user")
    assert manager.can_access_sql_tools_async.await_args.kwargs["role"] == "user"
    assert manager.can_access_sql_tools_async.await_args.args[:2] == (7, session)


# SQL 权限校验被拒时返回拒绝消息
@pytest.mark.anyio
async def test_database_query_denied_returns_permission_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _FakePermissionManager(sql_result=(False, "禁止访问"))
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("database_query")

    result = await router.route_with_permission_check_async(
        "查询统计", user_id=7, db=Mock()
    )

    assert result == ("database_query", False, "禁止访问", "structured")


# knowledge_query 意图放行且不触发工具权限校验
@pytest.mark.anyio
async def test_knowledge_query_is_allowed_without_tool_permission_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _FakePermissionManager()
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("knowledge_query")

    result = await router.route_with_permission_check_async(
        "推荐相关文章", user_id=7, db=Mock()
    )

    assert result == ("knowledge_query", True, "", "structured")
    manager.can_access_sql_tools_async.assert_not_awaited()
    manager.can_access_mongodb_logs_async.assert_not_awaited()


# log_analysis 意图按 MongoDB 日志权限校验
@pytest.mark.anyio
async def test_log_analysis_checks_mongodb_permission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _FakePermissionManager(mongodb_result=(False, "无日志权限"))
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("log_analysis")

    result = await router.route_with_permission_check_async(
        "分析日志", user_id=7, db=Mock()
    )

    assert result == ("log_analysis", False, "无日志权限", "structured")
    manager.can_access_mongodb_logs_async.assert_awaited_once()


@pytest.mark.anyio
async def test_combined_intent_checks_all_restricted_domains(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _FakePermissionManager()
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("database_query|log_analysis")

    result = await router.route_with_permission_check_async(
        "查询数据库并分析日志", user_id=7, db=Mock()
    )

    assert result == ("database_query|log_analysis", True, "", "structured")
    manager.can_access_sql_tools_async.assert_awaited_once()
    manager.can_access_mongodb_logs_async.assert_awaited_once()


# 权限校验回传规范化后的意图表达式，与校验使用的意图集合保持一致
@pytest.mark.anyio
async def test_permission_check_returns_normalized_intent_expression(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager = _FakePermissionManager()
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("unknown|log_analysis")

    result = await router.route_with_permission_check_async(
        "看日志", user_id=7, db=Mock()
    )

    assert result == ("log_analysis", True, "", "structured")
    manager.can_access_sql_tools_async.assert_not_awaited()


# 未登录时组合意图含受限领域即整体拒绝
@pytest.mark.anyio
async def test_combined_restricted_intent_without_login_is_rejected() -> None:
    router = _router_with_intent("database_query|log_analysis")

    assert await router.route_with_permission_check_async("查询数据库并分析日志") == (
        "database_query|log_analysis",
        False,
        Messages.INTENT_ROUTER_NO_PERMISSION_ERROR,
        "structured",
    )


# 同一共享路由器并发处理不同用户时身份与会话不串号
@pytest.mark.anyio
async def test_concurrent_permission_checks_isolate_user_and_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = {3: asyncio.Event(), 9: asyncio.Event()}
    release = {3: asyncio.Event(), 9: asyncio.Event()}
    observed: dict[int, object] = {}
    manager = _FakePermissionManager()

    async def get_role(user_id: int, db: object) -> str:
        """在两个请求都进入权限检查后再放行，强制跨 await 交错"""
        observed[user_id] = db
        entered[user_id].set()
        await release[user_id].wait()
        return "user"

    manager.get_user_role_async = AsyncMock(side_effect=get_role)
    _patch_permission_manager(monkeypatch, manager)
    router = _router_with_intent("database_query")
    session_a, session_b = Mock(name="session-a"), Mock(name="session-b")

    first = asyncio.create_task(
        router.route_with_permission_check_async(
            "查询统计", user_id=3, db=session_a
        )
    )
    second = asyncio.create_task(
        router.route_with_permission_check_async(
            "查询统计", user_id=9, db=session_b
        )
    )
    await asyncio.gather(entered[3].wait(), entered[9].wait())
    release[3].set()
    release[9].set()
    results = await asyncio.gather(first, second)

    assert results == [
        ("database_query", True, "", "structured"),
        ("database_query", True, "", "structured"),
    ]
    assert observed == {3: session_a, 9: session_b}
    assert manager.can_access_sql_tools_async.await_args_list[0].args[:2] == (
        3,
        session_a,
    )
    assert manager.can_access_sql_tools_async.await_args_list[1].args[:2] == (
        9,
        session_b,
    )
    assert not hasattr(router, "user_id")
    assert not hasattr(router, "db")
