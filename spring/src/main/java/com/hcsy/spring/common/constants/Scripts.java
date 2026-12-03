package com.hcsy.spring.common.constants;

/**
 * 脚本类，统一管理数据库 SQL 与 Redis 脚本
 */
public final class Scripts {

    /**
     * 聚合数据库建表 SQL、AI用户插入语句与 Redis 解锁 Lua 脚本
     */
    private Scripts() {
    }

    // ===== Redis Lua 脚本 =====

    /**
     * 分布式锁释放脚本：仅当锁值与持有者一致时才删除，防止误删他人锁
     */
    public static final String REDIS_UNLOCK = "if redis.call('get', KEYS[1]) == ARGV[1] "
        + "then return redis.call('del', KEYS[1]) else return 0 end";

    /** 原子验证当前会话并移除其他会话及令牌索引 */
    public static final String REDIS_KICK_OTHER_SESSIONS = """
        if redis.call('GET', KEYS[3]) ~= ARGV[1] or
           redis.call('HGET', KEYS[2], 'accessToken') ~= ARGV[2] or
           redis.call('GET', KEYS[4]) == '0' or
           redis.call('SISMEMBER', KEYS[1], ARGV[3]) == 0 then
            return -1
        end
        local removed = 0
        local sessions = redis.call('SMEMBERS', KEYS[1])
        for _, session in ipairs(sessions) do
            if session ~= ARGV[3] then
                local key = ARGV[4] .. session
                local access = redis.call('HGET', key, 'accessToken')
                local refresh = redis.call('HGET', key, 'refreshToken')
                if access then redis.call('DEL', ARGV[5] .. access) end
                if refresh then redis.call('DEL', ARGV[6] .. refresh) end
                redis.call('DEL', key)
                removed = removed + redis.call('SREM', KEYS[1], session)
            end
        end
        return removed
        """;

    /** 仅在刷新令牌与会话仍有效时原子轮换令牌 */
    public static final String REDIS_ROTATE_SESSION = """
        if redis.call('GET', KEYS[2]) ~= ARGV[1] or
           redis.call('HGET', KEYS[1], 'refreshToken') ~= ARGV[2] or
           redis.call('SISMEMBER', KEYS[5], ARGV[3]) == 0 or
           redis.call('GET', KEYS[6]) == '0' then
            return 0
        end
        local oldAccess = redis.call('HGET', KEYS[1], 'accessToken')
        if oldAccess then redis.call('DEL', ARGV[8] .. oldAccess) end
        redis.call('DEL', KEYS[2])
        redis.call('HSET', KEYS[1], 'accessToken', ARGV[4])
        redis.call('HSET', KEYS[1], 'refreshToken', ARGV[5])
        redis.call('EXPIRE', KEYS[1], ARGV[7])
        redis.call('SET', KEYS[3], ARGV[1], 'EX', ARGV[6])
        redis.call('SET', KEYS[4], ARGV[1], 'EX', ARGV[7])
        redis.call('EXPIRE', KEYS[5], ARGV[7])
        return 1
        """;

    /** 原子创建会话及其索引 */
    public static final String REDIS_CREATE_SESSION = """
        redis.call('HSET', KEYS[1], 'accessToken', ARGV[2])
        redis.call('HSET', KEYS[1], 'refreshToken', ARGV[3])
        redis.call('HSET', KEYS[1], 'username', ARGV[4])
        redis.call('EXPIRE', KEYS[1], ARGV[6])
        redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[5])
        redis.call('SET', KEYS[3], ARGV[1], 'EX', ARGV[6])
        redis.call('SADD', KEYS[4], ARGV[7])
        redis.call('EXPIRE', KEYS[4], ARGV[6])
        redis.call('SET', KEYS[5], '1')
        return redis.call('SCARD', KEYS[4])
        """;

