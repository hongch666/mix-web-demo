"""ReferenceContentExtractor 文本提取与降级逻辑的单元测试"""

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.documents import Document

from app.core.constants import Defaults
from app.internal.agents import (
    ReferenceContentExtractor,
    get_reference_content_extractor,
)
from app.internal.agents.extraction import extractor as extractor_module


class _FakeSplitter:
    def __init__(
        self, chunks: list[str] | None = None, error: Exception | None = None
    ) -> None:
        self._chunks = chunks or []
        self._error = error

    def split_documents(self, documents: list[Document]) -> list[Document]:
        if self._error is not None:
            raise self._error
        return [Document(page_content=chunk) for chunk in self._chunks]


class _FakeResponse:
    def __init__(self, text: str = "", error: Exception | None = None) -> None:
        self.text = text
        self._error = error

    def raise_for_status(self) -> None:
        if self._error is not None:
            raise self._error


class _FakeLinkClient:
    def __init__(self, response: _FakeResponse) -> None:
        self.get = AsyncMock(return_value=response)

    async def __aenter__(self) -> "_FakeLinkClient":
        return self

    async def __aexit__(self, *args: Any) -> bool:
        return False


# HTML 标签与多余空白混合输入被清洗为单空格分隔的纯文本
def test_clean_text_removes_markup_and_collapses_whitespace() -> None:
    cleaned = ReferenceContentExtractor._clean_text(
        "<h1>标题</h1>\n\n   正文   内容   "
    )

    assert cleaned == "标题 正文 内容"


# 空字符串输入经清洗后仍返回空字符串
def test_clean_text_returns_empty_for_falsy_input() -> None:
    assert ReferenceContentExtractor._clean_text("") == ""


# 含概念、原理关键词的文本优先抽取关键词句并拼接
def test_extract_key_points_prefers_keyword_sentences() -> None:
    text = "这是一个概念。无关的句子。另一个原理的说明。"

    assert (
        ReferenceContentExtractor._extract_key_points(text)
        == "这是一个概念。另一个原理的说明"
    )


# 指定 max_length 时抽取结果被截断到该长度
def test_extract_key_points_truncates_to_max_length() -> None:
    text = "定义" + "很长的说明文本" * 10

    result = ReferenceContentExtractor._extract_key_points(text, max_length=10)

    assert len(result) == 10


# 无关键词时退化为按段落拼接并补全句号
def test_extract_key_points_falls_back_to_paragraphs_without_keywords() -> None:
    text = "第一段内容\n\n第二段内容"

    assert (
        ReferenceContentExtractor._extract_key_points(text) == "第一段内容。第二段内容"
    )


# 空白文本抽取关键词要点时返回空字符串
def test_extract_key_points_returns_empty_for_blank_text() -> None:
    assert ReferenceContentExtractor._extract_key_points("") == ""


# 脚本与样式块内容不得进入正文，需在剥离标签之前整体剔除
def test_clean_text_removes_script_and_style_blocks() -> None:
    """脚本与样式块内容在清理后不残留"""
    cleaned = ReferenceContentExtractor._clean_text(
        "<html><head><style>.a{color:red}</style>"
        "<script>function setGTM(){var a=1;window.x=a}</script></head>"
        "<body><p>正文内容</p></body></html>"
    )

    assert cleaned == "正文内容"


# 命中正文容器时只取容器内文本，容器外的普通节点被忽略
def test_clean_text_prefers_article_container() -> None:
    """article 容器存在时优先提取容器内正文"""
    body = "正文段落内容" * 40
    page = f"<div>容器外说明</div><article><h1>标题</h1><p>{body}</p></article>"

    cleaned = ReferenceContentExtractor._clean_text(page)

    assert "正文段落内容" in cleaned
    assert "容器外说明" not in cleaned


# 英文站点按英文关键词命中要点句子
def test_extract_key_points_supports_english_keywords() -> None:
    """英文句子按英文关键词命中"""
    text = (
        "This page has nothing useful. "
        "Configuration properties are listed below. "
        "Random footer text."
    )

    result = ReferenceContentExtractor._extract_key_points(text)

    assert "Configuration properties" in result
    assert "nothing useful" not in result


