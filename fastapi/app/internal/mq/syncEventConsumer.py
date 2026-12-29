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

from app.core.base import Logger
from app.core.constants import Messages, RabbitQueues, SyncConstants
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

    async def start(self) -> None:
        """在 RabbitMQ 连接可用时声明同步拓扑并启动三个队列消费者"""
        self._stopped = False
        connection = self._client.connection
        if connection is None or connection.is_closed:
            return
        async with self._start_lock:
            if self._stopped or self._consumers:
                return
            if not self._reconnect_registered:
                connection.reconnect_callbacks.add(self._on_reconnect)
                self._reconnect_registered = True
            await self._open_consumers(connection)

    async def stop(self) -> None:
        """停止消费者并关闭监听通道，保留 RabbitMQ 客户端供其他能力复用"""
        self._stopped = True
        async with self._start_lock:
            await self._close_consumers()

    async def _open_consumers(self, connection: AbstractRobustConnection) -> None:
        """每个目标使用独立通道与 prefetch_count=1，保证目标内部按序且跨目标不互相阻塞"""
        for queue_name, target in _sync_queue_definitions():
            channel = await connection.channel()
            self._channels.append(channel)
            await channel.set_qos(prefetch_count=1)
            queue = await channel.declare_queue(queue_name, durable=True)
            callback = partial(self._consume_message, target=target)
            consumer_tag = await queue.consume(callback, no_ack=False)
            self._consumers.append((queue, consumer_tag))
            Logger.info(Messages.SYNC_EVENT_CONSUMER_STARTED(target))

    async def _close_consumers(self) -> None:
        """取消所有消费者并关闭全部监听通道"""
        for queue, consumer_tag in self._consumers:
            with suppress(Exception):
                await queue.cancel(consumer_tag)
        self._consumers.clear()
        channels = self._channels
        self._channels = []
        for channel in channels:
            if not channel.is_closed:
                with suppress(Exception):
                    await channel.close()

    async def _on_reconnect(self, _: Any) -> None:
        """RabbitMQ 重连后重新声明同步拓扑并恢复三个队列消费者"""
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
                Logger.error(Messages.SYNC_EVENT_RECONNECT_FAILED(error))

    async def _consume_message(
        self,
        message: AbstractIncomingMessage,
        target: str,
    ) -> None:
        """校验并分发单条同步事件，成功确认、非法丢弃、失败按重投状态拒绝"""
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
        except Exception as error:
            if message.redelivered:
                Logger.error(
                    Messages.SYNC_EVENT_HANDLER_FAILED(target, event.event_id, error)
                )
                await message.reject(requeue=False)
            else:
                Logger.warning(Messages.SYNC_EVENT_RETRY(target, event.event_id, error))
                await message.reject(requeue=True)
            return
        await message.ack()
