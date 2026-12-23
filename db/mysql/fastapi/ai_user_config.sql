CREATE TABLE IF NOT EXISTS `ai_user_config` (
    `id` BIGINT NOT NULL AUTO_INCREMENT,
    `service_key` VARCHAR(32) COLLATE utf8mb4_bin NOT NULL,
    `user_id` BIGINT NOT NULL,
    `closeai_model_id` VARCHAR(128) NOT NULL,
    `enabled` INT NOT NULL DEFAULT 1,
    `sort_order` INT NOT NULL DEFAULT 0,
    `remark` VARCHAR(255) NOT NULL DEFAULT '',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_ai_user_config_service_key` (`service_key`),
    UNIQUE KEY `uk_ai_user_config_user_id` (`user_id`),
    KEY `idx_ai_user_config_enabled_sort` (`enabled`, `sort_order`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COMMENT = 'AI 用户与 CloseAI 模型关联';
