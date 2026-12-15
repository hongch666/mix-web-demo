-- ============================================================
-- NestJS 服务 - 下载记录表
-- ============================================================

CREATE TABLE IF NOT EXISTS `download` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '记录ID',
    `article_id` BIGINT NOT NULL COMMENT '文章ID',
    `user_id` BIGINT COMMENT '下载用户ID，未登录可下载公开文章时为空',
    `format` VARCHAR(16) NOT NULL COMMENT '导出格式：word/markdown/pdf',
    `status` VARCHAR(16) NOT NULL COMMENT '导出结果：success/failed',
    `error_message` VARCHAR(255) COMMENT '失败原因摘要，成功时为空',
    `create_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '下载时间',
    PRIMARY KEY (`id`),
    KEY `idx_download_user_created` (`user_id`, `create_at`),
    KEY `idx_download_article_created` (`article_id`, `create_at`),
    KEY `idx_download_created_at` (`create_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COMMENT = '文章下载记录表';