    /** 原子删除会话与索引，可要求其仍然过期 */
    public static final String REDIS_REMOVE_SESSION = """
        local refresh = redis.call('HGET', KEYS[1], 'refreshToken')
        if ARGV[5] == 'expired' and refresh and redis.call('GET', ARGV[3] .. refresh) == ARGV[4] then
            return 0
        end
        local access = redis.call('HGET', KEYS[1], 'accessToken')
        if access then redis.call('DEL', ARGV[2] .. access) end
        if refresh then redis.call('DEL', ARGV[3] .. refresh) end
        redis.call('DEL', KEYS[1])
        local removed = redis.call('SREM', KEYS[2], ARGV[1])
        if removed > 0 and redis.call('SCARD', KEYS[2]) == 0 then
            redis.call('SET', KEYS[3], '0')
        end
        return removed
        """;

    /** 原子撤销某个用户的全部会话 */
    public static final String REDIS_REMOVE_ALL_SESSIONS = """
        local sessions = redis.call('SMEMBERS', KEYS[1])
        for _, session in ipairs(sessions) do
            local key = ARGV[1] .. session
            local access = redis.call('HGET', key, 'accessToken')
            local refresh = redis.call('HGET', key, 'refreshToken')
            if access then redis.call('DEL', ARGV[2] .. access) end
            if refresh then redis.call('DEL', ARGV[3] .. refresh) end
            redis.call('DEL', key)
        end
        redis.call('DEL', KEYS[1])
        redis.call('SET', KEYS[2], '0')
        return #sessions
        """;

    // ===== 用户初始化 SQL =====

    /** 插入 AI 用户的幂等 SQL */
    public static final String INSERT_AI_USER = "INSERT IGNORE INTO user "
        + "(id, name, password, email, role, img, create_at, update_at) "
        + "VALUES (?, ?, ?, ?, 'ai', ?, NOW(), NOW())";

    // ===== 建表 SQL =====

    /** 用户表建表 SQL */
    public static final String CREATE_USER_TABLE = """
        CREATE TABLE IF NOT EXISTS user (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '用户ID',
            name VARCHAR(255) NOT NULL COMMENT '用户名',
            password VARCHAR(255) COMMENT '密码',
            email VARCHAR(255) COMMENT '邮箱',
            phone VARCHAR(20) COMMENT '手机号',
            age INT COMMENT '年龄',
            role VARCHAR(255) NOT NULL COMMENT '用户权限',
            img VARCHAR(255) COMMENT '用户头像',
            signature VARCHAR(255) COMMENT '个性签名',
            auth_provider VARCHAR(50) NOT NULL DEFAULT 'local' COMMENT '注册来源：local/github/google/phone',
            last_login_at DATETIME COMMENT '最近登录时间',
            create_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            update_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
            UNIQUE KEY uk_user_name (name),
            UNIQUE KEY uk_user_email (email),
            UNIQUE KEY uk_user_phone (phone),
            INDEX idx_update_at (update_at)
        ) COMMENT='用户表'
        """;

    /** 在当前业务库序列化旧 OAuth 表迁移 */
    public static final String LOCK_LEGACY_OAUTH_MIGRATION = "SELECT GET_LOCK(SHA2(CONCAT('oauth2-user:', DATABASE()), 256), 60)";

    /** 释放当前连接持有的 OAuth 迁移锁 */
    public static final String UNLOCK_LEGACY_OAUTH_MIGRATION = "SELECT RELEASE_LOCK(SHA2(CONCAT('oauth2-user:', DATABASE()), 256))";

    /** 检查用户表是否存在 GitHub 旧列 */
    public static final String COUNT_LEGACY_GITHUB_COLUMNS = """
        SELECT COUNT(*) FROM information_schema.columns
        WHERE table_schema = DATABASE() AND table_name = 'user'
          AND column_name IN ('github_id', 'github_login', 'github_url')
        """;

    /** 回填尚未迁移的 GitHub 账号，唯一键冲突时停止迁移 */
    public static final String BACKFILL_LEGACY_GITHUB_AUTHORIZATIONS = """
        INSERT INTO `authorization`
            (user_id, provider, provider_user_id, provider_login, provider_name,
             provider_url, avatar_url, email, create_at, bound_at, update_at)
        SELECT u.id, 'github', CAST(u.github_id AS CHAR), u.github_login, u.name,
               u.github_url, u.img, u.email, u.create_at, u.create_at, u.update_at
        FROM `user` u
        WHERE u.github_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM `authorization` a
              WHERE a.provider = 'github'
                AND a.active_provider_user_id = CAST(u.github_id AS CHAR)
                AND a.user_id = u.id
          )
        """;

