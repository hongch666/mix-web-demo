from pydantic import BaseModel, Field


class ApiLogResponse(BaseModel):
    """接口日志统计响应模型，包含平均响应时间与调用次数"""

    api_path: str = Field(description="API 路径，尾部合并扇区取值为「其他」")
    api_method: str = Field(description="请求方法，尾部合并扇区取值为 *")
    api_description: str = Field(
        description="API 描述，尾部合并扇区取值为「其余接口合并」"
    )
    avg_response_time: float = Field(
        description="平均响应时间，尾部合并扇区按各接口调用次数加权"
    )
    call_count: int = Field(
        description="调用次数，尾部合并扇区为被合并接口的调用次数之和"
    )
