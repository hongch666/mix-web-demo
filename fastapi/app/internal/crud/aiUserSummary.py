from datetime import datetime
from functools import lru_cache
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.internal.models import AiUserSummary


class AiUserSummaryMapper:
    """用户级聊天记忆摘要 Mapper"""

    async def get_by_user_id_async(
        self, db: AsyncSession, user_id: int
    ) -> Optional[AiUserSummary]:
        """按用户查询记忆摘要，未生成过摘要时返回空"""
        statement = select(AiUserSummary).where(AiUserSummary.user_id == user_id)
        return (await db.execute(statement)).scalar_one_or_none()

    @staticmethod
    def _apply_summary(
        record: AiUserSummary,
        summary: str,
        last_summarized_history_id: int,
        summarized_count: int,
    ) -> None:
        """把新摘要与压缩水位线写入已有摘要行"""
        record.summary = summary
        record.last_summarized_history_id = last_summarized_history_id
        record.summarized_count = summarized_count
        record.updated_at = datetime.now()

    async def upsert_async(
        self,
        db: AsyncSession,
        user_id: int,
        summary: str,
        last_summarized_history_id: int,
        summarized_count: int,
    ) -> AiUserSummary:
        """写入摘要并推进压缩水位线，同一用户只保留一行，唯一键冲突时转为更新"""
        existing = await self.get_by_user_id_async(db, user_id)
        if existing is None:
            record = AiUserSummary(
                user_id=user_id,
                summary=summary,
                last_summarized_history_id=last_summarized_history_id,
                summarized_count=summarized_count,
            )
            db.add(record)
        else:
            self._apply_summary(
                existing, summary, last_summarized_history_id, summarized_count
            )
            record = existing

        try:
            await db.commit()
        except IntegrityError:
            # 跨进程并发首次插入撞唯一索引时回滚并改为更新已有行
            await db.rollback()
            existing = await self.get_by_user_id_async(db, user_id)
            if existing is None:
                raise
            self._apply_summary(
                existing, summary, last_summarized_history_id, summarized_count
            )
            record = existing
            await db.commit()

        await db.refresh(record)
        return record

    async def delete_by_user_id_async(self, db: AsyncSession, user_id: int) -> None:
        """清空用户记忆摘要，与历史记录删除联动

        只提交到会话，事务由调用方统一提交，便于与历史记录删除保持原子
        """
        existing = await self.get_by_user_id_async(db, user_id)
        if existing is None:
            return
        await db.delete(existing)
        await db.flush()


@lru_cache
def get_ai_user_summary_mapper() -> AiUserSummaryMapper:
    """获取用户聊天记忆摘要 Mapper 的进程级单例"""
    return AiUserSummaryMapper()
