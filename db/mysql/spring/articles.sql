-- ============================================================
-- Spring 服务 - 文章表
-- ============================================================

CREATE TABLE IF NOT EXISTS `articles` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '文章id',
    `title` VARCHAR(255) NOT NULL COMMENT '文章标题',
    `content` LONGTEXT NOT NULL COMMENT '文章内容',
    `user_id` BIGINT NOT NULL COMMENT '用户id',
    `sub_category_id` BIGINT NOT NULL COMMENT '子分类id',
    `tags` VARCHAR(255) NOT NULL COMMENT '文章标签',
    `status` TINYINT NOT NULL COMMENT '文章状态',
    `views` INT NOT NULL COMMENT '文章浏览量',
    `create_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    KEY `idx_status_create_at` (`status`, `create_at`),
    KEY `idx_user_status_create_at` (`user_id`, `status`, `create_at`),
    KEY `idx_user_create_at` (`user_id`, `create_at`),
    KEY `idx_status_views` (`status`, `views`),
    KEY `idx_status_sub_category` (`status`, `sub_category_id`),
    KEY `idx_sub_category_id` (`sub_category_id`),
    UNIQUE KEY `uk_articles_title` (`title`),
    KEY `idx_update_at` (`update_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '文章表';