    /** 检查历史 GitHub ID 是否仍对应原来的本站用户 */
    public static final String COUNT_UNMAPPED_GITHUB_AUTHORIZATIONS = """
        SELECT COUNT(*) FROM `user` u
        LEFT JOIN `authorization` a ON a.provider = 'github'
            AND a.active_provider_user_id = CAST(u.github_id AS CHAR) AND a.user_id = u.id
        WHERE u.github_id IS NOT NULL AND a.id IS NULL
        """;

    /** 在身份归属核验成功后移除旧字段及其索引 */
    public static final String DROP_LEGACY_GITHUB_COLUMNS = """
        ALTER TABLE `user`
            DROP COLUMN github_id,
            DROP COLUMN github_login,
            DROP COLUMN github_url,
            MODIFY auth_provider VARCHAR(50) NOT NULL DEFAULT 'local'
                COMMENT '注册来源：local/github/google/phone'
        """;

    /** 创建第三方授权表 */
    public static final String CREATE_AUTHORIZATION_TABLE = """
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
            active_provider_user_id VARCHAR(255) COLLATE utf8mb4_0900_bin
                GENERATED ALWAYS AS (IF(deleted = 0, provider_user_id, NULL)) STORED,
            active_user_id BIGINT GENERATED ALWAYS AS (IF(deleted = 0, user_id, NULL)) STORED,
            PRIMARY KEY (id),
            UNIQUE KEY uk_provider_user (provider, active_provider_user_id),
            UNIQUE KEY uk_user_provider (active_user_id, provider)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci
        """;

    /** 文章表建表 SQL */
    public static final String CREATE_ARTICLES_TABLE = """
        CREATE TABLE IF NOT EXISTS articles (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '文章id',
            title VARCHAR(255) NOT NULL COMMENT '文章标题',
            content LONGTEXT NOT NULL COMMENT '文章内容',
            user_id BIGINT NOT NULL COMMENT '用户id',
            sub_category_id BIGINT NOT NULL COMMENT '子分类id',
            tags VARCHAR(255) NOT NULL COMMENT '文章标签',
            status TINYINT NOT NULL COMMENT '文章状态',
            views INT NOT NULL COMMENT '文章浏览量',
            create_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            update_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
            INDEX idx_status_create_at (status, create_at),
            INDEX idx_user_status_create_at (user_id, status, create_at),
            INDEX idx_user_create_at (user_id, create_at),
            INDEX idx_status_views (status, views),
            INDEX idx_status_sub_category (status, sub_category_id),
            INDEX idx_sub_category_id (sub_category_id),
            UNIQUE KEY uk_articles_title (title),
            INDEX idx_update_at (update_at)
        ) COMMENT='文章表'
        """;

    /** 分类表建表 SQL */
    public static final String CREATE_CATEGORY_TABLE = """
        CREATE TABLE IF NOT EXISTS category (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            name VARCHAR(255) NOT NULL COMMENT '分类名称',
            create_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
            UNIQUE KEY uk_category_name (name)
        ) COMMENT='分类表'
        """;

    /** 子分类表建表 SQL */
    public static final String CREATE_SUBCATEGORY_TABLE = """
        CREATE TABLE IF NOT EXISTS sub_category (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            name VARCHAR(255) NOT NULL COMMENT '子分类名称',
            category_id BIGINT NOT NULL COMMENT '所属分类ID',
            create_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
            UNIQUE KEY uk_sub_category_category_name (category_id, name),
            FOREIGN KEY (category_id) REFERENCES category(id) ON DELETE CASCADE
        ) COMMENT='子分类表'
        """;

