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

-- AI 模型初始化数据，与 Spring 的默认 AI 用户一一对应
INSERT IGNORE INTO ai_user_config (service_key, user_id, closeai_model_id, sort_order)
VALUES
    ('GLM', 1005, 'glm-5.3-flash', 1),
    ('Gemini', 1002, 'gemini-3.5-flash-lite', 2),
    ('GPT', 1003, 'gpt-6-luna', 3),
    ('DeepSeek', 1004, 'deepseek-v4.1-flash-1214', 4),
    ('Claude', 1001, 'claude-haiku-5-5', 5),
    ('Qwen', 1006, 'qwen3.8-flash', 6);
