-- ============================================================
-- Spring 服务 - 用户表
-- ============================================================

CREATE TABLE IF NOT EXISTS `user` (
    `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '用户ID',
    `name` VARCHAR(255) NOT NULL COMMENT '用户名',
    `password` VARCHAR(255) COMMENT '密码',
    `email` VARCHAR(255) COMMENT '邮箱',
    `phone` VARCHAR(20) COMMENT '手机号',
    `age` INT COMMENT '年龄',
    `role` VARCHAR(255) NOT NULL COMMENT '用户权限',
    `img` VARCHAR(255) COMMENT '用户头像',
    `signature` VARCHAR(255) COMMENT '个性签名',
    `auth_provider` VARCHAR(50) NOT NULL DEFAULT 'local' COMMENT '注册来源：local/github/google/phone/wechat_miniprogram',
    `last_login_at` DATETIME COMMENT '最近登录时间',
    `create_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    `update_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
    PRIMARY KEY (`id`),
    UNIQUE KEY `uk_user_name` (`name`),
    UNIQUE KEY `uk_user_email` (`email`),
    UNIQUE KEY `uk_user_phone` (`phone`),
    INDEX `idx_update_at` (`update_at`)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '用户表';
