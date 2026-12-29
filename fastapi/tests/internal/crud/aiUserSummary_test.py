from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.internal.crud import AiUserSummaryMapper


def _make_session(existing: Any) -> AsyncMock:
    """只替代会话边界，摘要查询结果由入参决定"""
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = existing
    session.execute.return_value = result
    return session


# 摘要不存在时删除为空操作，不产生删除与 flush
@pytest.mark.anyio
async def test_delete_by_user_id_is_noop_when_summary_missing() -> None:
    mapper = AiUserSummaryMapper()
    session = _make_session(None)

    await mapper.delete_by_user_id_async(session, 7)

    session.delete.assert_not_awaited()
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()


# 摘要存在时只落到会话并 flush，事务由调用方提交以保证与历史删除原子
@pytest.mark.anyio
async def test_delete_by_user_id_defers_commit_to_caller() -> None:
    mapper = AiUserSummaryMapper()
    existing = MagicMock()
    session = _make_session(existing)

    await mapper.delete_by_user_id_async(session, 7)

    session.delete.assert_awaited_once_with(existing)
    session.flush.assert_awaited_once_with()
    session.commit.assert_not_awaited()


class _FakeSavepoint:
    """模拟 db.begin_nested() 的 savepoint 上下文，记录异常退出并只标记局部回滚"""

    def __init__(self) -> None:
        """初始化进入与回滚状态记录"""
        self.entered = False
        self.exit_exc_types: list[Any] = []
        self.savepoint_rolled_back = False

    async def __aenter__(self) -> "_FakeSavepoint":
        """进入 savepoint"""
        self.entered = True
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        """异常时仅回滚 savepoint 并原样抛出异常，不触碰外层事务"""
        self.exit_exc_types.append(exc_type)
        if exc_type is not None:
            self.savepoint_rolled_back = True
        return False


def _result_with(value: Any) -> MagicMock:
    """构造 scalar_one_or_none 返回指定对象的查询结果"""
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


def _build_upsert_session(
    query_results: list[Any], flush_side_effect: Any = None
) -> AsyncMock:
    """构造带 begin_nested、commit、refresh 与 flush 记录的会话 mock"""
    session = _make_session(None)
    session.execute = AsyncMock(side_effect=query_results)
    session.begin_nested = MagicMock()
    session.flush = AsyncMock(side_effect=flush_side_effect)
    session.add = MagicMock()
    session.rollback = AsyncMock()
    return session


@pytest.mark.anyio
async def test_upsert_insert_runs_in_savepoint_and_commits() -> None:
    """无已有摘要时在 begin_nested savepoint 内 flush 插入并正常提交，不触发回滚"""
    mapper = AiUserSummaryMapper()
    savepoint = _FakeSavepoint()
    session = _build_upsert_session([_result_with(None)])
    session.begin_nested.return_value = savepoint

    result = await mapper.upsert_async(session, 7, "摘要内容", 10, 3)

    assert savepoint.entered is True
    assert savepoint.exit_exc_types == [None]
    assert savepoint.savepoint_rolled_back is False
    session.flush.assert_awaited_once_with()
    session.commit.assert_awaited_once_with()
    session.refresh.assert_awaited_once_with(result)
    session.rollback.assert_not_awaited()
    assert result.user_id == 7
    assert result.summary == "摘要内容"
    assert result.last_summarized_history_id == 10


@pytest.mark.anyio
async def test_upsert_unique_conflict_rolls_back_only_savepoint_then_updates() -> None:
    """并发插入撞唯一键时只回滚嵌套 savepoint 后转更新，绝不调用 db.rollback 回滚外层事务"""
    mapper = AiUserSummaryMapper()
    savepoint = _FakeSavepoint()
    existing = MagicMock()
    existing.summary = "旧摘要"
    integrity_error = IntegrityError("INSERT", {}, Exception("duplicate key"))
    session = _build_upsert_session(
        [_result_with(None), _result_with(existing)],
        flush_side_effect=integrity_error,
    )
    session.begin_nested.return_value = savepoint

    result = await mapper.upsert_async(session, 7, "新摘要", 20, 5)

    assert savepoint.savepoint_rolled_back is True
    assert savepoint.exit_exc_types == [IntegrityError]
    session.rollback.assert_not_awaited()
    session.commit.assert_awaited_once_with()
    session.refresh.assert_awaited_once_with(existing)
    assert result is existing
    assert existing.summary == "新摘要"
    assert existing.last_summarized_history_id == 20
    assert existing.summarized_count == 5


@pytest.mark.anyio
async def test_upsert_unique_conflict_without_existing_row_reraises_without_commit() -> (
    None
):
    """唯一键冲突后重查仍无行说明是其它约束异常，向上抛出且不提交事务"""
    mapper = AiUserSummaryMapper()
    savepoint = _FakeSavepoint()
    session = _build_upsert_session(
        [_result_with(None), _result_with(None)],
        flush_side_effect=IntegrityError("INSERT", {}, Exception("fk error")),
    )
    session.begin_nested.return_value = savepoint

    with pytest.raises(IntegrityError):
        await mapper.upsert_async(session, 7, "新摘要", 20, 5)

    session.rollback.assert_not_awaited()
    session.commit.assert_not_awaited()
