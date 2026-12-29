import asyncio
import json
from collections.abc import AsyncIterator
from types import SimpleNamespace
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from redis.exceptions import TimeoutError as RedisTimeoutError

from app.core.constants import Defaults
from app.core.db import RedisClient, redis as redis_module

_ORIGINAL_ENSURE_CLIENT = redis_module.RedisClient._ensure_client

_REDIS_CONFIG: dict[str, Any] = {
    "host": "127.0.0.1",
    "port": 6379,
    "db": 4,
    "decode_responses": True,
    "max_connections": 10,
}


def _new_client(
    monkeypatch: pytest.MonkeyPatch,
    redis_config: dict[str, Any] | None = None,
) -> RedisClient:
    """用假配置构造客户端，绕开单例缓存与真实配置读取"""
    selected: dict[str, Any] = (
        dict(_REDIS_CONFIG) if redis_config is None else redis_config
    )
    monkeypatch.setattr(
        redis_module, "load_config", lambda section: {"redis": selected}
    )
    monkeypatch.setattr(redis_module.RedisClient, "_instance", None)
    monkeypatch.setattr(redis_module, "_redis_client", None)
    return redis_module.RedisClient()


def _new_client_without_config(monkeypatch: pytest.MonkeyPatch) -> RedisClient:
    """模拟配置读取失败：客户端进入降级状态"""

    def raising_loader(section: str) -> Any:
        raise KeyError("database")

    monkeypatch.setattr(redis_module, "load_config", raising_loader)
    monkeypatch.setattr(redis_module.RedisClient, "_instance", None)
    monkeypatch.setattr(redis_module, "_redis_client", None)
    return redis_module.RedisClient()


# 非 JSON 原生类型按约定转换：Decimal 取数值、日期走 ISO 格式、其余转字符串
def test_json_default_converts_non_serializable_types(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)

    assert client._json_default(Decimal("3")) == 3
    assert client._json_default(Decimal("3.5")) == 3.5
    assert client._json_default(datetime(2026, 10, 15, 12, 0, 0)) == (
        "2026-10-15T12:00:00"
    )
    assert client._json_default(date(2026, 10, 15)) == "2026-10-15"
    assert isinstance(client._json_default(object()), str)


# 连接池参数固定携带超时配置，未配置用户名密码时不写入对应键
def test_build_pool_params_omits_empty_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)

    params: dict[str, Any] = client._build_pool_params()

    assert params == {
        "host": "127.0.0.1",
        "port": 6379,
        "db": 4,
        "decode_responses": True,
        "max_connections": 10,
        "socket_connect_timeout": 5,
        "socket_timeout": 5,
    }


# 配置了用户名密码时一并写入连接池参数
def test_build_pool_params_includes_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(
        monkeypatch,
        {**_REDIS_CONFIG, "username": "demo", "password": "unit-test-secret"},
    )

    params: dict[str, Any] = client._build_pool_params()

    assert params["username"] == "demo"
    assert params["password"] == "unit-test-secret"


# 配置读取失败时降级：不建立客户端并记录错误，读写返回默认值
@pytest.mark.anyio
async def test_client_degrades_when_config_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    errors: list[str] = []
    monkeypatch.setattr(redis_module.Logger, "error", errors.append)

    client = _new_client_without_config(monkeypatch)

    assert errors
    assert client.get_client() is None
    assert await client._ensure_client() is None
    assert await client.is_available() is False
    assert await client.get("k") is None
    assert await client.set("k", "v") is False
    assert await client.delete("k") is False
    assert await client.exists("k") is False
    assert await client.expire("k", 60) is False
    assert await client.ttl("k") == -2
    assert await client.keys("*") == []
    assert await client.flushdb() is False
    assert await client.try_lock("lock:task", 30) is None
    assert await client.unlock("lock:task", "value") is True


# 读取时优先按 JSON 解析，解析失败则原样返回字符串
@pytest.mark.anyio
async def test_get_parses_json_and_falls_back_to_raw_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    fake.get.return_value = json.dumps({"a": 1})
    assert await client.get("k") == {"a": 1}

    fake.get.return_value = "plain"
    assert await client.get("k") == "plain"

    fake.get.return_value = None
    assert await client.get("k") is None


# 写入字典或列表时序列化为 JSON，并透传过期时间
@pytest.mark.anyio
async def test_set_serializes_container_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    assert await client.set("k", {"a": 1}, ex=60) is True
    fake.set.assert_awaited_once_with("k", '{"a": 1}', ex=60)

    assert await client.set("k2", [1, 2]) is True
    assert fake.set.await_args.args == ("k2", "[1, 2]")


