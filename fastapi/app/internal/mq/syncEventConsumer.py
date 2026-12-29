from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from functools import partial
from typing import Any, Optional

from aio_pika.abc import (
    AbstractChannel,
    AbstractIncomingMessage,
    AbstractQueue,
    AbstractRobustConnection,
)
from pydantic import ValidationError

from app.core.base import (
    DistributedLockTimeoutError,
    Logger,
    track_inflight_background_task,
)
from app.core.constants import Defaults, Messages, RabbitQueues, SyncConstants
from app.core.db import RabbitMQClient
from app.internal.clients import get_nestjs_client, get_spring_client
from app.internal.schemas import SyncEventMessage
from app.internal.tasks import (
    export_article_vectors_by_changes_async,
    sync_neo4j_changes_async,
    sync_warehouse_event_async,
)

SyncEventHandler = Callable[[SyncEventMessage], Awaitable[None]]


class SyncEventInvalidError(ValueError):
    """同步事件消息格式或契约字段非法"""


async def _reject_failed_delivery(
    message: AbstractIncomingMessage,
    target: str,
    event_id: str,
    error: Exception,
) -> None:
    """按临时失败策略拒绝处理异常的消息：首次重投，重投仍失败丢弃，绝不误确认"""
    if message.redelivered:
        Logger.error(Messages.SYNC_EVENT_HANDLER_FAILED(target, event_id, error))
        await message.reject(requeue=False)
    else:
        Logger.warning(Messages.SYNC_EVENT_RETRY(target, event_id, error))
        await message.reject(requeue=True)


def _sync_queue_definitions() -> tuple[tuple[str, str], ...]:
    """返回同步消费队列与目标标识定义"""
    return (
        (RabbitQueues.VECTOR_SYNC, SyncConstants.TARGET_VECTOR),
        (RabbitQueues.NEO4J_SYNC, SyncConstants.TARGET_NEO4J),
        (RabbitQueues.WAREHOUSE_SYNC, SyncConstants.TARGET_WAREHOUSE),
    )


async def declare_sync_topology(channel: AbstractChannel) -> dict[str, AbstractQueue]:
    """声明三个同步主持久队列，返回按目标索引的主队列"""
    queues: dict[str, AbstractQueue] = {}
    for queue_name, target in _sync_queue_definitions():
        queues[target] = await channel.declare_queue(queue_name, durable=True)
    return queues


def parse_sync_event(body: bytes) -> SyncEventMessage:
    """解析同步事件 JSON 消息并转换为消息模型"""
    try:
        return SyncEventMessage.model_validate_json(body)
    except ValidationError as error:
        raise SyncEventInvalidError(Messages.SYNC_EVENT_INVALID_ERROR) from error


def validate_sync_event(event: SyncEventMessage, expected_target: str) -> None:
    """校验同步事件版本、目标、资源、变更类型、主键与发生时间"""
    resource = event.resource
    if (
        event.schema_version != SyncConstants.SCHEMA_VERSION
        or not event.event_id
        or event.target != expected_target
        or resource not in SyncConstants.ALLOWED_RESOURCES
        or (
            expected_target == SyncConstants.TARGET_VECTOR
            and resource != SyncConstants.RESOURCE_ARTICLES
        )
        or event.change_type not in SyncConstants.ALLOWED_CHANGE_TYPES
        or not event.ids
        or any(item <= 0 for item in event.ids)
        or not event.occurred_at
    ):
        raise SyncEventInvalidError(Messages.SYNC_EVENT_INVALID_ERROR)


async def _handle_vector_event(event: SyncEventMessage) -> None:
    """按 MQ 向量事件执行文章向量精确同步"""
    await export_article_vectors_by_changes_async(event.change_type, event.ids)


async def _handle_neo4j_event(event: SyncEventMessage) -> None:
    """按 MQ 图谱事件执行 Neo4j 精确同步"""
    await sync_neo4j_changes_async([event.model_dump()])


async def _handle_warehouse_event(event: SyncEventMessage) -> None:
    """按 MQ 数仓事件执行对应资源局部同步"""
    await sync_warehouse_event_async(
        get_spring_client(), get_nestjs_client(), event.model_dump()
    )


def build_default_sync_handlers() -> dict[str, SyncEventHandler]:
    """构建向量、图谱与数仓三个同步目标的默认处理器映射"""
    return {
        SyncConstants.TARGET_VECTOR: _handle_vector_event,
        SyncConstants.TARGET_NEO4J: _handle_neo4j_event,
        SyncConstants.TARGET_WAREHOUSE: _handle_warehouse_event,
    }


