import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.constants import RabbitQueues, SyncConstants
from app.core.db import RabbitMQClient
from app.internal.mq import (
    SyncEventConsumerManager,
    SyncEventInvalidError,
    build_default_sync_handlers,
    declare_sync_topology,
    parse_sync_event,
    syncEventConsumer as consumer_module,
    validate_sync_event,
)
from app.internal.schemas import SyncEventMessage


class _FakeCallbacks:
    """替代 aio_pika 重连回调集合"""

    def __init__(self) -> None:
        self.callbacks: list[Callable[[Any], Awaitable[None]]] = []

    def add(self, callback: Callable[[Any], Awaitable[None]]) -> None:
        self.callbacks.append(callback)


class _FakeExchange:
    """记录交换机声明参数"""

    def __init__(self, name: str, kind: Any, durable: bool) -> None:
        self.name = name
        self.kind = kind
        self.durable = durable


class _FakeQueue:
    """记录队列声明、绑定、消费与取消调用"""

    def __init__(self, name: str, durable: bool, arguments: Any) -> None:
        self.name = name
        self.durable = durable
        self.arguments = arguments
        self.bindings: list[tuple[Any, str]] = []
        self.consumed: list[tuple[Callable[[Any], Awaitable[Any]], bool]] = []
        self.cancelled: list[str] = []

    async def bind(self, exchange: Any, routing_key: str = "") -> None:
        self.bindings.append((exchange, routing_key))

    async def consume(
        self,
        callback: Callable[[Any], Awaitable[Any]],
        no_ack: bool = False,
    ) -> str:
        tag = f"{self.name}-tag-{len(self.consumed) + 1}"
        self.consumed.append((callback, no_ack))
        return tag

    async def cancel(self, consumer_tag: str) -> None:
        self.cancelled.append(consumer_tag)


class _FakeChannel:
    """替代 aio_pika 通道并记录全部声明调用"""

    def __init__(self) -> None:
        self.is_closed = False
        self.exchanges: list[_FakeExchange] = []
        self.declared: list[_FakeQueue] = []
        self.queues: dict[str, _FakeQueue] = {}
        self.qos: list[int] = []
        self.close_calls = 0

    async def declare_exchange(
        self,
        name: str,
        type: Any,
        durable: bool = False,
    ) -> _FakeExchange:
        exchange = _FakeExchange(name, type, durable)
        self.exchanges.append(exchange)
        return exchange

    async def declare_queue(
        self,
        name: str,
        durable: bool = False,
        arguments: Any = None,
    ) -> _FakeQueue:
        queue = _FakeQueue(name, durable, arguments)
        self.declared.append(queue)
        self.queues[name] = queue
        return queue

    async def set_qos(self, prefetch_count: int) -> None:
        self.qos.append(prefetch_count)

    async def close(self) -> None:
        self.close_calls += 1
        self.is_closed = True


class _FakeConnection:
    """替代 aio_pika 连接，返回可观测假通道"""

    def __init__(self) -> None:
        self.is_closed = False
        self.channels: list[_FakeChannel] = []
        self.reconnect_callbacks = _FakeCallbacks()

    async def channel(self) -> _FakeChannel:
        channel = _FakeChannel()
        self.channels.append(channel)
        return channel

    async def close(self) -> None:
        self.is_closed = True


class _FakeMessage:
    """替代 aio_pika 消息，记录 ack 与 reject 参数"""

    def __init__(self, body: bytes, *, redelivered: bool = False) -> None:
        self.body = body
        self.redelivered = redelivered
        self.ack_called = False
        self.reject_calls: list[bool] = []

    async def ack(self) -> None:
        self.ack_called = True

    async def reject(self, requeue: bool = False) -> None:
        self.reject_calls.append(requeue)


def _valid_event_dict(
    target: str = SyncConstants.TARGET_VECTOR,
    resource: str = SyncConstants.RESOURCE_ARTICLES,
) -> dict[str, Any]:
    """构造合法同步事件字典"""
    return {
        "schema_version": SyncConstants.SCHEMA_VERSION,
        "event_id": "evt-1",
        "target": target,
        "resource": resource,
        "change_type": SyncConstants.CHANGE_UPDATE,
        "ids": [7],
        "action": "edit",
        "trigger_user_id": 3,
        "trigger_username": "tester",
        "occurred_at": "2026-12-19T16:49:28.638",
    }


def _valid_message(
    target: str = SyncConstants.TARGET_VECTOR,
    resource: str = SyncConstants.RESOURCE_ARTICLES,
    *,
    redelivered: bool = False,
) -> _FakeMessage:
    """构造携带合法事件 JSON 的假消息"""
    return _FakeMessage(
        json.dumps(_valid_event_dict(target, resource)).encode("utf-8"),
        redelivered=redelivered,
    )