# 键枚举、过期与清库按返回值语义转换
@pytest.mark.anyio
async def test_keys_expire_and_flush_translate_results(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    fake.exists.return_value = 1
    assert await client.exists("k") is True

    fake.exists.return_value = 0
    assert await client.exists("k") is False

    fake.expire.return_value = 1
    assert await client.expire("k", 60) is True

    fake.keys.return_value = ["a", "b"]
    assert await client.keys("*") == ["a", "b"]

    assert await client.flushdb() is True


# 加锁使用 SET NX EX 原子操作，锁值随机且与写入值一致
@pytest.mark.anyio
async def test_try_lock_uses_set_nx_ex(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    fake.set.return_value = True
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    lock_value: str | None = await client.try_lock("lock:task", 30)

    assert lock_value is not None
    assert fake.set.await_args.args == ("lock:task", lock_value)
    assert fake.set.await_args.kwargs == {"ex": 30, "nx": True}


# 已被占用时返回 None，调用方据此判定未拿到锁
@pytest.mark.anyio
async def test_try_lock_returns_none_when_already_locked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    fake.set.return_value = None
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    assert await client.try_lock("lock:task", 30) is None


# 解锁只认 Lua 脚本返回 1，其余结果视为释放失败
@pytest.mark.anyio
async def test_unlock_accepts_only_script_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    fake.eval.return_value = 1
    assert await client.unlock("lock:task", "value") is True

    fake.eval.return_value = 0
    assert await client.unlock("lock:task", "value") is False

    assert fake.eval.await_args.args[1:] == (1, "lock:task", "value")


class _FakeKeyspace:
    """最小 Redis 键空间替身：按模式产出键并记录每批删除的键"""

    def __init__(self, keys_by_pattern: dict[str, list[str]]) -> None:
        self._keys_by_pattern = keys_by_pattern
        self.scan_calls: list[dict[str, Any]] = []
        self.deleted_batches: list[list[str]] = []
        self.delete = AsyncMock(side_effect=self._delete)

    def scan_iter(self, match: str, count: int | None = None) -> AsyncIterator[str]:
        """按模式返回异步键迭代器，并记录扫描参数"""
        self.scan_calls.append({"match": match, "count": count})
        keys: list[str] = list(self._keys_by_pattern.get(match, []))

        async def iterator() -> AsyncIterator[str]:
            for key in keys:
                yield key

        return iterator()

    async def _delete(self, *keys: str) -> int:
        """记录一批删除并返回删除数量"""
        self.deleted_batches.append(list(keys))
        return len(keys)


# 命中键按批 DEL：一批最多 DEFAULT 个键，避免单条命令参数过多阻塞主线程
@pytest.mark.anyio
async def test_delete_by_patterns_deletes_in_batches(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = _FakeKeyspace({"cache:a:*": [f"cache:a:{index}" for index in range(1200)]})
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))
    monkeypatch.setattr(Defaults, "REDIS_SCAN_DELETE_BATCH_SIZE", 500)

    assert await client.delete_by_patterns("cache:a:*") == 1200
    assert [len(batch) for batch in fake.deleted_batches] == [500, 500, 200]
    # COUNT 用批大小，减少 SCAN 往返次数
    assert fake.scan_calls == [{"match": "cache:a:*", "count": 500}]


# 没有匹配键时不发起 DEL
@pytest.mark.anyio
async def test_delete_by_patterns_skips_delete_when_no_match(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = _FakeKeyspace({})
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    assert await client.delete_by_patterns("cache:none:*") == 0
    fake.delete.assert_not_awaited()


# 多个模式的命中键共用同一批缓冲，跨模式攒满一批再删
@pytest.mark.anyio
async def test_delete_by_patterns_batches_across_patterns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = _FakeKeyspace(
        {
            "p1:*": [f"p1:{index}" for index in range(300)],
            "p2:*": [f"p2:{index}" for index in range(300)],
        }
    )
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))
    monkeypatch.setattr(Defaults, "REDIS_SCAN_DELETE_BATCH_SIZE", 500)

    assert await client.delete_by_patterns("p1:*", "p2:*") == 600
    assert [len(batch) for batch in fake.deleted_batches] == [500, 100]
    assert [call["match"] for call in fake.scan_calls] == ["p1:*", "p2:*"]


# Redis 不可用时按 0 处理且不报错
@pytest.mark.anyio
async def test_delete_by_patterns_returns_zero_without_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=None))

    assert await client.delete_by_patterns("cache:a:*") == 0


# 中途失败时记录错误并返回已删除数量，不再继续后续批次
@pytest.mark.anyio
async def test_delete_by_patterns_returns_partial_count_on_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = _FakeKeyspace({"p:*": ["p:1", "p:2", "p:3"]})
    fake.delete.side_effect = [1, RuntimeError("redis down")]
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))
    monkeypatch.setattr(Defaults, "REDIS_SCAN_DELETE_BATCH_SIZE", 1)
    errors: list[str] = []
    monkeypatch.setattr(redis_module.Logger, "error", errors.append)

    assert await client.delete_by_patterns("p:*") == 1
    assert errors
    # 第一批成功、第二批抛错后停止，不再尝试剩余批次
    assert fake.delete.await_count == 2


