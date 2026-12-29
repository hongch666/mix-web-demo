import asyncio
from datetime import datetime
from functools import partial
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest

import app.internal.tasks.taskRecord as task_record_module
from app.core.base import drain_inflight_background_tasks, inflight_background_tasks
from app.internal.tasks import scheduler as scheduler_module


class FakeScheduler:
    """记录 add_job 调用的假调度器，避免真实启动 APScheduler"""

    def __init__(self, **kwargs: Any) -> None:
        self.init_kwargs: dict[str, Any] = kwargs
        self.jobs: list[dict[str, Any]] = []
        self.started = False

    def add_job(self, func: Any, trigger: Any, **kwargs: Any) -> None:
        self.jobs.append({"func": func, "trigger": trigger, **kwargs})

    def start(self) -> None:
        self.started = True


def _start_scheduler(
    monkeypatch: pytest.MonkeyPatch,
    vector_dependencies: Any = None,
    **injected: Any,
) -> tuple[Any, FakeScheduler]:
    """启动调度器并把外部依赖替换为假对象

    向量同步依赖默认注入假对象：不注入时 start_scheduler 会走组合根，
    进而真实连接 pgvector
    """
    created: list[FakeScheduler] = []

    def factory(**kwargs: Any) -> FakeScheduler:
        fake = FakeScheduler(**kwargs)
        created.append(fake)
        return fake

    monkeypatch.setattr(scheduler_module, "Logger", Mock())
    monkeypatch.setattr(scheduler_module, "AsyncIOScheduler", factory)

    result = scheduler_module.start_scheduler(
        vector_dependencies=(
            vector_dependencies if vector_dependencies is not None else Mock()
        ),
        **injected,
    )
    return result, created[0]


def _jobs_by_id(fake: FakeScheduler) -> dict[str, dict[str, Any]]:
    return {job["id"]: job for job in fake.jobs}


def _job_task_func(job: dict[str, Any]) -> Any:
    """取出被 _run_measured_task 指标包装的真实任务函数

    调度器以 partial(_run_measured_task, 任务名, 任务函数) 注册任务，
    任务函数位于位置参数中，因此依赖注入的 keywords 需要从内层 partial 读取
    """
    func = job["func"]
    if isinstance(func, partial) and func.func is scheduler_module._run_measured_task:
        return func.args[1]
    return func


# 启动调度器后注册全部 5 个定时任务并应用 coalesce 与单实例默认配置
def test_registers_all_expected_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    result, fake = _start_scheduler(monkeypatch)

    assert result is fake
    assert fake.started is True
    assert fake.init_kwargs == {"job_defaults": {"coalesce": True, "max_instances": 1}}
    assert set(_jobs_by_id(fake)) == {
        "sync_vectors",
        "update_analyze_caches",
        "sync_neo4j",
        "sync_neo4j_full",
        "sync_clickhouse_warehouse",
    }
    assert all(job["trigger"] == "interval" for job in fake.jobs)


# 向量与图谱每 24 小时、图谱全量每 7 天、缓存与数仓每 10 分钟执行
def test_schedules_expected_intervals(monkeypatch: pytest.MonkeyPatch) -> None:
    _, fake = _start_scheduler(monkeypatch)
    jobs = _jobs_by_id(fake)

    assert jobs["sync_vectors"]["hours"] == 24
    assert jobs["update_analyze_caches"]["minutes"] == 10
    assert jobs["sync_neo4j"]["hours"] == 24
    assert jobs["sync_neo4j_full"]["days"] == 7
    assert jobs["sync_clickhouse_warehouse"]["minutes"] == 10


# 分析缓存任务设置 next_run_time 使其注册后立即执行
def test_analyze_cache_job_runs_immediately(monkeypatch: pytest.MonkeyPatch) -> None:
    _, fake = _start_scheduler(monkeypatch)

    next_run_time = _jobs_by_id(fake)["update_analyze_caches"]["next_run_time"]

    assert isinstance(next_run_time, datetime)