def _manager_with_handlers(
    handlers: dict[str, Callable[[SyncEventMessage], Awaitable[None]]],
) -> tuple[SyncEventConsumerManager, RabbitMQClient, _FakeConnection]:
    """构造使用假连接与指定处理器的消费者管理器"""
    client = RabbitMQClient()
    client.connection = _FakeConnection()
    client.channel = None
    return SyncEventConsumerManager(client, handlers), client, client.connection


@pytest.mark.anyio
async def test_declare_sync_topology_declares_three_durable_queues() -> None:
    channel = _FakeChannel()

    queues = await declare_sync_topology(channel)

    assert channel.exchanges == []
    expected = {
        SyncConstants.TARGET_VECTOR: (RabbitQueues.VECTOR_SYNC, "vector-sync-queue"),
        SyncConstants.TARGET_NEO4J: (RabbitQueues.NEO4J_SYNC, "neo4j-sync-queue"),
        SyncConstants.TARGET_WAREHOUSE: (
            RabbitQueues.WAREHOUSE_SYNC,
            "warehouse-sync-queue",
        ),
    }
    assert set(queues) == set(expected)
    for target, (queue_name, _) in expected.items():
        main_queue = queues[target]
        assert main_queue.name == queue_name
        assert main_queue.durable is True
        assert main_queue.arguments is None
    assert {queue.name for queue in channel.declared} == {
        queue_name for queue_name, _ in expected.values()
    }


def test_parse_and_validate_sync_event_contract() -> None:
    event = parse_sync_event(json.dumps(_valid_event_dict()).encode("utf-8"))
    validate_sync_event(event, SyncConstants.TARGET_VECTOR)
    assert event.event_id == "evt-1"

    with pytest.raises(SyncEventInvalidError):
        parse_sync_event(b"not-json")

    invalid_cases = [
        {**event.model_dump(), "schema_version": 9},
        {**event.model_dump(), "event_id": ""},
        {**event.model_dump(), "target": SyncConstants.TARGET_WAREHOUSE},
        {**event.model_dump(), "resource": "comments"},
        {**event.model_dump(), "change_type": "unknown"},
        {**event.model_dump(), "ids": []},
        {**event.model_dump(), "ids": [0]},
        {**event.model_dump(), "occurred_at": ""},
    ]
    for payload in invalid_cases:
        with pytest.raises(SyncEventInvalidError):
            validate_sync_event(
                SyncEventMessage.model_validate(payload),
                SyncConstants.TARGET_VECTOR,
            )


@pytest.mark.anyio
async def test_start_consumes_all_targets_and_stop_cancels_channels() -> None:
    handlers = {
        SyncConstants.TARGET_VECTOR: AsyncMock(),
        SyncConstants.TARGET_NEO4J: AsyncMock(),
        SyncConstants.TARGET_WAREHOUSE: AsyncMock(),
    }
    manager, _, connection = _manager_with_handlers(handlers)

    await manager.start()

    assert len(connection.channels) == 3
    assert all(channel.qos == [1] for channel in connection.channels)
    queue_names = (
        RabbitQueues.VECTOR_SYNC,
        RabbitQueues.NEO4J_SYNC,
        RabbitQueues.WAREHOUSE_SYNC,
    )
    for index, queue_name in enumerate(queue_names):
        channel = connection.channels[index]
        assert set(channel.queues) == {queue_name}
        queue = channel.queues[queue_name]
        assert len(queue.consumed) == 1
        assert queue.consumed[0][1] is False

    await manager.stop()

    assert all(channel.close_calls == 1 for channel in connection.channels)
    assert all(
        connection.channels[index].queues[name].cancelled == [f"{name}-tag-1"]
        for index, name in enumerate(queue_names)
    )


# 并发 start 不会重复注册重连回调或重复消费同一队列
@pytest.mark.anyio
async def test_start_serializes_concurrent_registration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handlers = {SyncConstants.TARGET_VECTOR: AsyncMock()}
    manager, _, connection = _manager_with_handlers(handlers)
    original_channel = connection.channel

    async def channel_with_yield() -> _FakeChannel:
        """在通道创建处让出控制权，制造并发 start 交错"""
        await asyncio.sleep(0)
        return await original_channel()

    monkeypatch.setattr(connection, "channel", channel_with_yield)

    await asyncio.gather(manager.start(), manager.start())

    assert len(connection.channels) == 3
    assert len(connection.reconnect_callbacks.callbacks) == 1
    assert len(connection.channels[0].queues[RabbitQueues.VECTOR_SYNC].consumed) == 1