# 含脚本特征的句子不参与要点抽取
def test_extract_key_points_skips_code_fragments() -> None:
    """脚本片段在抽取要点时被丢弃"""
    text = "概念说明如下。function setGTM(){var a=1}; 另一个概念的解释。"

    result = ReferenceContentExtractor._extract_key_points(text)

    assert "概念说明" in result
    assert "setGTM" not in result


# 关键词全不命中且正文超长时按句子边界兜底，不再整段返回
def test_extract_key_points_falls_back_to_leading_sentences() -> None:
    """无关键词命中时按句子顺序取前置句子"""
    text = "第一句话说明背景。第二句话陈述事实。第三句话给出结论。"

    result = ReferenceContentExtractor._extract_key_points(text, max_length=30)

    assert result.startswith("第一句话说明背景")
    assert len(result) <= 30


# 关键词要点不足时按正文顺序补足，保证参考文本有足够上下文
def test_compose_reference_text_supplements_short_key_points() -> None:
    """要点覆盖不足时补足正文句子"""
    text = (
        "概念定义在此。"
        + "这是正文的背景描述。" * 120
        + "Configuration reference 部分。"
    )

    result = ReferenceContentExtractor._compose_reference_text(text, max_length=600)

    assert result.startswith("概念定义在此")
    assert len(result) > 300


# 补足正文时含脚本特征的句子被丢弃，正常正文保留
def test_compose_reference_text_drops_code_sentences() -> None:
    """补足正文时丢弃脚本片段"""
    text = (
        "概述说明。"
        + "var a window.b=1;" * 5
        + "function f(){var x=1}; "
        + "正文描述内容。" * 60
    )

    result = ReferenceContentExtractor._compose_reference_text(text, max_length=400)

    assert "window.b" not in result
    assert "正文描述内容" in result


# 替换配置的分割器后按分割器返回的文本块列表返回
def test_split_text_uses_configured_splitter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ReferenceContentExtractor, "TEXT_SPLITTER", _FakeSplitter(["块1", "块2"])
    )

    assert ReferenceContentExtractor.split_text("原始长文本") == ["块1", "块2"]


# 分割器初始化抛异常时返回原文且不缓存分割器实例
def test_split_text_returns_original_when_splitter_init_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _RaisingSplitter:
        def __init__(self, **kwargs: Any) -> None:
            raise RuntimeError("splitter init failed")

    monkeypatch.setattr(ReferenceContentExtractor, "TEXT_SPLITTER", None)
    monkeypatch.setattr(
        extractor_module, "RecursiveCharacterTextSplitter", _RaisingSplitter
    )

    assert ReferenceContentExtractor.split_text("无法分割的文本") == ["无法分割的文本"]
    assert ReferenceContentExtractor.TEXT_SPLITTER is None


# 分块过程抛异常时降级返回原文组成的单元素列表
def test_split_text_returns_original_when_split_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ReferenceContentExtractor,
        "TEXT_SPLITTER",
        _FakeSplitter(error=RuntimeError("split failed")),
    )

    assert ReferenceContentExtractor.split_text("原始文本") == ["原始文本"]


