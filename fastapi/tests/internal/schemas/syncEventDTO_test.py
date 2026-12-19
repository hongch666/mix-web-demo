from app.internal.schemas import SyncEventMessage


# 同步事件 MQ 消息能解析 Spring 下发的事件负载
def test_sync_event_message_parses_spring_event() -> None:
    message = SyncEventMessage.model_validate(
        {
            "schema_version": 1,
            "event_id": "evt-1",
            "target": "vector",
            "resource": "articles",
            "change_type": "update",
            "ids": [1, 2],
            "action": "edit",
            "trigger_user_id": 7,
            "trigger_username": "tester",
            "occurred_at": "2026-10-04T20:00:00",
        }
    )

    assert message.schema_version == 1
    assert message.event_id == "evt-1"
    assert message.target == "vector"
    assert message.resource == "articles"
    assert message.change_type == "update"
    assert message.ids == [1, 2]
    assert message.trigger_user_id == 7


# 缺失字段时使用安全默认值
def test_sync_event_message_defaults() -> None:
    message = SyncEventMessage.model_validate({})

    assert message.schema_version == 1
    assert message.resource == ""
    assert message.change_type == ""
    assert message.ids == []
    assert message.trigger_user_id is None