# 全局客户端按单例返回
def test_get_redis_client_is_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        redis_module, "load_config", lambda section: {"redis": dict(_REDIS_CONFIG)}
    )
    monkeypatch.setattr(redis_module.RedisClient, "_instance", None)
    monkeypatch.setattr(redis_module, "_redis_client", None)

    assert redis_module.get_redis_client() is redis_module.get_redis_client()


# MeasuredRedis 记录成功、超时、取消与失败的指标结果标签
@pytest.mark.anyio
async def test_measured_redis_records_command_outcomes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[tuple[str, str]] = []

    class FakeMetric:
        def labels(self, command: str, outcome: str) -> Any:
            class _Bucket:
                def observe(self, duration: float) -> None:
                    observed.append((command, outcome))

            return _Bucket()

    monkeypatch.setattr(redis_module, "redis_duration", FakeMetric())
    measured = object.__new__(redis_module.MeasuredRedis)

    async def ok_command(*args: Any, **kwargs: Any) -> Any:
        return "pong"

    monkeypatch.setattr(redis_module.redis.Redis, "execute_command", ok_command)
    assert await measured.execute_command("PING") == "pong"
    assert observed == [("ping", "success")]

    async def timeout_command(*args: Any, **kwargs: Any) -> Any:
        raise RedisTimeoutError("timeout")

    monkeypatch.setattr(redis_module.redis.Redis, "execute_command", timeout_command)
    with pytest.raises(RedisTimeoutError):
        await measured.execute_command("GET", "secret-key")

    async def fail_command(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(redis_module.redis.Redis, "execute_command", fail_command)
    with pytest.raises(RuntimeError):
        await measured.execute_command("DEL", "k")

    assert observed == [
        ("ping", "success"),
        ("get", "timeout"),
        ("del", "failure"),
    ]


# _ensure_client 在同一事件循环复用客户端，配置缺失与无运行循环走降级分支
@pytest.mark.anyio
async def test_ensure_client_creates_pool_once_per_loop(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake_client = SimpleNamespace(marker=True)
    pool_calls: list[dict[str, Any]] = []

    def make_pool(**params: Any) -> Any:
        pool_calls.append(params)
        return SimpleNamespace(params=params)

    monkeypatch.setattr(redis_module.redis, "ConnectionPool", make_pool)
    monkeypatch.setattr(
        redis_module, "MeasuredRedis", lambda connection_pool: fake_client
    )
    monkeypatch.setattr(redis_module.Logger, "info", lambda *args, **kwargs: None)

    async def real_ensure_client() -> Any:
        return await _ORIGINAL_ENSURE_CLIENT(client)

    monkeypatch.setattr(client, "_ensure_client", real_ensure_client)
    first = await client._ensure_client()
    second = await client._ensure_client()

    assert first is fake_client and second is fake_client
    assert len(pool_calls) == 1
    assert pool_calls[0]["host"] == "127.0.0.1"

    monkeypatch.setattr(
        asyncio,
        "get_running_loop",
        lambda: (_ for _ in ()).throw(RuntimeError("no loop")),
    )
    assert await client._ensure_client() is fake_client

    client._redis_config = None
    assert await client._ensure_client() is None


# is_available 在 ping 成功时返回 True，ping 异常时吞掉返回 False
@pytest.mark.anyio
async def test_is_available_pings_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    assert await client.is_available() is True
    fake.ping.assert_awaited_once()

    fake.ping.side_effect = RuntimeError("down")
    assert await client.is_available() is False


# get_many 跳过缺失键并兼容非 JSON 字符串，空输入短路且异常降级为空字典
@pytest.mark.anyio
async def test_get_many_parses_hits_and_degrades(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    assert await client.get_many([]) == {}

    fake = AsyncMock()
    fake.mget.return_value = ['{"x": 1}', None, "plain"]
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    assert await client.get_many(["a", "b", "c"]) == {
        "a": {"x": 1},
        "c": "plain",
    }

    fake.mget.side_effect = RuntimeError("mget down")
    assert await client.get_many(["a"]) == {}

    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=None))
    assert await client.get_many(["a"]) == {}


# set_many 通过 pipeline 批量序列化提交，空映射直接成功，异常或不可用返回 False
@pytest.mark.anyio
async def test_set_many_uses_pipeline_and_handles_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    assert await client.set_many({}) is True

    set_calls: list[tuple[Any, ...]] = []
    pipe = SimpleNamespace(execute=AsyncMock(return_value=[True]))
    pipe.set = lambda *args, **kwargs: set_calls.append(args)
    fake = SimpleNamespace(pipeline=lambda transaction: pipe)
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    assert await client.set_many({"a": {"k": 1}, "b": "raw"}, ex=30) is True
    assert set_calls == [("a", '{"k": 1}'), ("b", "raw")]
    pipe.execute.assert_awaited_once()

    async def failing_execute() -> Any:
        raise RuntimeError("pipeline failed")

    pipe.execute = failing_execute
    assert await client.set_many({"a": 1}) is False

    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=None))
    assert await client.set_many({"a": 1}) is False


