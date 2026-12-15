from dataclasses import dataclass
from time import monotonic
from typing import Any, Optional, TYPE_CHECKING
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.outputs import LLMResult

from app.core.base import Logger
from app.core.constants import Messages
from app.core.middleware import get_current_user_id

if TYPE_CHECKING:
    from app.internal.services.llm.aiCallRecorder import AiCallRecorder


@dataclass
class _PendingCall:
    """单次模型调用的待落库状态"""

    started_at: float
    scene: str
    user_id: Optional[int]
    input_chars: int
    output_chars: int = 0
    streaming: bool = False


def _extract_text(content: Any) -> str:
    """把消息内容或内容块提取为可计数的纯文本"""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(str(block.get("text") or ""))
                elif "content" in block:
                    parts.append(_extract_text(block.get("content")))
            else:
                parts.append(_extract_text(getattr(block, "text", block)))
        return "".join(parts)
    if isinstance(content, dict):
        return str(content.get("text") or content.get("content") or "")
    if hasattr(content, "content"):
        return _extract_text(content.content)
    return str(content)


def _extract_messages_text(messages: Any) -> str:
    """提取一次模型调用传入的全部消息文本"""
    parts: list[str] = []
    for message_list in messages or []:
        if not isinstance(message_list, (list, tuple)):
            parts.append(_extract_text(getattr(message_list, "content", message_list)))
            continue
        for message in message_list:
            parts.append(_extract_text(getattr(message, "content", message)))
    return "".join(parts)


def _extract_output_text(response: LLMResult) -> str:
    """提取模型响应中的全部生成文本"""
    parts: list[str] = []
    for generations in response.generations or []:
        for generation in generations:
            message = getattr(generation, "message", None)
            if message is not None:
                parts.append(_extract_text(getattr(message, "content", "")))
            else:
                parts.append(_extract_text(getattr(generation, "text", "")))
    return "".join(parts)


def _to_non_negative_int(value: Any) -> int:
    """把 token 计数转换为非负整数，非法值归零"""
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def _extract_token_usage(response: LLMResult) -> tuple[int, int]:
    """优先从 LLMResult 提取 token 用量，缺失时回退读取消息元数据"""
    llm_output = response.llm_output or {}
    usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
    input_tokens = _to_non_negative_int(
        usage.get("prompt_tokens", usage.get("input_tokens"))
    )
    output_tokens = _to_non_negative_int(
        usage.get("completion_tokens", usage.get("output_tokens"))
    )
    if input_tokens or output_tokens:
        return input_tokens, output_tokens

    for generations in response.generations or []:
        for generation in generations:
            message = getattr(generation, "message", None)
            if message is None:
                continue
            usage_metadata = getattr(message, "usage_metadata", None) or {}
            if usage_metadata:
                return (
                    _to_non_negative_int(usage_metadata.get("input_tokens")),
                    _to_non_negative_int(usage_metadata.get("output_tokens")),
                )
            response_metadata = getattr(message, "response_metadata", None) or {}
            token_usage = response_metadata.get("token_usage") or {}
            if token_usage:
                return (
                    _to_non_negative_int(token_usage.get("prompt_tokens")),
                    _to_non_negative_int(token_usage.get("completion_tokens")),
                )
    return 0, 0


class AiCallCallbackHandler(AsyncCallbackHandler):
    """LangChain 模型调用回调，把每次调用模型服务写入 AI 调用审计表"""

    def __init__(
        self,
        recorder: Optional["AiCallRecorder"],
        provider: str,
        model_name: str,
        default_scene: str = "llm_call",
    ) -> None:
        """注入调用记录器、提供方与模型名，按 run_id 隔离并发调用状态"""
        self._recorder = recorder
        self._provider = provider
        self._model_name = model_name
        self._default_scene = default_scene
        self._pending: dict[UUID, _PendingCall] = {}

    async def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[Any]],
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        metadata: Optional[dict[str, Any]] = None,
        **kwargs: Any,
    ) -> None:
        """在模型调用开始时登记耗时起点、场景、用户与输入字符数"""
        if self._recorder is None:
            return
        self._pending[run_id] = _PendingCall(
            started_at=monotonic(),
            scene=self._resolve_scene(metadata),
            user_id=get_current_user_id(),
            input_chars=len(_extract_messages_text(messages)),
        )

    async def on_llm_new_token(
        self,
        token: str,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """收到流式分片时标记为流式调用并累计输出字符数"""
        state = self._pending.get(run_id)
        if state is None:
            return
        state.streaming = True
        state.output_chars += len(str(token or ""))

    async def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """在模型调用成功结束时写入审计记录，输出字符优先取响应正文"""
        state = self._pending.pop(run_id, None)
        if state is None or self._recorder is None:
            return
        output_text = _extract_output_text(response)
        input_tokens, output_tokens = _extract_token_usage(response)
        await self._write(
            run_id=run_id,
            state=state,
            status="success",
            output_chars=max(len(output_text), state.output_chars),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            error_message=None,
        )

    async def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: Optional[UUID] = None,
        tags: Optional[list[str]] = None,
        **kwargs: Any,
    ) -> None:
        """在模型调用失败时写入失败审计记录并清理待处理状态"""
        state = self._pending.pop(run_id, None)
        if state is None or self._recorder is None:
            return
        await self._write(
            run_id=run_id,
            state=state,
            status="failed",
            output_chars=state.output_chars,
            input_tokens=0,
            output_tokens=0,
            error_message=str(error),
        )

    def _resolve_scene(self, metadata: Optional[dict[str, Any]]) -> str:
        """从运行元数据解析调用场景，缺失时回落到默认场景并截断到列宽"""
        raw_scene = (metadata or {}).get("scene")
        scene = str(raw_scene or self._default_scene).strip() or self._default_scene
        return scene[:32]

    async def _write(
        self,
        *,
        run_id: UUID,
        state: _PendingCall,
        status: str,
        output_chars: int,
        input_tokens: int,
        output_tokens: int,
        error_message: Optional[str],
    ) -> None:
        """把一次调用状态写入记录器，审计异常只记录告警不影响模型调用"""
        recorder = self._recorder
        if recorder is None:
            return
        try:
            await recorder.record(
                run_id=str(run_id),
                user_id=state.user_id,
                scene=state.scene,
                provider=self._provider,
                model=self._model_name,
                streaming=state.streaming,
                status=status,
                duration_ms=max(int((monotonic() - state.started_at) * 1000), 0),
                input_chars=state.input_chars,
                output_chars=output_chars,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                error_message=error_message,
            )
        except Exception as error:
            Logger.warning(Messages.AI_CALL_RECORD_SAVED_FAILED(error))