class SyncEventConsumerManager:
    """管理 FastAPI 侧三个同步队列消费者的声明、消费、重连与停止"""

    def __init__(
        self,
        rabbit_client: RabbitMQClient,
        handlers: Optional[dict[str, SyncEventHandler]] = None,
    ) -> None:
        """注入 RabbitMQ 客户端与可选事件处理器映射"""
        self._client: RabbitMQClient = rabbit_client
        self._handlers: dict[str, SyncEventHandler] = (
            handlers if handlers is not None else build_default_sync_handlers()
        )
        self._channels: list[AbstractChannel] = []
        self._consumers: list[tuple[AbstractQueue, str]] = []
        self._start_lock: asyncio.Lock = asyncio.Lock()
        self._reconnect_registered: bool = False
        self._stopped: bool = False
        self._started: bool = False
        self._inflight: set[asyncio.Task[Any]] = set()

    async def start(self) -> None:
        """在 RabbitMQ 连接可用时声明同步拓扑并启动三个队列消费者"""
        self._stopped = False
        connection = self._client.connection
        if connection is None or connection.is_closed:
            return
        async with self._start_lock:
            if self._stopped or self._started:
                return
            if not self._reconnect_registered:
                connection.reconnect_callbacks.add(self._on_reconnect)
                self._reconnect_registered = True
            await self._open_consumers(connection)

    async def stop(self) -> None:
        """先取消消费停止接收新消息，有界等待在途回调完成后再关闭监听通道"""
        self._stopped = True
        async with self._start_lock:
            await self._close_consumers()

    async def _open_consumers(self, connection: AbstractRobustConnection) -> None:
        """每个目标独立通道与 prefetch_count=1 打开消费者，部分失败时完整回滚已打开资源"""
        opened_channels: list[AbstractChannel] = []
        opened_consumers: list[tuple[AbstractQueue, str]] = []
        try:
            for queue_name, target in _sync_queue_definitions():
                channel = await connection.channel()
                opened_channels.append(channel)
                await channel.set_qos(prefetch_count=1)
                queue = await channel.declare_queue(queue_name, durable=True)
                callback = partial(self._consume_message, target=target)
                consumer_tag = await queue.consume(callback, no_ack=False)
                opened_consumers.append((queue, consumer_tag))
        except Exception:
            for queue, consumer_tag in opened_consumers:
                with suppress(Exception):
                    await queue.cancel(consumer_tag)
            for channel in opened_channels:
                if not channel.is_closed:
                    with suppress(Exception):
                        await channel.close()
            self._channels = []
            self._consumers = []
            self._started = False
            raise

        self._channels = opened_channels
        self._consumers = opened_consumers
        self._started = True
        for _, target in _sync_queue_definitions():
            Logger.info(Messages.SYNC_EVENT_CONSUMER_STARTED(target))

    async def _close_consumers(self) -> None:
        """取消所有消费者停止新消息进入，有界等待在途回调退出后再关闭全部监听通道"""
        consumers = self._consumers
        self._consumers = []
        self._started = False
        for queue, consumer_tag in consumers:
            with suppress(Exception):
                await queue.cancel(consumer_tag)
        await self._wait_inflight_callbacks()
        channels = self._channels
        self._channels = []
        for channel in channels:
            if not channel.is_closed:
                with suppress(Exception):
                    await channel.close()

    async def _wait_inflight_callbacks(self) -> None:
        """在默认消费停止超时上限内等待在途回调完成，超时只告警不取消在途写库"""
        loop = asyncio.get_running_loop()
        deadline: float = loop.time() + Defaults.MQ_CONSUMER_STOP_TIMEOUT_SECONDS
        while True:
            pending: set[asyncio.Task[Any]] = {
                task for task in self._inflight if not task.done()
            }
            if not pending:
                return
            remaining: float = deadline - loop.time()
            if remaining <= 0:
                break
            await asyncio.wait(
                pending, timeout=remaining, return_when=asyncio.FIRST_COMPLETED
            )
        stuck: set[asyncio.Task[Any]] = {
            task for task in self._inflight if not task.done()
        }
        if stuck:
            Logger.warning(Messages.SYNC_EVENT_CONSUMER_INFLIGHT_STUCK(len(stuck)))

    async def _on_reconnect(self, _: Any) -> None:
        """RabbitMQ 重连后重新声明同步拓扑并恢复三个队列消费者，失败保留未启动标志便于重试"""
        if self._stopped:
            return
        async with self._start_lock:
            if self._stopped:
                return
            try:
                await self._close_consumers()
                connection = self._client.connection
                if connection is None or connection.is_closed:
                    return
                await self._open_consumers(connection)
            except Exception as error:
                self._started = False
                Logger.error(Messages.SYNC_EVENT_RECONNECT_FAILED(error))

    async def _consume_message(
        self,
        message: AbstractIncomingMessage,
        target: str,
    ) -> None:
        """登记在途回调任务并执行消息处理，结束时清理在途登记"""
        current: Optional[asyncio.Task[Any]] = asyncio.current_task()
        if current is not None:
            self._inflight.add(current)
        try:
            await self._process_message(message, target)
        finally:
            if current is not None:
                self._inflight.discard(current)

    async def _process_message(
        self,
        message: AbstractIncomingMessage,
        target: str,
    ) -> None:
        """校验并分发单条同步事件：成功确认、非法丢弃、锁超时始终重投、业务异常按首次重投/重投丢弃策略拒绝"""
        async with track_inflight_background_task():
            try:
                event = parse_sync_event(message.body)
                validate_sync_event(event, target)
            except SyncEventInvalidError as error:
                Logger.warning(Messages.SYNC_EVENT_INVALID(target, str(error)))
                await message.reject(requeue=False)
                return
            handler = self._handlers.get(target)
            if handler is None:
                Logger.warning(Messages.SYNC_EVENT_INVALID(target, target))
                await message.reject(requeue=False)
                return
            try:
                await handler(event)
            except DistributedLockTimeoutError as error:
                Logger.warning(Messages.SYNC_EVENT_RETRY(target, event.event_id, error))
                await message.reject(requeue=True)
                return
            except Exception as error:
                await _reject_failed_delivery(message, target, event.event_id, error)
                return
            await message.ack()
