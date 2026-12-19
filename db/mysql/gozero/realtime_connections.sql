CREATE TABLE IF NOT EXISTS `realtime_connections` (
    `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '连接记录 ID',
    `connection_id` VARCHAR(64) NOT NULL COMMENT '连接标识',
    `connection_type` VARCHAR(8) NOT NULL COMMENT '连接类型：ws / sse',
    `user_id` BIGINT NOT NULL COMMENT '连接用户 ID',
    `instance_id` VARCHAR(128) NOT NULL DEFAULT '' COMMENT '服务实例标识',
    `remote_addr` VARCHAR(64) NOT NULL DEFAULT '' COMMENT '客户端地址',
    `user_agent` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '客户端 User-Agent',
    `status` VARCHAR(8) NOT NULL COMMENT '连接状态：open / closed',
    `connected_at` DATETIME(3) NOT NULL COMMENT '连接建立时间',
    `disconnected_at` DATETIME(3) NULL DEFAULT NULL COMMENT '连接断开时间',
    `duration_ms` BIGINT UNSIGNED NULL DEFAULT NULL COMMENT '连接时长',
    `close_reason` VARCHAR(32) NOT NULL DEFAULT '' COMMENT '关闭原因',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_connection_id` (`connection_id`),
    KEY `idx_user_connected` (`user_id`, `connected_at`),
    KEY `idx_status_connected` (`status`, `connected_at`),
    KEY `idx_instance_status` (`instance_id`, `status`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '实时连接审计表';