@pytest.mark.anyio
async def test_start_skips_when_rabbit_connection_unavailable() -> None:
    client = RabbitMQClient()
    manager = SyncEventConsumerManager(client, {})

    await manager.start()

    assert client.connection is None


@pytest.mark.anyio
async def test_consume_acks_valid_event_for_matching_queue() -> None:
    handler = AsyncMock()
    manager, _, connection = _manager_with_handlers(
        {SyncConstants.TARGET_VECTOR: handler}
    )
    await manager.start()
    queue = connection.channels[0].queues[RabbitQueues.VECTOR_SYNC]
    callback = queue.consumed[0][0]
    message = _valid_message()

    await callback(message)

    assert message.ack_called is True
    assert message.reject_calls == []
    handler.assert_awaited_once()
    event = handler.await_args.args[0]
    assert event.resource == SyncConstants.RESOURCE_ARTICLES
    assert event.ids == [7]


@pytest.mark.anyio
async def test_consume_rejects_invalid_event_without_requeue() -> None:
    handler = AsyncMock()
    manager, _, connection = _manager_with_handlers(
        {SyncConstants.TARGET_VECTOR: handler}
    )
    await manager.start()
    queue = connection.channels[0].queues[RabbitQueues.VECTOR_SYNC]
    callback = queue.consumed[0][0]
    message = _FakeMessage(b"not-json")

    await callback(message)
    assert message.reject_calls == [False]
    assert message.ack_called is False
    handler.assert_not_awaited()

    wrong_target = _valid_message(target=SyncConstants.TARGET_NEO4J)
    await callback(wrong_target)
    assert wrong_target.reject_calls == [False]


@pytest.mark.anyio
async def test_consume_retries_first_failure_and_discards_redelivery() -> None:
    handler = AsyncMock(side_effect=RuntimeError("sync failed"))
    manager, _, connection = _manager_with_handlers(
        {SyncConstants.TARGET_VECTOR: handler}
    )
    await manager.start()
    queue = connection.channels[0].queues[RabbitQueues.VECTOR_SYNC]
    callback = queue.consumed[0][0]

    first = _valid_message(redelivered=False)
    await callback(first)
    assert first.reject_calls == [True]
    assert first.ack_called is False

    second = _valid_message(redelivered=True)
    await callback(second)
    assert second.reject_calls == [False]


@pytest.mark.anyio
async def test_reconnect_reopens_consumers_and_stopped_manager_does_not() -> None:
    handler = AsyncMock()
    manager, _, connection = _manager_with_handlers(
        {SyncConstants.TARGET_VECTOR: handler}
    )
    await manager.start()
    reconnect_callback = connection.reconnect_callbacks.callbacks[0]

    await reconnect_callback(None)
    assert len(connection.channels) == 6
    assert all(channel.close_calls == 1 for channel in connection.channels[:3])
    assert (
        len(connection.channels[3].queues[RabbitQueues.VECTOR_SYNC].consumed) == 1
    )

    await manager.stop()
    await reconnect_callback(None)
    assert len(connection.channels) == 6


@pytest.mark.anyio
async def test_default_handlers_dispatch_to_existing_task_logic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vector_sync = AsyncMock()
    neo4j_sync = AsyncMock()
    warehouse_sync = AsyncMock()
    spring_client = AsyncMock()
    nestjs_client = AsyncMock()
    monkeypatch.setattr(
        consumer_module, "export_article_vectors_by_changes_async", vector_sync
    )
    monkeypatch.setattr(consumer_module, "sync_neo4j_changes_async", neo4j_sync)
    monkeypatch.setattr(consumer_module, "sync_warehouse_event_async", warehouse_sync)
    monkeypatch.setattr(consumer_module, "get_spring_client", lambda: spring_client)
    monkeypatch.setattr(consumer_module, "get_nestjs_client", lambda: nestjs_client)
    handlers = build_default_sync_handlers()
    vector_event = SyncEventMessage.model_validate(_valid_event_dict())
    neo4j_event = SyncEventMessage.model_validate(
        _valid_event_dict(SyncConstants.TARGET_NEO4J, "likes")
    )
    warehouse_event = SyncEventMessage.model_validate(
        _valid_event_dict(SyncConstants.TARGET_WAREHOUSE, "comments")
    )

    await handlers[SyncConstants.TARGET_VECTOR](vector_event)
    await handlers[SyncConstants.TARGET_NEO4J](neo4j_event)
    await handlers[SyncConstants.TARGET_WAREHOUSE](warehouse_event)

    vector_sync.assert_awaited_once_with("update", [7])
    neo4j_sync.assert_awaited_once_with([neo4j_event.model_dump()])
    warehouse_sync.assert_awaited_once_with(
        spring_client, nestjs_client, warehouse_event.model_dump()
    )
