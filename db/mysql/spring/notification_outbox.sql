CREATE TABLE IF NOT EXISTS notification_outbox (
    id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
    event_id VARCHAR(64) NOT NULL COMMENT '通知事件幂等键',
    event_type VARCHAR(32) NOT NULL COMMENT '事件类型',
    payload JSON NOT NULL COMMENT '事件载荷快照',
    status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT '投递状态：pending / sent / failed',
    attempts INT NOT NULL DEFAULT 0 COMMENT '已尝试次数',
    next_attempt_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '下次重试时间',
    sent_at DATETIME(3) NULL COMMENT '确认投递时间',
    last_error VARCHAR(512) NOT NULL DEFAULT '' COMMENT '最近一次投递错误',
    created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '记录创建时间',
    UNIQUE KEY uk_event_id (event_id),
    KEY idx_status_retry (status, next_attempt_at, id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '通用通知事件 outbox';
