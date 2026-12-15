-- ============================================================
-- FastAPI 服务 - AI 调用记录表
-- ============================================================

CREATE TABLE IF NOT EXISTS `ai_call` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '记录ID',
    `user_id` BIGINT COMMENT '触发用户ID，系统调用为空',
    `scene` VARCHAR(32) NOT NULL COMMENT '调用场景：chat_send/chat_stream/basic_chat/with_reference_chat/summarize_content',
    `provider` VARCHAR(32) NOT NULL COMMENT '模型提供方标识，如 GPT/GLM/Gemini',
    `model` VARCHAR(128) NOT NULL COMMENT '实际调用的模型名称',
    `streaming` TINYINT NOT NULL DEFAULT 0 COMMENT '是否流式调用：1 是，0 否',
    `status` VARCHAR(16) NOT NULL COMMENT '调用结果：success/failed',
    `duration_ms` INT NOT NULL DEFAULT 0 COMMENT '调用耗时（毫秒）',
    `input_chars` INT NOT NULL DEFAULT 0 COMMENT '输入字符数',
    `output_chars` INT NOT NULL DEFAULT 0 COMMENT '输出字符数',
    `error_message` VARCHAR(512) COMMENT '失败原因摘要，成功时为空',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '调用时间',
    PRIMARY KEY (`id`),
    KEY `idx_ai_call_created_at` (`created_at`),
    KEY `idx_ai_call_user_created` (`user_id`, `created_at`),
    KEY `idx_ai_call_provider_created` (`provider`, `created_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COMMENT = 'AI调用记录表';
