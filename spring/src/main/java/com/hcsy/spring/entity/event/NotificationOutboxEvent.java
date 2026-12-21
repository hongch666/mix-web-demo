package com.hcsy.spring.entity.event;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

/** 通知队列使用的跨服务消息信封 */
@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record NotificationOutboxEvent(String eventId, String eventType, JsonNode payload) {
}