# 存在共享 HTTP 客户端时复用并按默认请求头抓取链接正文
@pytest.mark.anyio
async def test_link_content_uses_shared_client_and_cleans_html(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    body = "概念定义说明。" + "正文内容补充。" * 40
    client = _FakeLinkClient(_FakeResponse(f"<p>{body}</p>"))
    monkeypatch.setattr(extractor_module, "get_shared_http_client", lambda: client)

    result = await ReferenceContentExtractor.extract_link_content(
        "http://example.com/a"
    )

    assert "概念定义说明" in result
    call = client.get.await_args
    assert call.args[0] == "http://example.com/a"
    assert call.kwargs["headers"] == Defaults.EXTRACTOR_REQUEST_HEADERS


# 抓取到的正文过短说明页面没有可读内容，直接放弃该参考文本
@pytest.mark.anyio
async def test_link_content_returns_empty_when_text_too_short(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeLinkClient(_FakeResponse("<div>Search in all docs</div>"))
    monkeypatch.setattr(extractor_module, "get_shared_http_client", lambda: client)

    assert (
        await ReferenceContentExtractor.extract_link_content("http://example.com/d")
        == ""
    )


# 共享客户端未初始化时直接降级，不再创建生命周期外的临时 AsyncClient
@pytest.mark.anyio
async def test_link_content_returns_empty_when_shared_client_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extractor_module, "get_shared_http_client", lambda: None)

    result = await ReferenceContentExtractor.extract_link_content(
        "http://example.com/b"
    )

    assert result == ""


# 请求异常时链接抓取降级返回空字符串
@pytest.mark.anyio
async def test_link_content_returns_empty_on_request_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _FakeLinkClient(_FakeResponse(error=RuntimeError("network down")))
    monkeypatch.setattr(extractor_module, "get_shared_http_client", lambda: client)

    assert (
        await ReferenceContentExtractor.extract_link_content("http://example.com/c")
        == ""
    )


# URL 为空时直接返回空字符串且不发起请求
@pytest.mark.anyio
async def test_link_content_returns_empty_for_blank_url() -> None:
    assert await ReferenceContentExtractor.extract_link_content("") == ""


class _FakeAsyncFile:
    def __init__(self) -> None:
        self.chunks: list[bytes] = []

    async def write(self, chunk: bytes) -> None:
        self.chunks.append(chunk)


class _FakeOpenFile:
    def __init__(self, file: _FakeAsyncFile) -> None:
        self._file = file

    def __await__(self):
        async def _result() -> "_FakeOpenFile":
            return self

        return _result().__await__()

    async def __aenter__(self) -> _FakeAsyncFile:
        return self._file

    async def __aexit__(self, *args: Any) -> bool:
        return False


class _FakePdfResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    async def aiter_bytes(self):
        yield self._payload


class _FakePdfStream:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    async def __aenter__(self) -> _FakePdfResponse:
        return _FakePdfResponse(self._payload)

    async def __aexit__(self, *args: Any) -> bool:
        return False


class _FakePdfAsyncClientWithBytes:
    def __init__(self, timeout: float | None = None) -> None:
        self.timeout = timeout

    async def __aenter__(self) -> "_FakePdfAsyncClientWithBytes":
        return self

    async def __aexit__(self, *args: Any) -> bool:
        return False

    def stream(self, method: str, url: str) -> _FakePdfStream:
        return _FakePdfStream(b"%PDF-1.4 fake")


class _FakePyPDFLoader:
    def __init__(self, path: str) -> None:
        self.path = path

    def load(self) -> list[Document]:
        return [Document(page_content="概念定义很重要。" + "正文描述。" * 40)]


class _FailingPyPDFLoader:
    def __init__(self, path: str) -> None:
        self.path = path

    def load(self) -> list[Document]:
        raise RuntimeError("pdf parse failed")


# PDF 下载写入临时文件解析后用哈希路径清理临时文件
@pytest.mark.anyio
async def test_pdf_content_downloads_parses_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = _FakeAsyncFile()
    cleanup = Mock()
    monkeypatch.setattr(
        extractor_module,
        "httpx",
        SimpleNamespace(AsyncClient=_FakePdfAsyncClientWithBytes),
    )
    monkeypatch.setattr(
        extractor_module,
        "anyio",
        SimpleNamespace(open_file=lambda path, mode: _FakeOpenFile(written)),
    )
    monkeypatch.setattr(extractor_module, "PyPDFLoader", _FakePyPDFLoader)
    monkeypatch.setattr(
        extractor_module,
        "get_shared_http_client",
        lambda: _FakePdfAsyncClientWithBytes(),
    )
    monkeypatch.setattr(extractor_module, "_cleanup_temp_file", cleanup)

    result = await ReferenceContentExtractor.extract_pdf_content(
        "http://example.com/a.pdf"
    )

    assert "概念定义很重要" in result
    assert written.chunks == [b"%PDF-1.4 fake"]
    cleanup.assert_called_once()
    cleaned_path = cleanup.call_args.args[0]
    prefix = f"/tmp/temp_pdf_{hash('http://example.com/a.pdf')}_"
    assert cleaned_path.startswith(prefix)
    assert cleaned_path.endswith(".pdf")
    assert len(cleaned_path[len(prefix) : -len(".pdf")]) == 32


# 同一 PDF URL 并发提取时各请求使用独立临时文件，互不写删冲突
@pytest.mark.anyio
async def test_concurrent_pdf_extractions_use_unique_temp_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths: list[str] = []
    cleanup = Mock()

    def open_file(path: str, mode: str) -> _FakeOpenFile:
        """记录每次下载使用的临时文件路径"""
        paths.append(path)
        return _FakeOpenFile(_FakeAsyncFile())

    monkeypatch.setattr(
        extractor_module,
        "anyio",
        SimpleNamespace(open_file=open_file),
    )
    monkeypatch.setattr(extractor_module, "PyPDFLoader", _FakePyPDFLoader)
    monkeypatch.setattr(
        extractor_module,
        "get_shared_http_client",
        lambda: _FakePdfAsyncClientWithBytes(),
    )
    monkeypatch.setattr(extractor_module, "_cleanup_temp_file", cleanup)

    results = await asyncio.gather(
        ReferenceContentExtractor.extract_pdf_content("http://example.com/shared.pdf"),
        ReferenceContentExtractor.extract_pdf_content("http://example.com/shared.pdf"),
    )

    assert len(paths) == 2
    assert paths[0] != paths[1]
    assert all("概念定义很重要" in result for result in results)
    assert {call.args[0] for call in cleanup.call_args_list} == set(paths)


# PDF 解析失败时返回空字符串且仍执行临时文件清理
@pytest.mark.anyio
async def test_pdf_content_returns_empty_when_parsing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    written = _FakeAsyncFile()
    cleanup = Mock()
    monkeypatch.setattr(
        extractor_module,
        "httpx",
        SimpleNamespace(AsyncClient=_FakePdfAsyncClientWithBytes),
    )
    monkeypatch.setattr(
        extractor_module,
        "anyio",
        SimpleNamespace(open_file=lambda path, mode: _FakeOpenFile(written)),
    )
    monkeypatch.setattr(extractor_module, "PyPDFLoader", _FailingPyPDFLoader)
    monkeypatch.setattr(
        extractor_module,
        "get_shared_http_client",
        lambda: _FakePdfAsyncClientWithBytes(),
    )
    monkeypatch.setattr(extractor_module, "_cleanup_temp_file", cleanup)

    assert (
        await ReferenceContentExtractor.extract_pdf_content("http://example.com/b.pdf")
        == ""
    )
    cleanup.assert_called_once()


# pdf 类型先抽取原文再经传入的摘要函数生成最终结果
@pytest.mark.anyio
async def test_reference_content_dispatches_by_type_and_applies_summarizer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ReferenceContentExtractor,
        "extract_pdf_content",
        AsyncMock(return_value="PDF 原始内容"),
    )
    summarize = AsyncMock(return_value="AI 摘要")

    result = await ReferenceContentExtractor.extract_reference_content(
        "pdf", "http://example.com/a.pdf", summarize_func=summarize
    )

    assert result == "AI 摘要"
    summarize.assert_awaited_once_with("PDF 原始内容")


