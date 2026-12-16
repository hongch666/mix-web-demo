import pytest
from pydantic import ValidationError

from app.internal.schemas import AiSortUpdate


# 上下两个方向都是合法入参
def test_ai_sort_update_accepts_up_and_down() -> None:
    assert AiSortUpdate(direction="up").direction == "up"
    assert AiSortUpdate(direction="down").direction == "down"


# 其它方向被参数校验拒绝
def test_ai_sort_update_rejects_unknown_direction() -> None:
    with pytest.raises(ValidationError):
        AiSortUpdate(direction="left")
