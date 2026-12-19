package com.hcsy.spring.entity.event;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.constants.SyncChangeType;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.constants.SyncTarget;

import com.fasterxml.jackson.databind.ObjectMapper;

class SyncEventMessageTest {

    private final ObjectMapper objectMapper = new ObjectMapper();

    @Test
    @DisplayName("同步事件消息序列化为下划线字段并与跨服务契约一致")
    void serializesSnakeCaseContract() throws Exception {
        ChangeEvent event = ChangeEvent.of(SyncResource.ARTICLES, SyncChangeType.UPDATE, List.of(1L, 2L),
            SyncAction.EDIT.value());
        event.setTriggerUserId(7L);
        event.setTriggerUsername("tester");

        SyncEventMessage message = SyncEventMessage.from(event, SyncTarget.ES);
        String json = objectMapper.writeValueAsString(message);

        assertTrue(json.contains("\"schema_version\":1"));
        assertTrue(json.contains("\"event_id\":\"" + event.getEventId() + "\""));
        assertTrue(json.contains("\"target\":\"es\""));
        assertTrue(json.contains("\"resource\":\"articles\""));
        assertTrue(json.contains("\"change_type\":\"update\""));
        assertTrue(json.contains("\"ids\":[1,2]"));
        assertTrue(json.contains("\"action\":\"edit\""));
        assertTrue(json.contains("\"trigger_user_id\":7"));
        assertTrue(json.contains("\"trigger_username\":\"tester\""));
        assertTrue(json.contains("\"occurred_at\":\"" + event.getOccurredAt() + "\""));
    }

    @Test
    @DisplayName("多个目标复用同一事件标识，缺失事件标识时补齐并回写")
    void reusesAndBackfillsEventIdAcrossTargets() {
        ChangeEvent event = ChangeEvent.builder()
            .resource(SyncResource.ARTICLES)
            .changeType(SyncChangeType.DELETE.value())
            .ids(List.of(3L))
            .build();

        SyncEventMessage esMessage = SyncEventMessage.from(event, SyncTarget.ES);
        SyncEventMessage neo4jMessage = SyncEventMessage.from(event, SyncTarget.NEO4J);

        assertNotNull(event.getEventId());
        assertEquals(event.getEventId(), esMessage.eventId());
        assertEquals(event.getEventId(), neo4jMessage.eventId());
        assertEquals(SyncTarget.NEO4J, neo4jMessage.target());
    }
}
