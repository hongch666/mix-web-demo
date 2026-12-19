CREATE TABLE IF NOT EXISTS `user_notifications` (
    `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '通知 ID',
    `event_id` VARCHAR(64) NOT NULL COMMENT '事件幂等键',
    `user_id` BIGINT NOT NULL COMMENT '接收用户 ID',
    `user_seq` BIGINT UNSIGNED NOT NULL COMMENT '用户通知序号',
    `type` VARCHAR(32) NOT NULL COMMENT '通知类型',
    `payload` JSON NOT NULL COMMENT '通知载荷快照',
    `is_read` TINYINT NOT NULL DEFAULT 0 COMMENT '是否已读',
    `created_at` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '通知创建时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_event_user` (`event_id`, `user_id`),
    UNIQUE KEY `uk_user_seq` (`user_id`, `user_seq`),
    KEY `idx_user_unread_seq` (`user_id`, `is_read`, `user_seq`),
    KEY `idx_user_seq` (`user_id`, `user_seq`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '用户通知表';
