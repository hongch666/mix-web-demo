from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class AiUserConfigData(BaseModel):
    """数据库配置快照"""

    model_config = ConfigDict(from_attributes=True, frozen=True)

    id: int = Field(description="配置 ID")
    service_key: str = Field(description="聊天服务标识")
    user_id: int = Field(description="Spring AI 用户 ID")
    closeai_model_id: str = Field(description="CloseAI 模型 ID")
    enabled: int = Field(description="模型是否启用")
    sort_order: int = Field(description="展示顺序")
    remark: str = Field(description="备注")
    created_at: datetime = Field(description="创建时间")
    updated_at: datetime = Field(description="修改时间")


class AiUserProfile(BaseModel):
    """Spring AI 用户资料"""

    email: str | None = Field(default=None, max_length=255, description="邮箱")
    img: str | None = Field(default=None, max_length=255, description="头像")
    signature: str | None = Field(default=None, max_length=255, description="签名")


class AiModelFields(BaseModel):
    """模型配置字段"""

    closeai_model_id: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ] = Field(description="CloseAI 模型 ID")
    enabled: Literal[0, 1] = Field(default=1, description="模型启停状态")
    sort_order: int = Field(
        default=0, ge=-2147483648, le=2147483647, description="排序"
    )
    remark: str = Field(default="", max_length=255, description="备注")


class AiModelCreate(AiModelFields):
    service_key: str = Field(
        pattern=r"^[A-Za-z][A-Za-z0-9_]{0,31}$", description="聊天服务标识"
    )


class AiUserCreate(AiModelCreate, AiUserProfile):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
    ] = Field(description="AI 用户名")


class AiUserUpdate(AiModelFields, AiUserProfile):
    pass


class AiEnabledUpdate(BaseModel):
    enabled: Literal[0, 1] = Field(description="启停状态")


class AiSortUpdate(BaseModel):
    """AI 模型展示顺序调整参数"""

    direction: Literal["up", "down"] = Field(
        description="移动方向，up 上移一位，down 下移一位"
    )


class AiUserBinding(BaseModel):
    user_id: int = Field(gt=0, description="Spring AI 用户 ID")


class AiUserItem(AiUserProfile):
    user_id: int = Field(description="Spring AI 用户 ID")
    name: str = Field(description="AI 用户名")
    configured: bool = Field(default=False, description="是否存在模型配置")
    config_id: int | None = Field(default=None, description="模型配置 ID")
    service_key: str | None = Field(default=None, description="聊天服务标识")
    closeai_model_id: str | None = Field(default=None, description="CloseAI 模型 ID")
    enabled: int | None = Field(default=None, description="模型是否启用")
    sort_order: int | None = Field(default=None, description="展示顺序")
    remark: str | None = Field(default=None, description="备注")
    updated_at: datetime | None = Field(default=None, description="修改时间")


class AiUserPage(BaseModel):
    total: int = Field(description="匹配记录总数")
    items: list[AiUserItem] = Field(
        serialization_alias="list", description="AI 用户列表"
    )


class AiChatModelMetadata(BaseModel):
    service_key: str = Field(description="聊天服务标识")
    user_id: int = Field(description="Spring AI 用户 ID")
    name: str = Field(description="展示名称")
    img: str | None = Field(default=None, description="头像")
