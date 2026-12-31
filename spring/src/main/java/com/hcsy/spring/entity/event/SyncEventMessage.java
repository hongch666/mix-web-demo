package com.hcsy.spring.entity.event;

import java.util.List;
import java.util.UUID;

import com.hcsy.spring.common.constants.Messages;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

/**
 * 通过 RabbitMQ 下发的同步增量事件消息，字段与 GoZero、FastAPI 消费契约保持一致
 */
@JsonNaming(PropertyNamingStrategies.SnakeCaseStrategy.class)
public record SyncEventMessage(
    int schemaVersion,
    String eventId,
    String target,
    String resource,
    String changeType,
    List<Long> ids,
    String action,
    Long triggerUserId,
    String triggerUsername,
    String occurredAt) {

    /** 当前同步事件消息契约版本 */
    public static final int CURRENT_SCHEMA_VERSION = 1;

    /**
     * 由变更事件构建指定目标的 MQ 消息，事件缺少 event_id 时补齐并回写原事件
     */
    public static SyncEventMessage from(ChangeEvent event, String target) {
        if (event == null) {
            throw new IllegalArgumentException(Messages.SYNC_EVENT_REQUIRED);
        }
        String eventId = event.getEventId();
        if (eventId == null || eventId.isBlank()) {
            eventId = UUID.randomUUID().toString();
            event.setEventId(eventId);
        }
        return new SyncEventMessage(
            CURRENT_SCHEMA_VERSION,
            eventId,
            target,
            event.getResource(),
            event.getChangeType(),
            event.getIds() == null ? List.of() : List.copyOf(event.getIds()),
            event.getAction(),
            event.getTriggerUserId(),
            event.getTriggerUsername(),
            event.getOccurredAt());
    }
}
