from typing import Literal

from pydantic import BaseModel, Field


class UserStatsInput(BaseModel):
    """用户统计查询参数"""

    user_id: int = Field(gt=0, description="目标用户 ID")


class FollowerTrendInput(BaseModel):
    """粉丝趋势统计周期"""

    period: Literal["day", "month", "year"] = Field(description="统计周期")
