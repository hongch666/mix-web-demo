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

    /** 键不存在时的脚本返回标记，供 Java 侧区分取值成功与键缺失 */
    public static final String REDIS_GET_AND_DELETE_MISSING = "__MISS__";

    /**
     * 一次性读取删除脚本：替代 Redis 6.2 才支持的 GETDEL 命令，兼容 6.0 及更低版本，键缺失时返回约定标记而不是 nil
     */
    public static final String REDIS_GET_AND_DELETE = """
        local value = redis.call('GET', KEYS[1])
        if not value then return '%s' end
        redis.call('DEL', KEYS[1])
        return value
        """.formatted(REDIS_GET_AND_DELETE_MISSING);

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
            auth_provider VARCHAR(50) NOT NULL DEFAULT 'local' COMMENT '注册来源：local/github/google/phone/wechat_miniprogram',
            last_login_at DATETIME COMMENT '最近登录时间',
            create_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
            update_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
            UNIQUE KEY uk_user_name (name),
            UNIQUE KEY uk_user_email (email),
            UNIQUE KEY uk_user_phone (phone),
            INDEX idx_update_at (update_at)
        ) COMMENT='用户表'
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
            UNIQUE KEY uk_sub_category_category_name (category_id, name)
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
            UNIQUE KEY uk_sub_category (sub_category_id)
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
            KEY idx_focus_id_id (focus_id, id),
            KEY idx_user_created (user_id, created_time),
            KEY idx_created_time_id (created_time, id)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '关注表'
        """;

    /** 文章发布事件 outbox 建表 SQL，保证业务事务提交后可重试投递 MQ */
    public static final String CREATE_ARTICLE_NOTIFICATION_OUTBOX_TABLE = """
        CREATE TABLE IF NOT EXISTS article_notification_outbox (
            id BIGINT PRIMARY KEY AUTO_INCREMENT COMMENT '主键',
            event_id VARCHAR(64) NOT NULL COMMENT '文章发布事件幂等键',
            article_id BIGINT NOT NULL COMMENT '文章ID',
            author_id BIGINT NOT NULL COMMENT '作者用户ID',
            author_name VARCHAR(128) NOT NULL COMMENT '作者名称快照',
            title VARCHAR(512) NOT NULL COMMENT '文章标题快照',
            published_at DATETIME(3) NOT NULL COMMENT '文章发布时间',
            status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT '投递状态：pending / sent / failed',
            attempts INT NOT NULL DEFAULT 0 COMMENT '已尝试次数',
            next_attempt_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '下次重试时间',
            sent_at DATETIME(3) NULL COMMENT '确认投递时间',
            last_error VARCHAR(512) NOT NULL DEFAULT '' COMMENT '最近一次投递错误',
            created_at DATETIME(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '记录创建时间',
            UNIQUE KEY uk_event_id (event_id),
            KEY idx_status_retry (status, next_attempt_at, id)
        ) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci COMMENT = '文章通知事件 outbox'
        """;

    /** 将新文章发布事件写入 outbox */
    public static final String INSERT_ARTICLE_NOTIFICATION_OUTBOX = """
        INSERT INTO article_notification_outbox
            (event_id, article_id, author_id, author_name, title, published_at)
        VALUES (:eventId, :articleId, :authorId, :authorName, :title, :publishedAt)
        """;

    /** 查询到期的待投递文章通知 outbox 事件 */
    public static final String SELECT_PENDING_ARTICLE_NOTIFICATION_OUTBOX = """
        SELECT id, event_id, article_id, author_id, author_name, title, published_at
        FROM article_notification_outbox
        WHERE status = 'pending' AND next_attempt_at <= CURRENT_TIMESTAMP(3)
        ORDER BY id ASC
        LIMIT 100
        """;

    /** 将文章通知 outbox 事件标记为已确认投递 */
    public static final String MARK_ARTICLE_NOTIFICATION_OUTBOX_SENT = """
        UPDATE article_notification_outbox
        SET status = 'sent', sent_at = CURRENT_TIMESTAMP(3), last_error = ''
        WHERE id = :id AND status = 'pending'
        """;

    /** 增加文章通知 outbox 重试次数并设置有界指数退避时间，达到最大次数后标记 failed */
    public static final String MARK_ARTICLE_NOTIFICATION_OUTBOX_RETRY = """
        UPDATE article_notification_outbox
        SET status = CASE WHEN attempts + 1 >= 10 THEN 'failed' ELSE 'pending' END,
            attempts = attempts + 1,
            next_attempt_at = DATE_ADD(CURRENT_TIMESTAMP(3), INTERVAL LEAST(POW(2, LEAST(attempts, 8)), 300) SECOND),
            last_error = :lastError
        WHERE id = :id AND status = 'pending'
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
