CREATE TABLE IF NOT EXISTS `realtime_user_cursors` (
    `id` BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '主键',
    `user_id` BIGINT NOT NULL COMMENT '用户 ID',
    `stream_type` VARCHAR(16) NOT NULL COMMENT '数据流类型：chat / notification',
    `last_seq` BIGINT UNSIGNED NOT NULL DEFAULT 0 COMMENT '最后分配的用户级序号',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_stream` (`user_id`, `stream_type`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '实时数据流用户游标';
