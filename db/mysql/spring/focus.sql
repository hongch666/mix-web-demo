-- ============================================================
-- Spring 服务 - 关注表
-- ============================================================

CREATE TABLE IF NOT EXISTS `focus` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键',
    `user_id` BIGINT NOT NULL COMMENT '用户ID',
    `focus_id` BIGINT NOT NULL COMMENT '关注的用户ID',
    `created_time` TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_focus` (`user_id`, `focus_id`),
    KEY `idx_focus_created` (`focus_id`, `created_time`),
    KEY `idx_focus_id_id` (`focus_id`, `id`),
    KEY `idx_user_created` (`user_id`, `created_time`),
    KEY `idx_created_time_id` (`created_time`, `id`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '关注表';
