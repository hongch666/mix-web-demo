from typing import Any
from unittest.mock import Mock

import pytest

from app.internal.services.task import TaskService, taskService as task_service_module


class _FakeBackgroundTasks:
    """记录后台任务投递参数，不执行真实后台任务"""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, tuple[Any, ...], dict[str, Any]]] = []

    def add_task(self, func: Any, *args: Any, **kwargs: Any) -> None:
        self.calls.append((func, args, kwargs))


def _build_task_service(monkeypatch: pytest.MonkeyPatch) -> TaskService:
    """构造依赖全部替换为替身的手动任务服务"""
    monkeypatch.setattr(task_service_module, "get_current_user_id", lambda: None)
    return TaskService(
        analyze_service=Mock(),
        db_factory=Mock(),
        spring_client=Mock(),
        nestjs_client=Mock(),
    )


def test_trigger_vector_sync_only_schedules_reconcile_without_incremental_args(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dependencies = Mock()
    monkeypatch.setattr(
        task_service_module, "build_vector_sync_dependencies", lambda: dependencies
    )
    background_tasks = _FakeBackgroundTasks()
    service = _build_task_service(monkeypatch)

    service.trigger_vector_sync(background_tasks)  # type: ignore[arg-type]

    assert len(background_tasks.calls) == 1
    func, args, kwargs = background_tasks.calls[0]
    assert func is task_service_module.run_recorded_task
    assert args[:4] == (
        "vector-sync",
        "manual",
        task_service_module.sync_article_vectors_manually_async,
        dependencies,
    )
    assert "change_type" not in kwargs
    assert "ids" not in kwargs


def test_trigger_neo4j_sync_only_schedules_mode_without_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    background_tasks = _FakeBackgroundTasks()
    service = _build_task_service(monkeypatch)

    service.trigger_neo4j_sync(background_tasks, False)  # type: ignore[arg-type]
    service.trigger_neo4j_sync(background_tasks, True)  # type: ignore[arg-type]

    assert len(background_tasks.calls) == 2
    first_func, first_args, first_kwargs = background_tasks.calls[0]
    assert first_func is task_service_module.run_recorded_task
    assert first_args[:4] == (
        "neo4j-sync",
        "manual",
        task_service_module.sync_neo4j_manually_async,
        False,
    )
    assert "events" not in first_kwargs
    second_args = background_tasks.calls[1][1]
    assert second_args[0] == "neo4j-full-sync"
    assert second_args[3] is True


def test_trigger_warehouse_sync_schedules_full_reconcile_without_resources_or_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    background_tasks = _FakeBackgroundTasks()
    service = _build_task_service(monkeypatch)

    service.trigger_warehouse_sync(background_tasks)  # type: ignore[arg-type]

    assert len(background_tasks.calls) == 1
    func, args, kwargs = background_tasks.calls[0]
    assert func is task_service_module.run_recorded_task
    assert args[:3] == (
        "warehouse-sync",
        "manual",
        task_service_module.sync_warehouse_manually_async,
    )
    assert kwargs["spring_client"] is service._spring_client  # noqa: SLF001
    assert kwargs["nestjs_client"] is service._nestjs_client  # noqa: SLF001
    assert "resources" not in kwargs
    assert "events" not in kwargs
