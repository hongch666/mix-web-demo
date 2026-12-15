from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class McpConfigInput(BaseModel):
    server_name: str = Field(
        pattern=r"^[A-Za-z0-9_-]{1,64}$", description="MCP 档案名称"
    )
    transport_type: Literal["stdio", "sse", "streamable_http"] = Field(
        description="传输方式"
    )
    command: str | None = Field(
        default=None, max_length=255, description="预登记的本地命令"
    )
    args: list[str] | None = Field(default=None, description="预登记的命令参数")
    url: str | None = Field(
        default=None, max_length=255, description="预登记的远程 MCP 地址"
    )
    env: dict[str, str] | None = Field(default=None, description="本地命令环境变量")
    headers: dict[str, str] | None = Field(default=None, description="远程请求头")
    description: str = Field(default="", max_length=255, description="档案说明")


class McpConfigItem(McpConfigInput):
    id: int = Field(description="MCP 档案 ID")
    enabled: int = Field(description="是否启用")
    updated_at: datetime | None = Field(description="更新时间")


class McpConfigPage(BaseModel):
    items: list[McpConfigItem] = Field(
        serialization_alias="list", description="MCP 档案列表"
    )
    total: int = Field(description="匹配档案数量")


class McpTestResult(BaseModel):
    success: bool = Field(description="是否连接成功")
    tool_count: int = Field(default=0, description="发现的工具数")
    tool_names: list[str] = Field(default_factory=list, description="工具名称样例")
    message: str = Field(description="测试结果")
