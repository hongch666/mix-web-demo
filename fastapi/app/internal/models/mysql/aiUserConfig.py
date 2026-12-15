from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class AiUserConfig(Base):
    """Spring AI 用户与 CloseAI 模型的关联配置"""

    __tablename__ = "ai_user_config"
    __table_args__ = (
        UniqueConstraint("service_key", name="uk_ai_user_config_service_key"),
        UniqueConstraint("user_id", name="uk_ai_user_config_user_id"),
        Index("idx_ai_user_config_enabled_sort", "enabled", "sort_order"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    service_key: Mapped[str] = mapped_column(
        String(32, collation="utf8mb4_bin"), nullable=False
    )
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    closeai_model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    enabled: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )
    sort_order: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )
    remark: Mapped[str] = mapped_column(String(255), nullable=False, server_default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=datetime.now,
    )
