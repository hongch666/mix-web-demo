-- ============================================================
-- NestJS 服务 - OAuth2 回调记录表
-- ============================================================

CREATE TABLE IF NOT EXISTS `oauth2` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '记录ID',
    `provider` VARCHAR(32) NOT NULL COMMENT '第三方平台：github/google',
    `intent` VARCHAR(16) NOT NULL COMMENT '操作意图：login/bind',
    `user_id` BIGINT COMMENT '关联的站内用户ID，回调完成前失败时为空',
    `success` TINYINT NOT NULL DEFAULT 0 COMMENT '是否成功：1 是，0 否',
    `reason` VARCHAR(64) NOT NULL DEFAULT 'success' COMMENT '结果原因码：success/cancelled/conflict/email_conflict/oauth_failed 等',
    `create_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '回调处理时间',
    PRIMARY KEY (`id`),
    KEY `idx_oauth_callback_provider_created` (`provider`, `create_at`),
    KEY `idx_oauth_callback_user_created` (`user_id`, `create_at`),
    KEY `idx_oauth_callback_created_at` (`create_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COMMENT = 'OAuth2回调记录表';