# 数仓任务延迟至多 61 秒启动以等待 Nacos 注册完成
def test_warehouse_job_is_delayed_for_nacos_registration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, fake = _start_scheduler(monkeypatch)

    start_date = _jobs_by_id(fake)["sync_clickhouse_warehouse"]["start_date"]
    delay_seconds = (start_date - datetime.now()).total_seconds()

    assert 0 < delay_seconds <= 61


# 各任务函数注入对应依赖，向量同步开增量且图谱同步区分全量标记
def test_injects_dependencies_into_job_functions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spring_client = Mock()
    nestjs_client = Mock()
    analyze_service = Mock()
    article_mapper = Mock()
    vector_dependencies = Mock()
    _, fake = _start_scheduler(
        monkeypatch,
        vector_dependencies=vector_dependencies,
        article_mapper=article_mapper,
        analyze_service=analyze_service,
        spring_client=spring_client,
        nestjs_client=nestjs_client,
    )
    jobs = _jobs_by_id(fake)

    vector_keywords = _job_task_func(jobs["sync_vectors"]).keywords
    assert vector_keywords["article_mapper"] is article_mapper
    assert vector_keywords["dependencies"] is vector_dependencies
    assert vector_keywords["enable_incremental_sync"] is True
    assert (
        _job_task_func(jobs["update_analyze_caches"]).keywords["analyze_service"]
        is analyze_service
    )
    assert _job_task_func(jobs["sync_neo4j"]).keywords == {"force_full": False}
    assert _job_task_func(jobs["sync_neo4j_full"]).keywords == {"force_full": True}
    warehouse_keywords = _job_task_func(jobs["sync_clickhouse_warehouse"]).keywords
    assert warehouse_keywords["spring_client"] is spring_client
    assert warehouse_keywords["nestjs_client"] is nestjs_client


# 配置段缺失或未声明 enabled 时默认注册本地调度任务，保持既有行为
def test_resolve_task_enabled_defaults_to_enabled() -> None:
    assert scheduler_module.resolve_task_enabled(None) is True
    assert scheduler_module.resolve_task_enabled({}) is True
    assert scheduler_module.resolve_task_enabled({"enabled": True}) is True


# enabled 显式为假值时关闭本地调度任务注册，兼容环境变量写入的字符串形式
def test_resolve_task_enabled_respects_false() -> None:
    assert scheduler_module.resolve_task_enabled({"enabled": False}) is False
    assert scheduler_module.resolve_task_enabled({"enabled": "false"}) is False
    assert scheduler_module.resolve_task_enabled({"enabled": "FALSE"}) is False


# 字符串形式的真值同样视为启用
def test_resolve_task_enabled_accepts_string_true() -> None:
    assert scheduler_module.resolve_task_enabled({"enabled": "true"}) is True
    assert scheduler_module.resolve_task_enabled({"enabled": "1"}) is True


@pytest.mark.anyio
async def test_measured_task_inner_tracked_job_survives_wrapper_cancel_for_drain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """调度器停机取消 job 包装 task 时 shield 保护内部受跟踪任务继续执行，随后由 drain 完整收尾"""
    monkeypatch.setattr(task_record_module, "publish_task_run_record", AsyncMock())
    started = asyncio.Event()
    release = asyncio.Event()
    finished = asyncio.Event()

    async def job_func() -> None:
        """模拟耗时定时业务体，等待放行后标记完成"""
        started.set()
        await release.wait()
        finished.set()

    outer = asyncio.create_task(
        scheduler_module._run_measured_task("vector-sync", job_func)
    )
    try:
        await asyncio.wait_for(started.wait(), timeout=1.0)
        outer.cancel()
        with pytest.raises(asyncio.CancelledError):
            await outer
        assert finished.is_set() is False
        assert any(not t.done() for t in inflight_background_tasks)

        release.set()
        await asyncio.wait_for(
            drain_inflight_background_tasks(timeout=2.0), timeout=3.0
        )
        assert finished.is_set() is True
    finally:
        release.set()
        if not outer.done():
            outer.cancel()
            await asyncio.gather(outer, return_exceptions=True)
