package com.hcsy.spring.entity.po;

import java.time.LocalDateTime;

import org.springframework.data.annotation.Id;
import org.springframework.data.relational.core.mapping.Table;

import lombok.Data;

/** 同步事件 Outbox 持久化实体，记录事件载荷及投递状态 */
@Data
@Table("sync_event_outbox")
public class SyncEventOutbox {

    @Id
    private Long id;
    private String eventId;
    private String target;
    private String resource;
    private String changeType;
    private String dedupeKey;
    private String payload;
    private Status status;
    private Integer attempts;
    private LocalDateTime nextAttemptAt;
    private LocalDateTime sentAt;
    private String lastError;
    private LocalDateTime createdAt;

    /** 与现有表中的投递状态值对应 */
    public enum Status {
        pending, sent, failed
    }
}
