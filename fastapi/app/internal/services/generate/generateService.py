import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache, partial
from typing import Any, cast

import jieba.analyse

from app.core.base import (
    LoggerProtocol,
    task_serial_locks,
    track_inflight_background_task,
)
from app.core.constants import Defaults, HttpCode, Messages, Prompts
from app.core.errors import BusinessException
from app.internal.agents import get_reference_content_extractor
from app.internal.clients import SpringClient

from ..llm import AiService, AiServiceRegistry


@dataclass(frozen=True)
class AiCommentModel:
    """AI 评论模型登记项：服务名、Spring 侧 AI 用户名、降级文案与模型服务实例"""

    service_name: str
    user_id: int
    service: AiService


def _extract_tags_sync(text: str, topK: int) -> list[str]:
    """同步调用 jieba 提取关键词，返回标签列表"""
    return cast(list[str], jieba.analyse.extract_tags(text, topK=topK))


class GenerateService:
    """生成 Service"""

    def __init__(
        self,
        spring_client: SpringClient,
        logger: LoggerProtocol,
        registry: AiServiceRegistry | None = None,
    ) -> None:
        self._spring_client = spring_client
        self._logger = logger
        self._registry = registry

    async def extract_tags(self, text: str, topK: int = 5) -> list[str]:
        """
        提取文本中的关键词作为tags
        :param text: 文章内容
        :param topK: 返回关键词数量
        :return: 关键词列表
        """
        # 去除markdown格式符号
        text = re.sub(
            r"(```[\s\S]*?```|`[^`]*`|\!\[[^\]]*\]\([^\)]*\)|\[[^\]]*\]\([^\)]*\)|[#>*_~\-\+\=\[\]`]|\d+\.|\n)",
            " ",
            text,
        )
        text = re.sub(r"\s+", " ", text).strip()
        # jieba 是同步 CPU 密集计算，放入线程池避免阻塞事件循环
        return await asyncio.to_thread(_extract_tags_sync, text, topK=topK)

    @staticmethod
    def _build_comment_data(
        article_id: int, user_id: int, content: str, star: float
    ) -> dict[str, Any]:
        """构造Spring评论接口请求数据（Spring使用SNAKE_CASE反序列化，键名需下划线）"""
        now = datetime.now().isoformat()
        return {
            "article_id": article_id,
            "user_id": user_id,
            "content": content,
            "star": star,
            "create_time": now,
            "update_time": now,
        }

    async def _ai_comment_models(self) -> tuple[AiCommentModel, ...]:
        registry = self._registry
        if registry is None:
            return ()
        configs = [row for row in await registry.configs() if row.enabled]
        services = await asyncio.gather(*(registry.for_config(row) for row in configs))
        return tuple(
            AiCommentModel(row.service_key, row.user_id, model)
            for row, model in zip(configs, services, strict=True)
        )

    def _build_ai_comments(
        self,
        article_id: int,
        models: tuple[AiCommentModel, ...],
        responses: list[Any],
        failed_message: Callable[[str, Any], str],
    ) -> list[dict[str, Any]]:
        comments = []
        for model, response in zip(models, responses, strict=True):
            if not isinstance(response, str) or not response.strip():
                self._logger.error(failed_message(model.service_name, response))
                continue
            content, star = self._parse_ai_comment_response(response)
            if content.strip() and 1 <= star <= 10:
                comments.append(
                    self._build_comment_data(article_id, model.user_id, content, star)
                )
        return comments

    async def _call_models_for_comments(
        self, models: tuple[AiCommentModel, ...], prompt: str
    ) -> list[Any]:
        """并发调用各模型生成评论，单模型异常按返回值透传，由构建阶段降级"""

        async def call_model(model: AiCommentModel) -> Any:
            """单模型评论调用闭包：计时执行 basic_chat，异常时记录耗时日志并返回异常对象交由构建阶段降级"""
            start = time.time()
            try:
                result = await model.service.basic_chat(prompt, raise_on_error=True)
            except Exception as e:
                self._logger.error(
                    Messages.LLM_CALL_FAILED_TIMED(
                        model.service_name, time.time() - start, e
                    )
                )
                return e
            self._logger.info(
                Messages.LLM_CALL_COMPLETED(model.service_name, time.time() - start)
            )
            return result

        responses = await asyncio.gather(
            *(call_model(model) for model in models), return_exceptions=True
        )
        return list(responses)

    async def _call_models_with_reference(
        self,
        models: tuple[AiCommentModel, ...],
        article_content: str,
        reference_content: str,
    ) -> list[Any]:
        """并发调用各模型基于参考文本生成评论，单模型异常按返回值透传"""

        async def call_model(model: AiCommentModel) -> Any:
            """单模型参考评论调用闭包：计时执行 with_reference_chat，异常时记录耗时日志并返回异常对象"""
            start = time.time()
            try:
                result = await model.service.with_reference_chat(
                    article_content, reference_content, raise_on_error=True
                )
            except Exception as e:
                self._logger.error(
                    Messages.LLM_REFERENCE_CALL_FAILED_TIMED(
                        model.service_name, time.time() - start, e
                    )
                )
                return e
            self._logger.info(
                Messages.LLM_REFERENCE_CALL_COMPLETED(
                    model.service_name, time.time() - start
                )
            )
            return result

        responses = await asyncio.gather(
            *(call_model(model) for model in models), return_exceptions=True
        )
        return list(responses)

    async def generate_ai_comments(self, article_id: int) -> None:
        """为文章生成 AI 评论：清理已有 AI 评论后构建评价提示词，并发调用各模型生成评论，最后并行写入 Spring 评论接口"""

        models = await self._ai_comment_models()
        if not models:
            return
        articles = await self._spring_client.get_articles_by_ids([article_id])
        if not articles:
            raise BusinessException(
                Messages.ARTICLE_NOT_EXISTS_ERROR,
                HttpCode.NOT_FOUND,
                Messages.ERROR_ARTICLE_NOT_FOUND,
            )
        article_data = articles[0]
        # 2.2 构建提示词
        prompt = Prompts.ARTICLE_EVALUATION(
            article_data.get("title", ""),
            article_data.get("tags", ""),
            article_data.get("content", ""),
        )
        # 2.3 异步并发调用所有大模型生成AI评论
        self._logger.info(Messages.CONCURRENT_LLM_AI_COMMENT_START(article_id))

        # 记录整体开始时间
        total_start_time = time.time()
        responses = await self._call_models_for_comments(models, prompt)

        # 记录整体结束时间
        total_elapsed = time.time() - total_start_time
        self._logger.info(
            Messages.CONCURRENT_LLM_ALL_COMPLETED(total_elapsed, article_id)
        )

        # 3. 按 AI 用户名解析作者并构建评论，异常返回由构建阶段替换为降级文案
        comments = self._build_ai_comments(
            article_id, models, responses, Messages.LLM_FINAL_FAILED
        )

        if comments:
            await self._spring_client.replace_ai_comments(article_id, comments)
        self._logger.info(Messages.AI_COMMENT_GENERATED_AND_SAVED(article_id))

    async def _run_article_comment_background(
        self, article_id: int, task_func: Callable[[int], Awaitable[None]]
    ) -> None:
        """按文章 ID 串行执行评论生成并限制总耗时，异常只记录日志不外溢"""
        lock_key: str = f"{Defaults.AI_COMMENT_TASK_LOCK_PREFIX}{article_id}"
        async with (
            task_serial_locks.locked(lock_key),
            track_inflight_background_task(),
        ):
            try:
                async with asyncio.timeout(Defaults.AI_COMMENT_TASK_TIMEOUT_SECONDS):
                    await task_func(article_id)
            except TimeoutError:
                self._logger.error(
                    Messages.AI_COMMENT_TASK_TIMEOUT(
                        article_id, Defaults.AI_COMMENT_TASK_TIMEOUT_SECONDS
                    )
                )
            except Exception as error:
                self._logger.error(Messages.AI_COMMENT_TASK_FAILED(article_id, error))

    async def generate_ai_comments_in_background(self, article_id: int) -> None:
        """后台生成 AI 评论"""
        await self._run_article_comment_background(
            article_id, self.generate_ai_comments
        )

    # 定义工具函数解析大模型返回结果
    def _parse_ai_comment_response(self, response: str) -> tuple[str, float]:
        """用正则从模型返回文本提取评价内容和评分，缺失时回退为前 200 字与默认 6 分"""
        content = ""
        star = 6.0
        # 提取评价内容
        content_match = re.search(
            r"评价内容[：:]\s*(.+?)(?=评分|$)", response, re.DOTALL
        )
        if content_match:
            content = content_match.group(1).strip()
        else:
            # 如果没有找到标记，使用整个响应的前200字
            lines = response.split("\n")
            for line in lines:
                if "评分" not in line and line.strip():
                    content += line.strip() + " "
            content = content[:200].strip()

        # 提取评分
        star_match = re.search(r"评分[：:]\s*(\d+(?:\.\d+)?)", response)
        if star_match:
            star = float(star_match.group(1))
        else:
            # 尝试查找任何数字后跟"分"的模式
            score_match = re.search(r"(\d+(?:\.\d+)?)\s*分", response)
            if score_match:
                star = float(score_match.group(1))

        if not content:
            content = response[:200]

        return content, star

    async def generate_ai_comments_with_reference(self, article_id: int) -> None:
        """
        基于权威参考文本生成AI评论
        获取文章的子分类权威参考文本，提取内容，然后调用AI服务进行评价

        Args:
            article_id: 文章ID
            db: 数据库会话
        """
        models = await self._ai_comment_models()
        if not models:
            return
        articles = await self._spring_client.get_articles_by_ids([article_id])
        if not articles:
            self._logger.error(Messages.ARTICLE_NOT_FOUND_WITH_ID(article_id))
            return
        article_data = articles[0]
        # 各模型的评论身份与降级文案在单次调用内固定

        self._logger.info(Messages.REFERENCE_BASED_AI_COMMENT_START(article_id))

        # 3. 获取权威参考文本（通过SpringClient远程调用）
        reference_content = None

        # 获取文章的子分类ID
        sub_category_id = article_data.get("sub_category_id")

        if sub_category_id:
            category_ref = (
                await self._spring_client.get_category_reference_by_sub_category_id(
                    sub_category_id
                )
            )

            if category_ref:
                self._logger.info(
                    Messages.REFERENCE_TEXT_TYPE_FOUND(str(category_ref.get("type")))
                )
                self._logger.info(Messages.REFERENCE_TEXT_DETAIL(category_ref))

                # 4. 根据类型提取内容并使用大模型进行总结
                extractor = get_reference_content_extractor()
                ref_type = category_ref.get("type", "link")
                # 未知类型时保持空串，提取器对空值直接返回空内容
                ref_value: str = ""

                if ref_type == "pdf":
                    ref_value = str(category_ref.get("pdf") or "")
                    self._logger.info(
                        Messages.REFERENCE_PDF_EXTRACTION_START(ref_value)
                    )
                elif ref_type == "link":
                    ref_value = str(category_ref.get("link") or "")
                    self._logger.info(
                        Messages.REFERENCE_LINK_EXTRACTION_START(ref_value)
                    )

                # 定义各大模型的总结函数
                async def summarize_with(model: AiCommentModel, content: str) -> str:
                    """调用指定模型把参考内容总结到 1500 字以内，失败时回退为原文前 1500 字"""
                    try:
                        return await model.service.summarize_content(
                            content, max_length=1500
                        )
                    except Exception as e:
                        self._logger.error(
                            Messages.LLM_SUMMARIZE_FAILED(model.service_name, e)
                        )
                        return content[:1500]

                # 并发调用各大模型对提取的内容进行总结
                summarize_tasks = [
                    extractor.extract_reference_content(
                        ref_type, ref_value, 3000, partial(summarize_with, model)
                    )
                    for model in models
                ]

                summary_results = await asyncio.gather(
                    *summarize_tasks, return_exceptions=True
                )

                # 合并各大模型的总结结果，非字符串结果不参与合并
                summaries = [
                    Messages.LLM_SUMMARY_RESULT_ENTRY(model.service_name, str(result))
                    for model, result in zip(models, summary_results, strict=True)
                    if isinstance(result, str) and result
                ]

                if summaries:
                    reference_content = "\n\n".join(summaries)
                    self._logger.info(
                        Messages.REFERENCE_TEXT_EXTRACTED_AND_SUMMARIZED(
                            len(reference_content)
                        )
                    )
                else:
                    self._logger.warning(
                        Messages.REFERENCE_TEXT_EXTRACTION_FAILED_TYPE(ref_type)
                    )
                    reference_content = Messages.REFERENCE_TEXT_FALLBACK_CONTENT(
                        ref_type, str(ref_value)
                    )
            else:
                self._logger.info(Messages.SUB_CATEGORY_NO_REFERENCE(sub_category_id))
                reference_content = None
        else:
            self._logger.warning(Messages.ARTICLE_NO_SUB_CATEGORY(article_id))
            reference_content = None
        # 如果没有参考文本，使用默认参考提示
        if not reference_content:
            reference_content = Messages.CATEGORY_NO_AUTHORITATIVE_REFERENCE_TEXT_ERROR

        # 5. 构建要评价的内容
        article_content = Prompts.ARTICLE_REFERENCE_CONTENT(
            article_data.get("title", ""),
            article_data.get("tags", ""),
            article_data.get("content", ""),
        )

        # 6. 异步并发调用所有大模型生成AI评论
        self._logger.info(
            Messages.CONCURRENT_LLM_REFERENCE_AI_COMMENT_START(article_id)
        )

        total_start_time = time.time()
        responses = await self._call_models_with_reference(
            models, article_content, reference_content
        )

        total_elapsed = time.time() - total_start_time
        self._logger.info(
            Messages.CONCURRENT_LLM_REFERENCE_ALL_COMPLETED(total_elapsed, article_id)
        )

        # 7. 按 AI 用户名解析作者并构建评论，异常返回由构建阶段替换为降级文案
        comments = self._build_ai_comments(
            article_id, models, responses, Messages.LLM_REFERENCE_FINAL_FAILED
        )

        if comments:
            await self._spring_client.replace_ai_comments(article_id, comments)
        self._logger.info(Messages.REFERENCE_AI_COMMENT_GENERATED_AND_SAVED(article_id))

    async def generate_authority_article_with_ai_summaries(
        self, reference_type: str, reference_value: str
    ) -> dict[str, Any]:
        """
        生成权威文章 - 使用三个大模型并发对提取的内容进行总结

        Args:
            reference_type: "link" 或 "pdf"
            reference_value: 对应的 URL 或路径

        Returns:
            包含三个大模型总结的字典
        """
        try:
            self._logger.info(
                Messages.AUTHORITY_ARTICLE_GENERATION_START(
                    reference_type, reference_value
                )
            )

            # 1. 提取原始内容
            extractor = get_reference_content_extractor()

            if reference_type.lower() == "pdf":
                raw_content = await extractor.extract_pdf_content(
                    reference_value, max_length=3000
                )
            elif reference_type.lower() == "link":
                raw_content = await extractor.extract_link_content(
                    reference_value, max_length=3000
                )
            else:
                self._logger.error(Messages.UNSUPPORTED_REFERENCE_TYPE(reference_type))
                return {
                    "status": "error",
                    "message": Messages.UNSUPPORTED_REFERENCE_TYPE(reference_type),
                }

            if not raw_content:
                self._logger.warning(Messages.REFERENCE_TEXT_EXTRACTION_ERROR)
                return {
                    "status": "error",
                    "message": Messages.REFERENCE_TEXT_EXTRACTION_ERROR,
                }

            self._logger.info(
                Messages.RAW_CONTENT_EXTRACTION_COMPLETED(len(raw_content))
            )

            # 2. 并发调用三个大模型进行总结
            self._logger.info(Messages.CONCURRENT_SUMMARY_MESSAGE)
            total_start_time = time.time()

            models = {
                model.service_name: model.service
                for model in await self._ai_comment_models()
            }

            async def summarize(key: str) -> str | None:
                model = models.get(key)
                if model is None:
                    return None
                start = time.time()
                try:
                    return await model.summarize_content(raw_content, max_length=1500)
                except Exception as error:
                    self._logger.error(
                        Messages.LLM_SUMMARIZE_FAILED_TIMED(
                            key, time.time() - start, error
                        )
                    )
                    return None

            summaries = await asyncio.gather(
                *(summarize(key) for key in ("GLM", "Gemini", "GPT"))
            )

            total_elapsed = time.time() - total_start_time
            self._logger.info(
                Messages.ALL_CONCURRENT_SUMMARIZE_COMPLETED(total_elapsed)
            )

            # 3. 构建返回结果
            result = {
                "status": "success",
                "reference_type": reference_type,
                "reference_value": reference_value,
                "raw_content_length": len(raw_content),
                "raw_content_preview": raw_content[:500] if raw_content else "",
                "summaries": {
                    "glm": {
                        "content": summaries[0],
                        "length": len(summaries[0]) if summaries[0] else 0,
                    },
                    "gemini": {
                        "content": summaries[1],
                        "length": len(summaries[1]) if summaries[1] else 0,
                    },
                    "gpt": {
                        "content": summaries[2],
                        "length": len(summaries[2]) if summaries[2] else 0,
                    },
                },
                "total_execution_time": total_elapsed,
            }

            self._logger.info(Messages.CONCURRENT_AI_CHAT_MESSAGE_SUCCESS)
            return result

        except Exception as e:
            self._logger.error(Messages.AUTHORITY_ARTICLE_GENERATION_EXCEPTION(str(e)))
            return {
                "status": "error",
                "message": Messages.AUTHORITY_ARTICLE_GENERATION_FAILED(str(e)),
            }

    async def generate_ai_comments_with_reference_in_background(
        self, article_id: int
    ) -> None:
        """后台生成带参考文本的 AI 评论"""
        await self._run_article_comment_background(
            article_id, self.generate_ai_comments_with_reference
        )


@lru_cache
def get_generate_service(
    spring_client: SpringClient,
    logger: LoggerProtocol,
    registry: AiServiceRegistry,
) -> GenerateService:
    return GenerateService(spring_client, logger, registry)


@lru_cache
def get_tag_service(
    spring_client: SpringClient, logger: LoggerProtocol
) -> GenerateService:
    return GenerateService(spring_client, logger)