    /** 分类权威参考文本表建表 SQL */
    public static final String CREATE_CATEGORY_REFERENCE_TABLE = """
        CREATE TABLE IF NOT EXISTS category_reference (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            sub_category_id BIGINT NOT NULL COMMENT '子分类ID',
            type VARCHAR(255) NOT NULL COMMENT '权威参考文本类型，link/pdf',
            link VARCHAR(255) COMMENT '权威参考文本链接',
            pdf VARCHAR(255) COMMENT '权威参考文本PDF链接（OSS）',
            UNIQUE KEY uk_sub_category (sub_category_id),
            FOREIGN KEY (sub_category_id) REFERENCES sub_category(id) ON DELETE CASCADE
        ) COMMENT='分类权威参考文本表'
        """;

    /** 文章评论表建表 SQL */
    public static final String CREATE_COMMENTS_TABLE = """
        CREATE TABLE IF NOT EXISTS comments (
            id BIGINT NOT NULL PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            content TEXT COMMENT '评论内容',
            star DOUBLE COMMENT '星级评分，0~10',
            user_id BIGINT NOT NULL COMMENT '用户ID',
            article_id BIGINT NOT NULL COMMENT '文章ID',
            create_time DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            update_time DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
            INDEX idx_user_create_time (user_id, create_time),
            INDEX idx_article_star (article_id, star),
            INDEX idx_update_time_id (update_time, id)
        ) COMMENT='文章评论表'
        """;

    /** 文章点赞表建表 SQL */
    public static final String CREATE_LIKES_TABLE = """
        CREATE TABLE IF NOT EXISTS likes (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            article_id BIGINT NOT NULL COMMENT '文章ID',
            user_id BIGINT NOT NULL COMMENT '用户ID',
            created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            UNIQUE KEY uk_article_user (article_id, user_id),
            KEY idx_user_created (user_id, created_time),
            KEY idx_created_time_id (created_time, id)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '文章用户点赞表'
        """;

    /** 文章收藏表建表 SQL */
    public static final String CREATE_COLLECTS_TABLE = """
        CREATE TABLE IF NOT EXISTS collects (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            article_id BIGINT NOT NULL COMMENT '文章ID',
            user_id BIGINT NOT NULL COMMENT '用户ID',
            created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            UNIQUE KEY uk_article_user (article_id, user_id),
            KEY idx_user_created (user_id, created_time),
            KEY idx_created_time_id (created_time, id)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '文章用户收藏表'
        """;

    /** 用户关注表建表 SQL */
    public static final String CREATE_FOCUS_TABLE = """
        CREATE TABLE IF NOT EXISTS focus (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            user_id BIGINT NOT NULL COMMENT '用户ID',
            focus_id BIGINT NOT NULL COMMENT '关注的用户ID',
            created_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            UNIQUE KEY uk_user_focus (user_id, focus_id),
            KEY idx_focus_created (focus_id, created_time),
            KEY idx_user_created (user_id, created_time),
            KEY idx_created_time_id (created_time, id)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '关注表'
        """;

    // ===== 业务查询 SQL =====

    /**
     * 导出 Excel 的多表 JOIN 查询，包含作者、分类、点赞、收藏与作者被关注数统计
     */
    public static final String EXPORT_ARTICLES_EXCEL_SQL = """
        SELECT a.id AS id, a.title AS title, a.content AS content, a.user_id AS user_id,
               u.name AS username, a.tags AS tags, a.status AS status,
               a.create_at AS create_at, a.update_at AS update_at, a.views AS views,
               a.sub_category_id AS sub_category_id, sc.name AS sub_category_name,
               c.id AS category_id, c.name AS category_name,
               (SELECT COUNT(*) FROM likes l WHERE l.article_id = a.id) AS like_count,
               (SELECT COUNT(*) FROM collects cl WHERE cl.article_id = a.id) AS collect_count,
               (SELECT COUNT(*) FROM focus f WHERE f.focus_id = a.user_id) AS author_follow_count
        FROM articles a
        LEFT JOIN `user` u ON a.user_id = u.id
        LEFT JOIN sub_category sc ON a.sub_category_id = sc.id
        LEFT JOIN category c ON sc.category_id = c.id
        ORDER BY a.id
        """;
}
