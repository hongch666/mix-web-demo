import asyncio
import contextlib
import json
from typing import Any, Optional

import aio_pika
from aio_pika.abc import AbstractChannel, AbstractRobustConnection

from app.core.base import Logger
from app.core.config import load_config
from app.core.constants import Messages


class RabbitMQClient:
    """RabbitMQ 客户端"""

    def __init__(self) -> None:
        """将 RabbitMQ 连接与信道初始化为空，等待调用 connect 时按需建立"""
        self.connection: Optional[AbstractRobustConnection] = None
        self.channel: Optional[AbstractChannel] = None
        self._connect_lock: asyncio.Lock = asyncio.Lock()
        self._channel_lock: asyncio.Lock = asyncio.Lock()
        self._sender_channels: dict[str, AbstractChannel] = {}
        self._pooled_sender_channels: bool = False

    def _build_url(self) -> Optional[str]:
        """构建 AMQP 连接 URL"""
        config: dict[str, Any] = load_config("rabbitmq")
        if not config:
            Logger.warning(Messages.RABBITMQ_CONFIG_NOT_FOUND_MESSAGE)
            return None

        host: str = str(config["host"])
        port: int = int(config["port"])
        username: str = str(config["username"])
        password: str = str(config["password"])
        vhost: str = str(config["vhost"])

        return f"amqp://{username}:{password}@{host}:{port}/{vhost.lstrip('/')}"

    async def connect(self) -> bool:
        """初始化连接，RobustConnection 后续自动处理重连，并发调用只建立一次"""
        async with self._connect_lock:
            if self.connection and not self.connection.is_closed:
                return True

            url: Optional[str] = self._build_url()
            if not url:
                return False

            try:
                # connect_robust 返回 RobustConnection，具备自动重连能力
                self.connection = await aio_pika.connect_robust(
                    url,
                    heartbeat=60,
                    connection_attempts=3,
                    retry_delay=1.0,
                    timeout=10,
                )
                self.channel = await self.connection.channel()
                async with self._channel_lock:
                    self._pooled_sender_channels = True
                    self._sender_channels.clear()

                # 注册重连回调：重连后自动重新获取 channel
                self.connection.reconnect_callbacks.add(self._on_reconnect)

                Logger.info(Messages.RABBITMQ_CONNECTED_AUTO_RECONNECT)
                return True
            except Exception as e:
                Logger.warning(Messages.RABBITMQ_CONNECTION_FAILED(e))
                return False

    async def _on_reconnect(self, _: Any) -> None:
        """重连后的回调：重新获取 channel 并清空发送通道缓存"""
        async with self._connect_lock:
            try:
                if self.connection is None:
                    Logger.warning(Messages.RABBITMQ_NOT_CONNECTED_MESSAGE)
                    return
                self.channel = await self.connection.channel()
                async with self._channel_lock:
                    self._pooled_sender_channels = True
                    self._sender_channels.clear()
                Logger.info(Messages.RABBITMQ_RECONNECT_CHANNEL_RECOVERED)
            except Exception as e:
                Logger.warning(Messages.RABBITMQ_RECONNECT_CHANNEL_FAILED(e))

    async def _get_sender_channel(self, queue_name: str) -> AbstractChannel:
        """按队列获取或创建发送通道并幂等声明队列，避免共用单信道的全局串行与声明竞态"""
        async with self._channel_lock:
            channel: Optional[AbstractChannel] = self._sender_channels.get(queue_name)
            if channel is None or channel.is_closed:
                if self._pooled_sender_channels and self.connection is not None:
                    channel = await self.connection.channel()
                else:
                    if self.channel is None:
                        raise RuntimeError(Messages.RABBITMQ_NOT_CONNECTED_MESSAGE)
                    channel = self.channel
                await channel.declare_queue(queue_name, durable=True)
                self._sender_channels[queue_name] = channel
            return channel

    async def send_message_async(
        self, queue_name: str, message: Any, persistent: bool = True
    ) -> bool:
        """异步发送消息到队列

        不同队列使用独立通道并发发布，队列声明由通道缓存锁保证幂等
        """
        try:
            if (
                self.connection is None
                or self.connection.is_closed
                or (not self._pooled_sender_channels and self.channel is None)
            ):
                Logger.warning(Messages.RABBITMQ_NOT_CONNECTED_MESSAGE)
                return False

            channel: AbstractChannel = await self._get_sender_channel(queue_name)

            # 序列化消息
            if isinstance(message, dict):
                message_body: str = json.dumps(message, ensure_ascii=False)
            else:
                message_body: str = str(message)

            delivery_mode: aio_pika.DeliveryMode = (
                aio_pika.DeliveryMode.PERSISTENT
                if persistent
                else aio_pika.DeliveryMode.NOT_PERSISTENT
            )

            await channel.default_exchange.publish(
                aio_pika.Message(
                    body=message_body.encode("utf-8"),
                    delivery_mode=delivery_mode,
                    content_type="application/json",
                ),
                routing_key=queue_name,
            )

            Logger.info(Messages.RABBITMQ_MESSAGE_SENT(queue_name, message_body))
            return True

        except Exception as e:
            Logger.warning(Messages.RABBITMQ_MESSAGE_SEND_FAILED(queue_name, e))
            return False

    async def close_async(self) -> None:
        """在通道锁保护下清理发送通道缓存并关闭全部通道与连接"""
        async with self._channel_lock:
            try:
                channels: list[AbstractChannel] = []
                if self.channel is not None:
                    channels.append(self.channel)
                for sender_channel in self._sender_channels.values():
                    if sender_channel not in channels:
                        channels.append(sender_channel)
                self._sender_channels.clear()
                for channel in channels:
                    if not channel.is_closed:
                        await channel.close()
                if self.connection and not self.connection.is_closed:
                    await self.connection.close()
            except Exception as e:
                Logger.error(Messages.RABBITMQ_CONNECTION_CLOSE_FAILED(e))
            finally:
                self.channel = None
                self.connection = None
                self._sender_channels.clear()
                self._pooled_sender_channels = False

    def close(self) -> None:
        """同步关闭连接（由 __del__ 调用）"""
        try:
            loop: asyncio.AbstractEventLoop = asyncio.get_running_loop()
            if loop.is_running():
                Logger.warning(Messages.AIO_PKA_EVENT_LOOP_ERROR)
                return
        except RuntimeError:
            pass
        with contextlib.suppress(Exception):
            asyncio.run(self.close_async())

    def __del__(self) -> None:
        """析构函数，确保连接关闭"""
        with contextlib.suppress(Exception):
            self.close()


# 全局 RabbitMQ 客户端实例
_rabbitmq_client: Optional[RabbitMQClient] = None


def get_rabbitmq_client() -> Optional[RabbitMQClient]:
    """获取全局 RabbitMQ 客户端实例（单例模式）"""
    global _rabbitmq_client
    if _rabbitmq_client is None:
        try:
            _rabbitmq_client = RabbitMQClient()
        except Exception as e:
            Logger.error(Messages.RABBITMQ_CLIENT_INITIALIZATION_FAILED(e))
            return None
    return _rabbitmq_client


async def send_to_queue_async(
    queue_name: str, message: Any, persistent: bool = True
) -> bool:
    """异步发送消息到队列"""
    try:
        client: Optional[RabbitMQClient] = get_rabbitmq_client()
        if client is None:
            Logger.warning(Messages.RABBITMQ_CLIENT_NOT_INITIALIZED_MESSAGE)
            return False
        return await client.send_message_async(queue_name, message, persistent)
    except Exception as e:
        Logger.error(Messages.RABBITMQ_SEND_FAILED(e))
        return False
