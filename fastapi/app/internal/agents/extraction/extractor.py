import asyncio
import contextlib
import html
import os
import re
import uuid
from collections.abc import Awaitable, Callable
from functools import lru_cache
from typing import Optional

import anyio
import httpx
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.base import Logger
from app.core.client import get_shared_http_client
from app.core.constants import Defaults, Messages


def _cleanup_temp_file(path: str) -> None:
    """删除临时文件（通过线程池调用，避免阻塞事件循环）"""
    if path and os.path.exists(path):
        os.remove(path)


class ReferenceContentExtractor:
    """权威参考文本内容提取器"""

    # 用于分割文本的分割器
    TEXT_SPLITTER: Optional[RecursiveCharacterTextSplitter] = None

    @classmethod
    def _init_text_splitter(cls) -> None:
        """初始化文本分割器

        Returns:
            None
        """
        if cls.TEXT_SPLITTER is None:
            try:
                cls.TEXT_SPLITTER = RecursiveCharacterTextSplitter(
                    chunk_size=1000,
                    chunk_overlap=100,
                    separators=["\n\n", "\n", " ", ""],
                )
            except Exception as e:
                Logger.warning(
                    Messages.REFERENCE_EXTRACTOR_ERROR(
                        Messages.REFERENCE_ERR_INIT_SPLITTER, e
                    )
                )

    @staticmethod
    def _visible_length(block: str) -> int:
        """统计 HTML 片段剥离标签后的可见文本长度

        Args:
            block: HTML 片段

        Returns:
            可见文本字符数
        """
        plain = re.sub(r"<[^>]+>", " ", block)
        return len(re.sub(r"\s+", " ", html.unescape(plain)).strip())

    @staticmethod
    def _strip_noise_blocks(text: str) -> str:
        """按块剔除脚本、样式、导航等噪音元素，必须先于标签剥离执行

        Args:
            text: 原始 HTML 或文本

        Returns:
            剔除块级噪音后的内容
        """

        def _drop_block(match: re.Match[str]) -> str:
            """匹配跨度正常时整块删除，跨度过大说明标签未闭合，保留原内容"""
            if match.end() - match.start() > Defaults.EXTRACTOR_NOISE_MAX_SPAN:
                return match.group(0)
            return " "

        # 脚本与样式必定剔除，导航与页脚才做跨度保护，避免布局标签缺闭合时吞掉正文
        for pattern in Defaults.EXTRACTOR_NOISE_PATTERNS:
            text = re.sub(pattern, " ", text, flags=re.IGNORECASE | re.DOTALL)

        for pattern in Defaults.EXTRACTOR_LAYOUT_PATTERNS:
            text = re.sub(pattern, _drop_block, text, flags=re.IGNORECASE | re.DOTALL)
        return text

    @classmethod
    def _extract_main_block(cls, text: str) -> str:
        """优先截取正文容器，容器内可见文本过少时回退整页

        Args:
            text: 已剔除块级噪音的 HTML

        Returns:
            正文容器内容或整页内容
        """
        for selector in Defaults.EXTRACTOR_CONTENT_SELECTORS:
            match = re.search(selector, text, flags=re.IGNORECASE | re.DOTALL)
            if not match:
                continue
            block = match.group(0)
            if cls._visible_length(block) >= Defaults.EXTRACTOR_CONTENT_MIN_LENGTH:
                return block
        return text

    @classmethod
    def _clean_text(cls, text: str) -> str:
        """清理和规范化文本

        Args:
            text: 原始文本内容

        Returns:
            清理后的文本
        """
        if not text:
            return ""

        # 先按块剔除脚本与导航，再剥离剩余标签，避免标签先被删除导致脚本正文残留
        text = cls._strip_noise_blocks(text)
        text = cls._extract_main_block(text)
        text = re.sub(r"<[^>]+>", " ", text)
        text = html.unescape(text)
        text = re.sub(r"\s+", " ", text)

        return text.strip()

    @staticmethod
    def _split_sentences(text: str) -> list[str]:
        """按中英文句末标点切分句子

        Args:
            text: 已清理的正文

        Returns:
            句子列表
        """
        # 英文句号仅在后面跟空白时切分，避免把 4.2.0 这类版本号拆开
        parts = re.split(r"(?<=[。！？!?;；])\s*|(?<=\.)\s+", text)
        sentences = [part.strip().rstrip("。！？!?;；.") for part in parts]
        return [sentence for sentence in sentences if sentence]

    @staticmethod
    def _looks_like_code(sentence: str) -> bool:
        """判断句子是否更像脚本片段

        Args:
            sentence: 待判断句子

        Returns:
            命中脚本特征时返回 True
        """
        return bool(re.search(Defaults.EXTRACTOR_CODE_LINE_PATTERN, sentence))

    @classmethod
    def _extract_key_points(cls, text: str, max_length: int = 2000) -> str:
        """提取关键要点

        Args:
            text: 输入文本
            max_length: 最大长度限制，默认 2000

        Returns:
            提取的关键要点
        """
        if not text:
            return ""

        keywords = Messages.KEY_POINT_KEYWORDS
        sentences = cls._split_sentences(text)

        # 优先选择包含中英文关键词且不含脚本特征的句子
        key_points: list[str] = [
            sentence
            for sentence in sentences
            if any(keyword.lower() in sentence.lower() for keyword in keywords)
            and not cls._looks_like_code(sentence)
        ]

        # 没有关键词命中时按段落取前若干段，段落不足再退化为前若干句
        if not key_points:
            paragraphs = [para.strip() for para in text.split("\n\n") if para.strip()]
            if len(paragraphs) > 1:
                key_points = paragraphs[:5]
            else:
                key_points = [
                    sentence
                    for sentence in sentences
                    if not cls._looks_like_code(sentence)
                ][:10]

        result = "。".join(point for point in key_points if point)
        return result[:max_length] if len(result) > max_length else result

    @classmethod
    def _compose_reference_text(cls, text: str, max_length: int = 2000) -> str:
        """整理参考文本，要点不足时按原文顺序补足正文句子

        Args:
            text: 已清理的正文
            max_length: 最大长度限制，默认 2000

        Returns:
            供大模型使用的参考文本
        """
        if not text:
            return ""

        # 关键词要点覆盖不足时只用要点会丢掉上下文，改为按原文顺序补足正文句子
        key_points = cls._extract_key_points(text, max_length)
        if len(key_points) >= max_length // 2:
            return key_points

        parts: list[str] = [key_points] if key_points else []
        total = len(key_points)
        for sentence in cls._split_sentences(text):
            if total >= max_length:
                break
            if cls._looks_like_code(sentence) or sentence in key_points:
                continue
            parts.append(sentence)
            total += len(sentence)

        return "。".join(part for part in parts if part)[:max_length]

    @classmethod
    async def extract_pdf_content(cls, pdf_url: str, max_length: int = 2000) -> str:
        """从PDF URL提取内容"""
        temp_pdf_path: str = ""
        try:
            if not pdf_url:
                return ""

            Logger.info(
                Messages.REFERENCE_CONTENT_STARTED(
                    Messages.REFERENCE_STEP_DOWNLOAD_PDF, pdf_url
                )
            )

            # PDF 下载复用生命周期内的共享外部抓取客户端，路径附加 uuid4 避免同 URL 并发写删冲突
            temp_pdf_path = Defaults.TEMP_PDF_PATH_TEMPLATE.format(
                hash(pdf_url), uuid.uuid4().hex
            )
            shared_client = get_shared_http_client()
            if shared_client is None:
                Logger.warning(
                    Messages.REFERENCE_EXTRACTOR_ERROR(
                        Messages.REFERENCE_ERR_EXTRACT_PDF,
                        RuntimeError(
                            Messages.REFERENCE_ERR_SHARED_HTTP_CLIENT_UNINITIALIZED
                        ),
                    )
                )
                return ""

            async with shared_client.stream("GET", pdf_url) as response:
                response.raise_for_status()
                # 使用 anyio 异步写文件，避免同步 open/write 阻塞事件循环
                async with await anyio.open_file(temp_pdf_path, "wb") as file:
                    async for chunk in response.aiter_bytes():
                        await file.write(chunk)

            # 使用PyPDFLoader加载PDF（解析为同步磁盘/CPU密集操作，放入线程池避免阻塞事件循环）
            loader: PyPDFLoader = PyPDFLoader(temp_pdf_path)
            documents: list[Document] = await asyncio.to_thread(loader.load)

            # 提取文本内容
            full_text: str = ""
            for doc in documents:
                full_text += doc.page_content + "\n"

            # 清理文本
            full_text = cls._clean_text(full_text)
            if len(full_text) < Defaults.EXTRACTOR_MIN_CONTENT_LENGTH:
                Logger.warning(
                    Messages.REFERENCE_TEXT_TOO_SHORT_TEMPLATE.format(
                        pdf_url, len(full_text)
                    )
                )
                return ""

            # 整理参考文本，要点不足时按正文顺序补足
            reference_text: str = cls._compose_reference_text(full_text, max_length)

            Logger.info(
                Messages.REFERENCE_CONTENT_COMPLETED(
                    Messages.REFERENCE_STEP_EXTRACT_PDF, len(reference_text)
                )
            )
            return reference_text

        except Exception as e:
            Logger.error(
                Messages.REFERENCE_EXTRACTOR_ERROR(
                    Messages.REFERENCE_ERR_EXTRACT_PDF, e
                )
            )
            return ""
        finally:
            # 清理临时文件：文件系统操作移入线程池，避免阻塞事件循环
            with contextlib.suppress(Exception):
                await asyncio.to_thread(_cleanup_temp_file, temp_pdf_path)

    @classmethod
    async def extract_link_content(cls, link_url: str, max_length: int = 2000) -> str:
        """从链接提取内容"""
        try:
            if not link_url:
                return ""

            Logger.info(
                Messages.REFERENCE_CONTENT_STARTED(
                    Messages.REFERENCE_STEP_EXTRACT_LINK, link_url
                )
            )

            # 构造浏览器请求头，避免被反爬虫机制拒绝
            headers = Defaults.EXTRACTOR_REQUEST_HEADERS

            # 链接抓取复用生命周期内的共享外部抓取客户端
            shared_client = get_shared_http_client()
            if shared_client is None:
                Logger.warning(
                    Messages.REFERENCE_EXTRACTOR_ERROR(
                        Messages.REFERENCE_ERR_EXTRACT_LINK,
                        RuntimeError(
                            Messages.REFERENCE_ERR_SHARED_HTTP_CLIENT_UNINITIALIZED
                        ),
                    )
                )
                return ""

            response: httpx.Response = await shared_client.get(
                link_url, headers=headers
            )
            response.raise_for_status()
            page_html: str = response.text

            # 清理文本
            full_text: str = cls._clean_text(page_html)
            if len(full_text) < Defaults.EXTRACTOR_MIN_CONTENT_LENGTH:
                Logger.warning(
                    Messages.REFERENCE_TEXT_TOO_SHORT_TEMPLATE.format(
                        link_url, len(full_text)
                    )
                )
                return ""

            # 整理参考文本，要点不足时按正文顺序补足
            reference_text: str = cls._compose_reference_text(full_text, max_length)

            Logger.info(
                Messages.REFERENCE_CONTENT_COMPLETED(
                    Messages.REFERENCE_STEP_EXTRACT_LINK_CONTENT, len(reference_text)
                )
            )
            return reference_text

        except Exception as e:
            Logger.error(
                Messages.REFERENCE_EXTRACTOR_ERROR(
                    Messages.REFERENCE_ERR_EXTRACT_LINK, e
                )
            )
            return ""

    @classmethod
    async def extract_reference_content(
        cls,
        ref_type: str,
        ref_value: str,
        max_length: int = 2000,
        summarize_func: Optional[Callable[[str], Awaitable[str]]] = None,
    ) -> str:
        """提取参考内容的主入口方法"""
        try:
            if not ref_value:
                return ""

            # 根据类型提取内容
            raw_content: str = ""
            if ref_type == "pdf":
                raw_content = await cls.extract_pdf_content(ref_value, max_length)
            elif ref_type == "link":
                raw_content = await cls.extract_link_content(ref_value, max_length)
            else:
                Logger.warning(Messages.REFERENCE_TYPE_UNSUPPORTED(ref_type))
                return ""

            if not raw_content:
                return ""

            # 如果提供了总结函数，使用AI进行总结
            if summarize_func:
                try:
                    summarized_content: str = await summarize_func(raw_content)
                    Logger.info(
                        Messages.REFERENCE_SUMMARIZED(
                            len(raw_content), len(summarized_content)
                        )
                    )
                    return summarized_content
                except Exception as e:
                    Logger.warning(
                        Messages.REFERENCE_EXTRACTOR_ERROR(
                            Messages.REFERENCE_ERR_AI_SUMMARIZE_FALLBACK, e
                        )
                    )
                    return raw_content
            else:
                return raw_content

        except Exception as e:
            Logger.error(
                Messages.REFERENCE_EXTRACTOR_ERROR(
                    Messages.REFERENCE_ERR_EXTRACT_CONTENT, e
                )
            )
            return ""

    @classmethod
    def split_text(cls, text: str) -> list[str]:
        """分割长文本为多个块"""
        cls._init_text_splitter()
        if cls.TEXT_SPLITTER is None:
            # 如果分割器初始化失败，直接返回原文本
            return [text] if text else []

        try:
            # 创建文档对象
            doc: Document = Document(page_content=text)
            chunks: list[Document] = cls.TEXT_SPLITTER.split_documents([doc])
            return [chunk.page_content for chunk in chunks]
        except Exception as e:
            Logger.warning(
                Messages.REFERENCE_EXTRACTOR_ERROR(Messages.REFERENCE_ERR_SPLIT_TEXT, e)
            )
            return [text] if text else []


@lru_cache
def get_reference_content_extractor() -> ReferenceContentExtractor:
    """获取参考内容提取器实例"""
    ReferenceContentExtractor._init_text_splitter()
    return ReferenceContentExtractor()