# 摘要函数异常时降级返回原始抽取内容
@pytest.mark.anyio
async def test_reference_content_falls_back_to_raw_when_summarizer_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ReferenceContentExtractor,
        "extract_link_content",
        AsyncMock(return_value="链接原始内容"),
    )
    summarize = AsyncMock(side_effect=RuntimeError("llm down"))

    result = await ReferenceContentExtractor.extract_reference_content(
        "link", "http://example.com/a", summarize_func=summarize
    )

    assert result == "链接原始内容"


# 不支持的引用类型直接返回空字符串
@pytest.mark.anyio
async def test_reference_content_returns_empty_for_unsupported_type() -> None:
    assert await ReferenceContentExtractor.extract_reference_content("video", "x") == ""


# 引用值为空时直接返回空字符串
@pytest.mark.anyio
async def test_reference_content_returns_empty_when_empty_value() -> None:
    assert await ReferenceContentExtractor.extract_reference_content("pdf", "") == ""


# 抽取原文为空时不调用摘要函数并返回空字符串
@pytest.mark.anyio
async def test_reference_content_returns_empty_when_no_raw_content(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ReferenceContentExtractor,
        "extract_pdf_content",
        AsyncMock(return_value=""),
    )

    assert await ReferenceContentExtractor.extract_reference_content("pdf", "url") == ""


# 工厂函数两次调用返回同一缓存的抽取器实例
def test_get_reference_content_extractor_is_cached(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ReferenceContentExtractor, "_init_text_splitter", classmethod(lambda cls: None)
    )
    get_reference_content_extractor.cache_clear()
    try:
        first = get_reference_content_extractor()
        second = get_reference_content_extractor()
    finally:
        get_reference_content_extractor.cache_clear()

    assert isinstance(first, ReferenceContentExtractor)
    assert first is second
