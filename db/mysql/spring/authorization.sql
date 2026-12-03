-- ============================================================
-- Spring 服务 - 用户授权表
-- ============================================================

CREATE TABLE IF NOT EXISTS `authorization` (
    id BIGINT NOT NULL AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    provider VARCHAR(32) NOT NULL,
    provider_user_id VARCHAR(255) COLLATE utf8mb4_0900_bin NOT NULL,
    provider_login VARCHAR(255),
    provider_name VARCHAR(255),
    provider_url VARCHAR(512),
    avatar_url VARCHAR(512),
    email VARCHAR(255),
    provider_data JSON,
    create_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    bound_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    update_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    deleted TINYINT(1) NOT NULL DEFAULT 0,
    active_provider_user_id VARCHAR(255) COLLATE utf8mb4_0900_bin GENERATED ALWAYS AS (
        IF(
            deleted = 0,
            provider_user_id,
            NULL
        )
    ) STORED,
    active_user_id BIGINT GENERATED ALWAYS AS (
        IF(deleted = 0, user_id, NULL)
    ) STORED,
    PRIMARY KEY (id),
    UNIQUE KEY uk_provider_user (
        provider,
        active_provider_user_id
    ),
    UNIQUE KEY uk_user_provider (active_user_id, provider)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;
