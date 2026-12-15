-- ============================================================
-- NestJS 服务 - 验证码发送记录表
-- ============================================================

CREATE TABLE IF NOT EXISTS `verification_code` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '记录ID',
    `channel` VARCHAR(16) NOT NULL COMMENT '发送渠道：email/sms',
    `target_hash` VARCHAR(64) NOT NULL COMMENT '收件目标的 SHA-256 值，邮箱小写归一化后计算',
    `target_masked` VARCHAR(64) NOT NULL COMMENT '脱敏后的收件目标，用于展示',
    `type` VARCHAR(32) NOT NULL COMMENT '验证码用途：register/login/reset/bind',
    `status` VARCHAR(16) NOT NULL COMMENT '发送结果：success/failed',
    `fail_reason` VARCHAR(255) COMMENT '失败原因摘要，成功时为空',
    `create_at` DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT '发送时间',
    PRIMARY KEY (`id`),
    KEY `idx_verification_target_created` (`target_hash`, `create_at`),
    KEY `idx_verification_channel_created` (`channel`, `create_at`),
    KEY `idx_verification_created_at` (`create_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COMMENT = '验证码发送记录表';
