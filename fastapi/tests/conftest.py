import importlib
import inspect
import logging
import os
import pkgutil
from collections.abc import Callable, Generator
from typing import Any

import dotenv
import pytest


def _disable_real_dotenv_loading() -> None:
    """单元测试不读取开发者本机 .env，避免本地私有配置影响测试判定

    config.py 通过 from dotenv import load_dotenv 绑定函数，必须在导入任何 app 模块之前
    替换 dotenv.load_dotenv；CI 无 .env 同样跑全量测试，默认值以 application.yaml 与测试显式桩为准
    """

    def no_dotenv(*args: Any, **kwargs: Any) -> bool:
        return False

    dotenv.load_dotenv = no_dotenv


_disable_real_dotenv_loading()


def _disable_langsmith_tracing() -> None:
    """单元测试强制关闭 LangSmith 追踪

    测试里的 FakeLLM 是 Runnable，链路会被 langsmith SDK 自动上报，
    若不关闭会把单测流量写进线上项目。必须在导入任何 app 模块之前执行：
    app.core.config 导入时会 load_dotenv()，而 dotenv 不覆盖已存在的环境变量，
    因此这里写入的关闭状态不会被 .env 里的配置覆盖
    """
    os.environ["LANGSMITH_TRACING"] = "false"
    os.environ["LANGSMITH_TRACING_V2"] = "false"
    for tracing_key in ("LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        os.environ.pop(tracing_key, None)

    try:
        from langsmith import configure as configure_langsmith
        from langsmith import utils as langsmith_utils
    except ImportError:
        return

    # 关闭全局追踪开关，覆盖环境变量与全局回退
    configure_langsmith(enabled=False)
    # 追踪开关与项目名读取带 lru_cache，清缓存避免复用进程内旧判定
    langsmith_utils.get_env_var.cache_clear()
    langsmith_utils.get_tracer_project.cache_clear()


_disable_langsmith_tracing()


def _disable_grpc_client_by_default() -> None:
    """单元测试默认关闭下游 gRPC 优先调用，避免存量 HTTP mock 用例误走真实 Nacos 寻址
    测 gRPC 分支的用例显式构造带 enabled=True 配置对象的 GrpcInternalClient 注入被测客户端
    """
    os.environ.setdefault("GRPC_CLIENT_ENABLED", "false")


_disable_grpc_client_by_default()

_logger = logging.getLogger(__name__)


@pytest.fixture(autouse=True)
def block_real_redis(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """单元测试禁止连接真实 Redis

    RedisClient 的每个读写方法都带「客户端为空则返回默认值」的降级分支，
    把 _ensure_client 固定成返回 None 等价于 Redis 不可用，缓存失效、分布式锁与
    Pub/Sub 一律走降级路径，不会用 socket_connect_timeout 去等一个不存在的实例
    不拦这一层时，异常会被吞掉只打日志，表现为用例不失败但每条多等 5 秒以上
    真实 Redis 语义（锁互斥、跨实例广播）属于集成测试，见 references/unit-testing.md
    """
    # 延迟到 fixture 内导入，保持「导入任何 app 模块之前先关闭 LangSmith 追踪」的顺序
    from app.core.db import RedisClient

    async def unavailable(_self: RedisClient) -> None:
        """模拟 Redis 不可用，不建立任何连接"""

    monkeypatch.setattr(RedisClient, "_ensure_client", unavailable)
    yield


def _iter_stateful_cache_clearable_factories() -> list[Callable[..., Any]]:
    """收集持有可变状态且重建成本低的 lru_cache 工厂函数

    范围：services 顶层工厂、cache.extend 下所有缓存单例工厂、用户权限管理器单例。
    刻意不纳入 text splitter / LLM / SQL 工具等重初始化工厂，避免每条用例重建分词器拖慢测试
    """
    factories: dict[Any, None] = {}

    def collect_from_module(module: Any) -> None:
        if module is None:
            return
        for name in dir(module):
            if name.startswith("_"):
                continue
            member = getattr(module, name, None)
            if inspect.isfunction(member) and hasattr(member, "cache_clear"):
                factories[member] = None

    try:
        services_module = importlib.import_module("app.internal.services")
        collect_from_module(services_module)
    except ImportError:
        _logger.debug("跳过不可导入模块的缓存清理")

    try:
        extend_pkg = importlib.import_module("app.internal.cache.extend")
        for info in pkgutil.iter_modules(getattr(extend_pkg, "__path__", [])):
            module = importlib.import_module(f"app.internal.cache.extend.{info.name}")
            collect_from_module(module)
    except ImportError:
        _logger.debug("跳过不可导入模块的缓存清理")

    try:
        permission_module = importlib.import_module(
            "app.internal.agents.permissions.userPermissionManager"
        )
        collect_from_module(permission_module)
    except ImportError:
        _logger.debug("跳过不可导入模块的缓存清理")

    return list(factories.keys())


def _clear_factories(factories: list[Callable[..., Any]]) -> None:
    for factory in factories:
        cache_clear = getattr(factory, "cache_clear", None)
        if cache_clear is not None:
            cache_clear()


@pytest.fixture(autouse=True)
def clear_service_caches() -> Generator[None, None, None]:
    """每个测试执行前后清空有状态服务的 lru_cache 单例缓存，避免跨用例共享内存缓存与旧依赖引用"""
    factories = _iter_stateful_cache_clearable_factories()
    _clear_factories(factories)
    yield
    _clear_factories(factories)


@pytest.fixture
def router_auth(monkeypatch: pytest.MonkeyPatch) -> Generator[Any, None, None]:
    """路由测试专用鉴权上下文：固定内部令牌假密钥，并禁止日志装饰器投递真实 RabbitMQ"""
    from tests.internal.api.router_test_support import RouterAuth

    api_log_module = importlib.import_module("app.core.decorators.apiLog")

    async def noop_publish(*args: Any, **kwargs: Any) -> None:
        return None

    monkeypatch.setattr(api_log_module, "_send_api_log_to_queue_async", noop_publish)
    yield RouterAuth(monkeypatch)
