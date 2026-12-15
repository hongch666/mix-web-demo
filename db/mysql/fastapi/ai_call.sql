-- ============================================================
-- FastAPI 服务 - AI 调用记录表
-- ============================================================

CREATE TABLE IF NOT EXISTS `ai_call` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '记录ID',
    `run_id` VARCHAR(64) COMMENT 'LangChain 运行ID，用于关联 LangSmith 追踪',
    `user_id` BIGINT COMMENT '触发用户ID，系统调用为空',
    `scene` VARCHAR(32) NOT NULL COMMENT '调用场景：intent_route/memory_compact/rag_hyde/chat_send/chat_stream/basic_chat/with_reference_chat/summarize_content/llm_call',
    `provider` VARCHAR(32) NOT NULL COMMENT '模型提供方标识，如 GPT/GLM/Gemini/CloseAI',
    `model` VARCHAR(128) NOT NULL COMMENT '实际调用的模型名称',
    `streaming` TINYINT NOT NULL DEFAULT 0 COMMENT '是否流式调用：1 是，0 否',
    `status` VARCHAR(16) NOT NULL COMMENT '调用结果：success/failed',
    `duration_ms` INT NOT NULL DEFAULT 0 COMMENT '调用耗时（毫秒）',
    `input_chars` INT NOT NULL DEFAULT 0 COMMENT '输入字符数',
    `output_chars` INT NOT NULL DEFAULT 0 COMMENT '输出字符数',
    `input_tokens` INT NOT NULL DEFAULT 0 COMMENT '输入 token 数，模型未返回用量时为 0',
    `output_tokens` INT NOT NULL DEFAULT 0 COMMENT '输出 token 数，模型未返回用量时为 0',
    `error_message` VARCHAR(512) COMMENT '失败原因摘要，成功时为空',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '调用时间',
    PRIMARY KEY (`id`),
    KEY `idx_ai_call_created_at` (`created_at`),
    KEY `idx_ai_call_user_created` (`user_id`, `created_at`),
    KEY `idx_ai_call_provider_created` (`provider`, `created_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COMMENT = 'AI调用记录表';
