import asyncio
import json
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.base import DistributedLockTimeoutError, Logger
from app.core.constants import Defaults, RabbitQueues, SyncConstants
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
    assert len(connection.channels[3].queues[RabbitQueues.VECTOR_SYNC].consumed) == 1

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


@pytest.mark.anyio
async def test_partial_open_failure_rolls_back_channels_and_allows_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """第 2 个通道创建失败时回滚已打开的通道与消费者并清空 _consumers，后续 start 可重试成功"""
    handlers = {
        SyncConstants.TARGET_VECTOR: AsyncMock(),
        SyncConstants.TARGET_NEO4J: AsyncMock(),
        SyncConstants.TARGET_WAREHOUSE: AsyncMock(),
    }
    manager, _, connection = _manager_with_handlers(handlers)
    original_channel = connection.channel
    calls = 0

    async def flaky_channel() -> _FakeChannel:
        """第一次正常返回，第二次抛错制造半开失败"""
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("channel open failed")
        return await original_channel()

    monkeypatch.setattr(connection, "channel", flaky_channel)
    with pytest.raises(RuntimeError, match="channel open failed"):
        await manager.start()

    assert manager._consumers == []
    assert manager._channels == []
    assert len(connection.channels) == 1
    assert connection.channels[0].is_closed is True
    first_queue = connection.channels[0].queues[RabbitQueues.VECTOR_SYNC]
    assert first_queue.cancelled == [f"{RabbitQueues.VECTOR_SYNC}-tag-1"]

    monkeypatch.setattr(connection, "channel", original_channel)
    await manager.start()
    assert len(manager._consumers) == 3
    assert len(manager._channels) == 3
    assert manager._started is True
    await manager.stop()


@pytest.mark.anyio
async def test_reconnect_partial_failure_leaves_not_started_and_start_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """重连打开消费者部分失败时保留未启动标志，后续 start 能重新打开全部消费者"""
    manager, _, connection = _manager_with_handlers(
        {SyncConstants.TARGET_VECTOR: AsyncMock()}
    )
    await manager.start()
    reconnect_callback = connection.reconnect_callbacks.callbacks[0]
    original_channel = connection.channel
    fail_next = True

    async def flaky_channel() -> _FakeChannel:
        """下一轮重连的第一个通道直接抛错"""
        nonlocal fail_next
        if fail_next:
            fail_next = False
            raise RuntimeError("reconnect channel failed")
        return await original_channel()

    monkeypatch.setattr(connection, "channel", flaky_channel)
    await reconnect_callback(None)
    assert manager._started is False
    assert manager._consumers == []
    assert manager._channels == []

    monkeypatch.setattr(connection, "channel", original_channel)
    await manager.start()
    assert manager._started is True
    assert len(manager._consumers) == 3
    await manager.stop()


@pytest.mark.anyio
async def test_stop_waits_inflight_callback_before_closing_channels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """stop 先取消 consumer 再有界等待在途回调完成，之后才关闭 channel，回调不被硬取消"""
    order: list[str] = []
    handler_started = asyncio.Event()
    release_handler = asyncio.Event()
    cancels_done = asyncio.Event()

    async def slow_handler(_event: SyncEventMessage) -> None:
        """进入时通知屏障并等待放行后完成写库"""
        order.append("handler_start")
        handler_started.set()
        await release_handler.wait()
        order.append("handler_end")

    manager, _, connection = _manager_with_handlers(
        {SyncConstants.TARGET_VECTOR: slow_handler}
    )
    await manager.start()

    for channel in connection.channels:
        original_close = channel.close

        async def tracked_close(
            ch: _FakeChannel = channel, orig: Any = original_close
        ) -> None:
            """记录关闭通道顺序再执行真实假关闭"""
            order.append("channel_close")
            await orig()

        monkeypatch.setattr(channel, "close", tracked_close)

    cancel_counter = 0
    queues = [
        channel.queues[name]
        for channel, name in zip(
            connection.channels,
            (
                RabbitQueues.VECTOR_SYNC,
                RabbitQueues.NEO4J_SYNC,
                RabbitQueues.WAREHOUSE_SYNC,
            ),
            strict=True,
        )
    ]
    for queue_obj in queues:
        original_cancel = queue_obj.cancel

        async def tracked_cancel(tag: str, orig: Any = original_cancel) -> None:
            """记录全部 consumer tag 取消完成后通知屏障"""
            nonlocal cancel_counter
            await orig(tag)
            cancel_counter += 1
            if cancel_counter == 3:
                cancels_done.set()

        monkeypatch.setattr(queue_obj, "cancel", tracked_cancel)

    queue = connection.channels[0].queues[RabbitQueues.VECTOR_SYNC]
    callback = queue.consumed[0][0]
    message = _valid_message()
    callback_task = asyncio.create_task(callback(message))
    await asyncio.wait_for(handler_started.wait(), timeout=1.0)

    stop_task = asyncio.create_task(manager.stop())
    try:
        await asyncio.wait_for(cancels_done.wait(), timeout=1.0)
        assert not stop_task.done()
        assert not message.ack_called
        assert all(channel.close_calls == 0 for channel in connection.channels)

        release_handler.set()
        await asyncio.wait_for(stop_task, timeout=2.0)
        await asyncio.wait_for(callback_task, timeout=1.0)
    finally:
        release_handler.set()
        for pending in (stop_task, callback_task):
            if not pending.done():
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)

    assert message.ack_called is True
    assert message.reject_calls == []
    assert order.index("handler_end") < order.index("channel_close")


@pytest.mark.anyio
async def test_stop_timeout_still_closes_without_cancelling_inflight(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """在途回调超过 stop 有界等待时只告警不取消回调，stop 自身不会永久挂住"""
    monkeypatch.setattr(Defaults, "MQ_CONSUMER_STOP_TIMEOUT_SECONDS", 0.02)
    warnings: list[str] = []
    monkeypatch.setattr(Logger, "warning", warnings.append)

    started = asyncio.Event()
    release = asyncio.Event()

    async def blocking_handler(_event: SyncEventMessage) -> None:
        """等待放行，模拟超过停机宽限的后台处理"""
        started.set()
        await release.wait()

    manager, _, connection = _manager_with_handlers(
        {SyncConstants.TARGET_VECTOR: blocking_handler}
    )
    await manager.start()
    queue = connection.channels[0].queues[RabbitQueues.VECTOR_SYNC]
    callback = queue.consumed[0][0]
    callback_task = asyncio.create_task(callback(_valid_message()))
    await asyncio.wait_for(started.wait(), timeout=1.0)

    try:
        await asyncio.wait_for(manager.stop(), timeout=1.0)
        assert not callback_task.done()
        assert warnings
    finally:
        release.set()
        await asyncio.wait_for(callback_task, timeout=1.0)


@pytest.mark.anyio
async def test_lock_timeout_always_requeues_even_on_redelivery_without_ack() -> None:
    """锁等待超时说明 handler 尚未执行：首次与重投都继续 requeue，绝不丢弃或误 ack"""
    handler = AsyncMock(
        side_effect=[
            DistributedLockTimeoutError("lock wait timeout"),
            DistributedLockTimeoutError("lock wait timeout"),
            None,
        ]
    )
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

    redelivery = _valid_message(redelivered=True)
    await callback(redelivery)
    assert redelivery.reject_calls == [True]
    assert redelivery.ack_called is False

    recovered = _valid_message(redelivered=False)
    await callback(recovered)
    assert recovered.ack_called is True
    assert recovered.reject_calls == []
    await manager.stop()