# 各写读与发布订阅方法在后端抛错时按约定降级并记录日志
@pytest.mark.anyio
async def test_error_branches_return_degraded_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _new_client(monkeypatch)
    fake = AsyncMock()
    monkeypatch.setattr(client, "_ensure_client", AsyncMock(return_value=fake))

    fake.set.side_effect = RuntimeError("set fail")
    assert await client.set("k", "v") is False
    assert await client.set("k", "plain") is False

    fake.get.side_effect = RuntimeError("get fail")
    assert await client.get("k") is None

    fake.delete.side_effect = RuntimeError("del fail")
    assert await client.delete("k") is False
    fake.delete.side_effect = None
    fake.delete.return_value = 1
    assert await client.delete("k") is True

    fake.exists.side_effect = RuntimeError("ex fail")
    assert await client.exists("k") is False
    fake.expire.side_effect = RuntimeError("exp fail")
    assert await client.expire("k", 5) is False
    fake.ttl.side_effect = RuntimeError("ttl fail")
    assert await client.ttl("k") == -2
    fake.keys.side_effect = RuntimeError("keys fail")
    assert await client.keys("*") == []
    fake.flushdb.side_effect = RuntimeError("flush fail")
    assert await client.flushdb() is False

    fake.publish.side_effect = RuntimeError("pub fail")
    assert await client.publish("chan", "m") is False
    fake.publish.side_effect = None
    fake.publish.return_value = 1
    assert await client.publish("chan", "m") is True

    fake.pubsub = Mock(side_effect=RuntimeError("ps fail"))
    assert await client.get_pubsub() is None
    fake.pubsub = Mock(return_value="pubsub-obj")
    assert await client.get_pubsub() == "pubsub-obj"

    fake.set.side_effect = RuntimeError("lock fail")
    assert await client.try_lock("lk", 10) is None
    fake.eval.side_effect = RuntimeError("eval fail")
    assert await client.unlock("lk", "v") is False


def test_ensure_client_compares_loop_object_and_closes_stale_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """按事件循环对象身份缓存客户端，切换 loop 时在新 loop 上安全关闭旧连接池"""
    client = _new_client(monkeypatch)
    pools: list[Any] = []
    clients: list[Any] = []

    class FakePool:
        """带可观测 disconnect 的假连接池"""

        def __init__(self, index: int) -> None:
            """记录池序号与 disconnect mock"""
            self.index = index
            self.disconnect = AsyncMock()

    def make_pool(**params: Any) -> FakePool:
        """返回假连接池并记录实例列表"""
        pool = FakePool(len(pools))
        pools.append(pool)
        return pool

    monkeypatch.setattr(redis_module.redis, "ConnectionPool", make_pool)
    monkeypatch.setattr(
        redis_module,
        "MeasuredRedis",
        lambda connection_pool: SimpleNamespace(pool=connection_pool, tag=len(clients)),
    )
    monkeypatch.setattr(redis_module.Logger, "info", lambda *args, **kwargs: None)

    first_client = asyncio.run(_ORIGINAL_ENSURE_CLIENT(client))
    second_client = asyncio.run(_ORIGINAL_ENSURE_CLIENT(client))

    assert first_client is not None and second_client is not None
    assert first_client is not second_client
    assert len(pools) == 2
    pools[0].disconnect.assert_awaited_once_with()
    pools[1].disconnect.assert_not_awaited()
    assert client._client_loop is not None


@pytest.mark.anyio
async def test_stale_pool_disconnect_error_is_logged_and_task_cleaned(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """旧连接池 disconnect 抛错时只记告警不抛出，且收尾任务集合自动清空"""
    client = _new_client(monkeypatch)
    warnings: list[str] = []
    monkeypatch.setattr(redis_module.Logger, "warning", warnings.append)

    bad_pool = SimpleNamespace(
        disconnect=AsyncMock(side_effect=RuntimeError("close failed"))
    )
    client._schedule_stale_pool_close(bad_pool)
    tasks = list(client._pool_close_tasks)
    assert len(tasks) == 1
    await asyncio.wait_for(asyncio.gather(*tasks), timeout=1.0)
    bad_pool.disconnect.assert_awaited_once_with()
    assert warnings
