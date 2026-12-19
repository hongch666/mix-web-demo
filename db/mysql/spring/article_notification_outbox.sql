CREATE TABLE IF NOT EXISTS `article_notification_outbox` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键',
    `event_id` VARCHAR(64) NOT NULL COMMENT '文章发布事件幂等键',
    `article_id` BIGINT NOT NULL COMMENT '文章 ID',
    `author_id` BIGINT NOT NULL COMMENT '作者用户 ID',
    `author_name` VARCHAR(128) NOT NULL COMMENT '作者名称快照',
    `title` VARCHAR(512) NOT NULL COMMENT '文章标题快照',
    `published_at` DATETIME(3) NOT NULL COMMENT '文章发布时间',
    `status` VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT '投递状态：pending / sent / failed',
    `attempts` INT NOT NULL DEFAULT 0 COMMENT '已尝试次数',
    `next_attempt_at` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '下次重试时间',
    `sent_at` DATETIME(3) NULL COMMENT '确认投递时间',
    `last_error` VARCHAR(512) NOT NULL DEFAULT '' COMMENT '最近一次投递错误',
    `created_at` DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '记录创建时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_event_id` (`event_id`),
    KEY `idx_status_retry` (`status`, `next_attempt_at`, `id`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '文章通知事件 outbox';
