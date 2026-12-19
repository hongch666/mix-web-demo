from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.core.constants import SyncConstants


class SyncEventMessage(BaseModel):
    """跨服务同步增量事件 MQ 消息，字段与 Spring 发布契约保持一致"""

    schema_version: int = Field(
        default=SyncConstants.SCHEMA_VERSION, description="消息契约版本"
    )
    event_id: str = Field(default="", description="事件唯一标识")
    target: str = Field(default="", description="同步目标：vector、neo4j、warehouse")
    resource: str = Field(default="", description="资源名，如 articles、comments")
    change_type: str = Field(default="", description="变更类型：insert、update、delete")
    ids: list[int] = Field(default_factory=list, description="受影响的主键集合")
    action: str = Field(default="", description="原始业务操作类型")
    trigger_user_id: Optional[int] = Field(
        default=None, description="触发变更的用户 ID"
    )
    trigger_username: Optional[str] = Field(
        default=None, description="触发变更的用户名"
    )
    occurred_at: str = Field(default="", description="事件产生时间")
