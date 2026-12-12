from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class AiHistory(Base):
    """AI 历史记录实体类

    业务索引直接在模型上声明，随 create_all 建表一并创建；
    已有表的新增索引属于人工 DDL，启动期不再补齐
    """

    __tablename__ = "ai_history"
    # 按用户读取上下文、按用户清理历史的覆盖索引
    __table_args__ = (
        Index("idx_user_created", "user_id", "created_at", "id"),
        Index("idx_user_id_id", "user_id", "id"),
    )
    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, index=True, autoincrement=True
    )
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ask: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reply: Mapped[str] = mapped_column(Text, nullable=False, default="")
    thinking: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_type: Mapped[str] = mapped_column(String(50), nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, default=datetime.now
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True, default=datetime.now
    )
