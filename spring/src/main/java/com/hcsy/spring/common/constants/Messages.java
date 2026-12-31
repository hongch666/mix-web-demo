package com.hcsy.spring.common.constants;

/**
 * 消息类常量 — 日志消息、用户提示、状态描述
 */
public class Messages {

    /**
     * 聚合日志消息、用户提示与错误描述等文案常量
     */
    private Messages() {
    }

    // ===== 错误信息 =====

    /** 收藏失败且可能重复收藏的用户提示 */
    public static final String COLLECT_FAIL = "收藏失败，可能已经收藏过了";
    /** 取消收藏时记录不存在的用户提示 */
    public static final String UNCOLLECT_FAIL = "取消收藏失败，记录不存在";
    /** 点赞失败且可能重复点赞的用户提示 */
    public static final String LIKE_FAIL = "点赞失败，可能已经点过赞了";
    /** 取消点赞时记录不存在的用户提示 */
    public static final String UNLIKE_FAIL = "取消点赞失败，记录不存在";
    /** 关注失败且可能重复关注的用户提示 */
    public static final String FOCUS_FAIL = "关注失败，可能已经关注过了";
    /** 取消关注时记录不存在的用户提示 */
    public static final String UNFOCUS_FAIL = "取消关注失败，记录不存在";

    // ===== 实体不存在 =====

    /** 用户不存在的提示 */
    public static final String UNDEFINED_USER = "用户不存在";
    /** 子分类不存在的提示 */
    public static final String UNDEFINED_SUB_CATEGORY = "子分类不存在";
    /** 文章不存在的提示 */
    public static final String UNDEFINED_ARTICLE = "文章不存在";
    /** 分类不存在的提示 */
    public static final String UNDEFINED_CATEGORY = "分类不存在";
    /** 文章不存在无法评论的提示 */
    public static final String UNDEFINED_ARTICLE_COMMENT = "文章不存在，无法评论";
    /** 部分或全部文章不存在的提示 */
    public static final String UNDEFINED_ARTICLES = "部分或全部文章不存在";
    /** 部分或全部用户不存在的提示 */
    public static final String UNDEFINED_USERS = "部分或全部用户不存在";
    /** 部分或全部分类不存在的提示 */
    public static final String UNDEFINED_CATEGORIES = "部分或全部分类不存在";
    /** 部分或全部子分类不存在的提示 */
    public static final String UNDEFINED_SUB_CATEGORIES = "部分或全部子分类不存在";
    /** 部分或全部评论不存在的提示 */
    public static final String UNDEFINED_COMMENTS = "部分或全部评论不存在";
    /** 分类缺失时使用的兜底名称 */
    public static final String UNCATEGORIZED = "未分类";
    /** 排序方式不受支持的提示前缀 */
    public static final String SORT_WAY = "不支持的排序方式: ";

    // ===== 登录/验证码 =====

    /** 用户名或密码错误的提示 */
    public static final String LOGIN = "用户名或密码错误";
    /** 邮箱验证码无效或已过期的提示 */
    public static final String VERIFY_CODE = "邮箱验证码无效或已过期";
    /** 图形验证码错误或已过期的提示 */
    public static final String IMAGE_CAPTCHA_INVALID = "图形验证码错误或已过期";
    /** 用户不存在需要先注册的提示 */
    public static final String UNDEFINED_USER_REGISTER = "用户不存在，请先注册";
    /** 邮箱已被注册的提示 */
    public static final String EMAIL_REGISTER = "邮箱已被注册";
    /** 邮箱未注册的提示 */
    public static final String EMAIL_UNREGISTER = "邮箱未注册，请先注册";
    /** 验证码类型不受支持的提示 */
    public static final String VERIFY_CODE_UNSUPPORT = "不支持的类型，请使用 register、login、reset 或 bind";
    /** 邮箱格式不正确的提示 */
    public static final String EMAIL = "邮箱格式不正确";
    /** 手机号格式不正确的提示 */
    public static final String PHONE = "手机号格式不正确";
    /** 手机号为空的提示 */
    public static final String PHONE_NOT_EMPTY = "手机号不能为空";
    /** 手机号未绑定的提示 */
    public static final String PHONE_UNREGISTER = "手机号未绑定，请先绑定";
    /** 短信验证码类型不受支持的提示 */
    public static final String SMS_VERIFY_CODE_UNSUPPORT = "不支持的类型，请使用 login、reset 或 bind";
    /** 手机号已被其他用户绑定 */
    public static final String PHONE_ALREADY_BOUND = "手机号已被其他用户绑定";
    /** 受保护用户字段只能由管理员修改 */
    public static final String USER_ADMIN_FIELDS_FORBIDDEN = "只有管理员可以直接修改用户角色、密码、邮箱或手机号";
    /** AI 用户的用户名不允许修改 */
    public static final String AI_USERNAME_IMMUTABLE = "AI 用户的用户名不允许修改";
    /** 用户资料更新触发唯一键冲突 */
    public static final String USER_PROFILE_CONFLICT = "用户名、邮箱或手机号已被占用";
    /** 短信验证码无效或已过期的提示 */
    public static final String SMS_VERIFY_CODE = "短信验证码无效或已过期";
    /** 短信通道投递失败的提示 */
    public static final String SMS_SEND_FAILED = "短信发送失败，请稍后再试";
    /** 验证码场景为空的提示 */
    public static final String VERIFY_CODE_TYPE_NOT_EMPTY = "验证码场景不能为空";
    /** 没有可重置密码用户的提示 */
    public static final String PASSWORD_NO_USER = "没有用户可重置";
    /** 默认密码不能为空的提示 */
    public static final String USER_DEFAULT_PASSWORD_NOT_BLANK = "默认密码不能为空";
    /** 密码摘要计算失败的提示 */
    public static final String PASSWORD_HASH_FAILED = "密码摘要计算失败";
    /** 密码摘要格式不符合要求的提示 */
    public static final String PASSWORD_DIGEST_INVALID = "密码必须为64位SHA256摘要";

    // ===== GitHub 登录 =====

    /** GitHub 注册账号禁止密码登录的提示 */
    public static final String OAUTH_BIND_CONFLICT = "该第三方账号已被其他用户绑定";
    /** 解绑后没有可用的登录方式 */
    public static final String OAUTH_UNBIND_LAST_CREDENTIAL = "请先设置密码或绑定邮箱手机号后再解绑";
    /** 第三方邮箱已属于已有本站账号 */
    public static final String OAUTH_EMAIL_CONFLICT = "该邮箱已注册，请先登录已有账号后再绑定第三方账号";
    /** 缓存 GitHub 登录票据失败的日志消息 */
    public static final String GITHUB_LOGIN_TICKET_CACHE_FAILED = "缓存 GitHub 登录票据失败";
    /** GitHub 登录票据为空的提示 */
    public static final String GITHUB_TOKEN_TICKET_EMPTY = "GitHub 登录票据不能为空";
    /** GitHub 登录票据已过期的提示 */
    public static final String GITHUB_TOKEN_TICKET_EXPIRED = "GitHub 登录票据已过期，请重新登录";
    /** 解析 GitHub 登录票据失败的日志消息 */
    public static final String GITHUB_TOKEN_TICKET_PARSE_FAILED = "解析 GitHub 登录票据失败";

    // ===== 文章发布/阅读量 =====

    /** 文章不存在并附带 ID 的日志前缀 */
    public static final String UNDEFINED_ARTICLE_ID = "文章不存在，ID：";
    /** 文章作者不存在并附带 ID 的日志前缀 */
    public static final String UNDEFINED_ARTICLE_AUTHOR_ID = "文章作者不存在，ID：";
    /** 文章子分类不存在并附带 ID 的日志前缀 */
    public static final String UNDEFINED_SUB_CATEGORY_AUTHOR_ID = "文章子分类不存在，ID：";
    /** 子分类的父分类不存在并附带 ID 的日志前缀 */
    public static final String UNDEFINED_CATEGORY_AUTHOR_ID = "文章子分类的父分类不存在，ID：";
    /** 文章未发布无法增加阅读量的提示 */
    public static final String UNPUBLISH_ADD_VIEW = "文章未发布，无法增加阅读量";
    /** 文章未发布无法点赞收藏评论的提示 */
    public static final String ARTICLE_INTERACTION_UNPUBLISHED = "文章未发布，无法点赞、收藏或评论";
    /** 非管理员修改文章发布状态的提示 */
    public static final String ARTICLE_STATUS_ADMIN_ONLY = "发布状态仅管理员可修改";
    /** 增加阅读量失败时文章不存在或更新失败的提示 */
    public static final String ADD_VIEW_ARTICLE = "增加阅读量失败：文章不存在或更新失败";

    // ===== ClickHouse 数仓同步 =====

    /** 数仓同步资源不受支持的日志消息 */
    public static final String WAREHOUSE_UNSUPPORTED_RESOURCE = "不支持的数仓同步资源: %s";
    /** 数仓同步资源规格缺少水位线属性或映射函数的错误消息 */
    public static final String WAREHOUSE_SPEC_INCOMPLETE = "数仓同步资源 %s 的规格缺少水位线属性、水位线取值或行映射函数";
    /** 数仓同步资源的水位线属性在实体上不存在的错误消息 */
    public static final String WAREHOUSE_SPEC_INVALID_PROPERTY = "数仓同步资源 %s 的水位线属性 %s 在实体 %s 上不存在";

    // ===== 缓存清理 =====

    /** 缓存写入失败的日志消息 */
    public static final String CACHE_WRITE_FAILED = "缓存写入失败，key=%s: %s";
    /** 缓存反序列化失败的日志消息 */
    public static final String CACHE_DESERIALIZE_FAILED = "缓存反序列化失败，key=%s: %s";
    /** 缓存读取失败的日志消息 */
    public static final String CACHE_READ_FAILED = "缓存读取失败，key=%s: %s";
    /** L2 缓存清除失败的日志消息 */
    public static final String CACHE_L2_CLEAR_FAILED = "L2缓存清除失败: %s";
    /** 发布本地缓存失效消息失败的日志消息 */
    public static final String CACHE_INVALIDATION_PUBLISH_FAILED = "发布本地缓存失效消息失败，频道=%s: %s";
    /** 订阅本地缓存失效消息失败的日志消息 */
    public static final String CACHE_INVALIDATION_SUBSCRIBE_FAILED = "订阅本地缓存失效消息失败，频道=%s: %s";
    /** 缓存名称不能为空的校验消息 */
    public static final String CACHE_OPTIONS_NAME_NOT_BLANK = "缓存名称不能为空";
    /** 缓存失效频道不能为空的校验消息 */
    public static final String CACHE_OPTIONS_CHANNEL_NOT_BLANK = "缓存失效频道不能为空";
    /** 缓存容量必须大于零的校验消息 */
    public static final String CACHE_OPTIONS_MAXIMUM_SIZE_POSITIVE = "缓存容量必须大于零";
    /** L1 缓存过期时间必须大于零的校验消息 */
    public static final String CACHE_OPTIONS_L1_TTL_POSITIVE = "L1 本地缓存过期时间必须大于零";
    /** L2 缓存过期时间必须大于零的校验消息 */
    public static final String CACHE_OPTIONS_L2_TTL_POSITIVE = "L2 缓存过期时间必须大于零";
    /** 子分类已存在权威参考文本的提示 */
    public static final String REFERENCE_EXIST = "该子分类已存在权威参考文本";
    /** 子分类暂无权威参考文本的提示 */
    public static final String REFERENCE_NOT_EXIST = "该子分类暂无权威参考文本";
    /** PDF 类型必须提供 pdf 链接的校验消息 */
    public static final String PDF_EMPTY = "PDF类型必须提供pdf链接";
    /** link 类型必须提供 link 链接的校验消息 */
    public static final String LINK_EMPTY = "link类型必须提供link链接";
    /** PDF 链接必须以 .pdf 结尾的校验消息 */
    public static final String PDF_TAIL = "PDF链接必须以.pdf结尾";

    // ===== 验证码 =====

    /** 验证码已写入 Redis 的日志前缀 */
    public static final String CODE_SAVE = "验证码已保存到 Redis: ";
    /** 验证码邮件发送成功的日志前缀 */
    public static final String CODE_SUCCESS = "验证码邮件已成功发送到: ";
    /** 验证码验证错误的日志前缀 */
    public static final String CODE_VERIFY_FAIL = "验证码验证错误: ";
    /** 邮箱验证成功的日志前缀 */
    public static final String CODE_VERIFY_SUCCESS = "邮箱验证成功: ";
    /** 验证码验证失败的日志前缀 */
    public static final String CODE_VERIFY_EXCEPTION = "验证码验证失败: ";
    /** 短信验证码发送成功并已写入 Redis 的日志前缀 */
    public static final String SMS_CODE_SUCCESS = "验证码短信已成功发送到: ";
    /** 图形验证码已写入 Redis 的日志前缀 */
    public static final String IMAGE_CAPTCHA_SAVE = "图形验证码已保存到 Redis: ";
    /** 图形验证码已删除的日志前缀 */
    public static final String IMAGE_CAPTCHA_DELETE = "图形验证码已删除: ";
    /** 图形验证码已过期或不存在的日志前缀 */
    public static final String IMAGE_CAPTCHA_EXPIRED = "图形验证码已过期或不存在: ";
    /** 图形验证码校验失败的日志前缀 */
    public static final String IMAGE_CAPTCHA_VERIFY_FAIL = "图形验证码校验失败: ";
    /** 图形验证码校验成功的日志前缀 */
    public static final String IMAGE_CAPTCHA_VERIFY_SUCCESS = "图形验证码校验成功: ";

    // ===== JWT/Token =====

    /** 关注作者统计要求有效的用户 ID */
    public static final String AUTHOR_FOLLOW_USER_ID_INVALID = "用户 ID 必须大于 0";

    /** 解析用户 ID 失败的日志消息 */
    public static final String EXPIRED_USER_FAIL = "解析用户 ID 失败: %s";
    /** JWT 密钥为空的校验消息 */
    public static final String JWT_NOT_NULL = "JWT 密钥不能为 null 或者为空";
    /** JWT 密钥初始化完成的日志消息 */
    public static final String JWT_INIT = "JWT 密钥初始化完成";
    /** Token 验证成功的日志消息 */
    public static final String TOKEN_VERIFY_SUCCESS = "Token验证成功";
    /** Token 已过期的提示 */
    public static final String TOKEN_EXPIRED = "Token已过期";
    /** 无效 Token 的提示 */
    public static final String UNUSED_TOKEN = "无效的Token";
    /** Token 类型错误的提示 */
    public static final String TOKEN_TYPE_INVALID = "Token类型错误，请使用正确的Token";
    /** 刷新令牌无效或已过期的提示 */
    public static final String REFRESH_TOKEN_INVALID = "Refresh Token 无效或已过期";
    /** Token 刷新成功的提示 */
    public static final String REFRESH_TOKEN_SUCCESS = "Token 刷新成功";
    /** 无法获取用户信息时要求登录的提示 */
    public static final String GET_USER_TOKEN_ID = "无法获取用户信息，请确保已登录";
    /** 用户未登录或登录已失效的提示 */
    public static final String USER_NOT_LOGIN = "用户未登录或登录已失效";
    /** 认证身份解析成功的日志消息 */
    public static final String AUTH_IDENTITY_RESOLVED = "认证身份解析成功 - 用户: {}, 会话: {}";
    /** 登录会话不存在的提示 */
    public static final String SESSION_NOT_FOUND = "登录会话不存在，请重新登录";
    /** 会话脚本未返回结果时的异常提示 */
    public static final String REDIS_SCRIPT_NO_RESULT = "Redis 脚本未返回结果";
    /** 用户登录创建会话的日志消息 */
    public static final String LOGIN_SESSION_CREATED = "用户 %d 登录，创建会话 %s";
    /** 管理员强制用户下线的日志消息 */
    public static final String ADMIN_SESSION_CLEAN = "管理员已将用户 %d 下线，共清除 %d 个登录会话";
    /** 清理会话的审计日志消息 */
    public static final String SESSION_CLEAN_LOG = "用户 %s 清理了 %d 个 Session";
    /** 定时任务清理过期会话完成的日志消息 */
    public static final String TOTAL_SESSION_CLEAN = "定时任务：清理完成，扫描 %d 个用户，共清除 %d 个过期 Session";
    /** 任务执行记录投递 MQ 失败时的日志前缀 */
    public static final String TASK_RECORD_PUBLISH_FAILED = "投递任务执行记录失败: ";

    // ===== AOP/权限 =====

    /** 接口日志的请求行格式 */
    public static final String API_LOG_START = "%s %s: %s";
    /** 接口日志的耗时格式 */
    public static final String API_LOG_DURATION = "%s %s 使用了%dms";
    /** 接口方法执行异常的错误消息 */
    public static final String API_EXCEPTION = "API方法执行异常";
    /** 参数解析失败的日志消息 */
    public static final String PARAM_EXPIRED = "参数解析失败";
    /** 格式化参数值失败的日志消息 */
    public static final String FORMAT_PARAM = "格式化参数值失败";
    /** 提取路径参数失败的日志消息 */
    public static final String PATH_PARAM = "提取路径参数失败";
    /** 提取请求体失败的日志消息 */
    public static final String BODY_PARAM = "提取请求体失败";
    /** 事务执行失败已回滚的日志消息 */
    public static final String TRANSACTION_ROLLBACK = "事务执行失败，已回滚";
    /** 未登录时使用默认用户 ID 的日志消息 */
    public static final String UNLOGIN_DEFAULT = "用户未登录，使用默认用户ID: -1";
    /** 用户名缺失时使用的占位名 */
    public static final String UNKNOWN_USERNAME = "unknown";
    /** HTTP 方法缺失时使用的占位值 */
    public static final String UNKNOWN_HTTP_METHOD = "UNKNOWN";
    /** 管理员权限校验直接通过的日志消息 */
    public static final String ADMIN_PASS = "用户具有管理员权限，直接通过";
    /** 资源已对外公开免登录校验通过的日志消息 */
    public static final String PUBLIC_RESOURCE_PASS = "资源已对外公开，跳过登录与权限校验";
    /** 权限不足无法执行操作的提示 */
    public static final String NO_PERMISSION = "权限不足，无法执行此操作";
    /** 获取目标资源 ID 失败的日志前缀 */
    public static final String TARGET_FAIL = "获取目标资源ID失败: ";
    /** 评论 ID 不存在的日志前缀 */
    public static final String COMMENT_ID = "评论ID不存在: ";
    /** 目标资源 ID 为空无法校验所有权的日志消息 */
    public static final String NO_SOURCE = "目标资源ID为空，无法检查所有权";
    /** 批量资源不属于同一用户的校验消息 */
    public static final String MULTIPLE_RESOURCE_OWNERS = "批量资源不属于同一用户";

    // ===== 基础设施 =====

    /** 检查或创建表失败的日志消息 */
    public static final String CREATE_TABLE = "检查/创建表失败";
    /** 日志配置初始化完成的日志消息 */
    public static final String LOG_INIT = "日志配置初始化完成，路径: {}";
    /** 写入日志失败的日志消息 */
    public static final String LOG_WRITE = "写入日志失败: {}";
    /** 异步日志队列已满时丢弃当前日志的告警消息 */
    public static final String LOG_QUEUE_FULL = "异步日志队列已满，丢弃当前日志";

    // ===== RabbitMQ =====

    /** 向消息队列发送 API 日志失败的日志前缀 */
    public static final String RabbitMQ_SEND_FAIL = "向消息队列发送 API 日志出错: ";
    /** 发送到消息队列的日志前缀 */
    public static final String MQ_SEND = "发送到MQ：";
    /** 消息发送成功的日志消息 */
    public static final String MSG_SEND_SUCCESS = "消息发送成功：%s -> %s";
    /** 消息发送失败的日志前缀 */
    public static final String MSG_SEND_FAIL = "消息发送失败：";
    /** 消息发送到交换机成功的日志消息 */
    public static final String EXCHANGE_SEND_SUCCESS = "发送消息到交换机成功：%s -> %s";
    /** 消息发送到交换机失败的日志前缀 */
    public static final String EXCHANGE_SEND_FAIL = "发送消息到交换机失败: ";
    /** 消息转换失败的日志消息 */
    public static final String TRANSFORM_MSG_FAIL = "消息转换失败";
    /** RabbitMQ 消息未确认的日志消息 */
    public static final String RABBITMQ_MESSAGE_UNCONFIRMED = "RabbitMQ 未确认消息";

    /** 作者粉丝游标分页参数不合法的错误提示 */
    public static final String FOLLOWER_CURSOR_PARAM_INVALID = "作者粉丝游标分页参数不合法";

    /** 缺少互动操作者名称时使用的前缀 */
    public static final String NOTIFICATION_USER_PREFIX = "用户";

    /** 通知 outbox 重试投递失败日志前缀 */
    public static final String NOTIFICATION_OUTBOX_RETRY = "通知 outbox 投递失败，等待重试: ";
    /** API 日志异步发送成功的日志消息 */
    public static final String ASYNC_API_LOG_SEND_SUCCESS = "API 日志异步发送成功";
    /** API 日志异步发送失败的日志消息 */
    public static final String ASYNC_API_LOG_SEND_FAILED = "API 日志异步发送失败: %s";

    // ===== 异常 =====

    /** 捕获到业务异常的日志前缀 */
    public static final String BUSINESS_EXCEPTION = "捕获到业务异常: ";
    /** 捕获到系统异常的日志前缀 */
    public static final String SYSTEM_EXCEPTION = "捕获到业系统异常: ";
    /** 未预期异常返回给调用方的兜底消息 */
    public static final String SYSTEM_EXCEPTION_BACK = "Spring服务器错误";
    /** 请求体格式不正确或参数类型不匹配的提示 */
    public static final String REQUEST_BODY_INVALID = "请求体格式不正确或参数类型不匹配";

    // ===== 定时任务 =====

    /** 过期 Token 清理任务开始的日志消息 */
    public static final String TASK_START = "开始执行定时清理过期 Token 任务";
    /** 过期 Token 清理任务完成的日志消息 */
    public static final String TASK_END = "定时清理过期 Token 任务执行完成";
    /** 过期 Token 清理任务异常的错误消息 */
    public static final String TASK_EXCEPTION = "定时清理过期 Token 任务执行异常: ";

    // ===== 内部SQL代理 =====

    /** 只允许只读查询的安全提示 */
    public static final String SQL_PROXY_FORBIDDEN_STATEMENT = "安全限制：只允许执行只读查询（SELECT/WITH/SHOW/DESC/DESCRIBE/EXPLAIN）";
    /** 表名不在白名单的安全提示 */
    public static final String SQL_PROXY_TABLE_NOT_IN_WHITELIST = "安全限制：表 '%s' 不在白名单内";
    /** 必须包含 LIMIT 子句的安全提示 */
    public static final String SQL_PROXY_LIMIT_REQUIRED = "安全限制：SQL查询必须包含LIMIT子句";
    /** LIMIT 超过上限的安全提示 */
    public static final String SQL_PROXY_LIMIT_EXCEEDED = "安全限制：LIMIT超过最大限制100";
    /** 禁止执行多条 SQL 的安全提示 */
    public static final String SQL_PROXY_MULTIPLE_STATEMENTS = "安全限制：禁止执行多条SQL语句";
    /** 获取表结构信息失败的日志消息 */
    public static final String SQL_PROXY_TABLE_SCHEMA_ERROR = "获取表结构信息失败: %s";
    /** 执行 SQL 查询失败的日志消息 */
    public static final String SQL_PROXY_QUERY_ERROR = "执行SQL查询失败: %s";

    // ===== 内部令牌 =====

    /** 内部服务令牌密钥为空的校验消息 */
    public static final String INTERNAL_TOKEN_NOT_NULL = "内部服务令牌密钥不能为 null 或者为空";
    /** 内部服务令牌密钥初始化完成的日志消息 */
    public static final String INTERNAL_TOKEN_INIT = "内部服务令牌密钥初始化完成";
    /** 请求头缺少内部服务令牌的错误消息 */
    public static final String INTERNAL_TOKEN_MISSING = "缺少必需的内部服务令牌请求头";
    /** 内部服务令牌校验成功的日志消息 */
    public static final String INTERNAL_TOKEN_VALIDATE_SUCCESS = "内部服务令牌验证成功";
    /** 内部服务令牌已过期的错误消息 */
    public static final String INTERNAL_TOKEN_EXPIRED = "内部服务令牌已过期";
    /** 内部服务令牌无效的错误消息 */
    public static final String INTERNAL_TOKEN_INVALID = "内部服务令牌无效";
    /** 内部服务令牌校验失败的日志前缀 */
    public static final String INTERNAL_TOKEN_VALIDATION_FAIL = "内部服务令牌验证失败: ";
    /** 内部服务令牌校验成功并附带方法的日志前缀 */
    public static final String INTERNAL_TOKEN_VALIDATE_METHOD = "内部服务令牌验证成功，方法: ";

    // ===== 服务降级 =====

    /** 邮件服务不可用的用户提示 */
    public static final String NESTJS_EMAIL_SERVICE_UNAVAILABLE_MSG = "邮件服务暂时不可用，请稍后再试";
    /** 短信服务不可用的用户提示 */
    public static final String NESTJS_SMS_SERVICE_UNAVAILABLE_MSG = "短信服务暂时不可用，请稍后再试";

    // ===== 数据库初始化 =====

    /** 业务表结构初始化完成的日志消息 */
    public static final String INIT_DATABASE_SUCCESS = "数据库表结构初始化完成";

    // ===== .env =====

    /** .env 文件不存在跳过加载的日志消息 */
    public static final String DOTENV_FILE_NOT_EXIST = "[DotenvLoader] .env文件不存在，跳过加载";
    /** .env 文件加载成功的日志消息 */
    public static final String DOTENV_LOAD_SUCCESS = "[DotenvLoader] 成功加载 {} 个环境变量";
    /** .env 文件加载失败的日志消息 */
    public static final String DOTENV_LOAD_FAIL = "[DotenvLoader] 加载.env文件失败: ";

    // ===== 响应与文档 =====

    /** 400 统一错误响应的描述文案 */
    public static final String BAD_REQUEST_DESCRIPTION = "请求参数校验失败";
    /** 500 统一错误响应的描述文案 */
    public static final String INTERNAL_SERVER_ERROR_DESCRIPTION = "服务器内部错误";
    /** 403 越权响应的描述文案 */
    public static final String FORBIDDEN_DESCRIPTION = "无权限访问该资源";
    /** 网关 block-internal 路由返回的 403 描述，与 apisix.yaml 的 response_example 对齐 */
    public static final String GATEWAY_FORBIDDEN_DESCRIPTION = "内部接口禁止外部访问";
    /** 统一错误响应里响应码字段的文档描述 */
    public static final String SCHEMA_RESPONSE_CODE = "响应码，与 HTTP 状态码一致";
    /** 统一错误响应里响应信息字段的文档描述 */
    public static final String SCHEMA_RESPONSE_MESSAGE = "响应信息";
    /** 统一错误响应里返回数据字段的文档描述 */
    public static final String SCHEMA_RESPONSE_DATA = "返回数据";
    /** 统一错误响应模型整体的文档描述 */
    public static final String SCHEMA_ERROR_RESPONSE = "统一错误响应";
    /** 批量删除文章同步日志的描述模板 */
    public static final String SYNC_ARTICLE_BATCH_DELETE = "%s%d篇文章";

    // ===== 分布式锁消息 =====

    /** 分布式锁获取成功的日志消息 */
    public static final String LOCK_ACQUIRE_SUCCESS = "获取分布式锁成功，key: %s";
    /** 分布式锁获取失败跳过执行的日志消息 */
    public static final String LOCK_ACQUIRE_FAIL = "获取分布式锁失败，跳过本次执行，key: %s";
    /** 分布式锁释放成功的日志消息 */
    public static final String LOCK_RELEASE_SUCCESS = "释放分布式锁成功，key: %s";
    /** 分布式锁释放失败的日志消息 */
    public static final String LOCK_RELEASE_FAIL = "释放分布式锁失败，key: %s";
    /** 等待分布式锁超时时返回的繁忙提示 */
    public static final String LOCK_BUSY = "任务正在执行中，请稍后重试";
    /** 分布式锁心跳续期失败或持有者不一致时的告警日志 */
    public static final String LOCK_RENEW_FAIL = "分布式锁续期失败，key: %s";
    // ===== OAuth 登录 =====

    /** 标记尚未登记的第三方登录平台 */
    public static final String UNSUPPORTED_OAUTH_PROVIDER = "未登记的 OAuth 平台：";
    // ===== 同步事件投递 =====

    /** 同步事件投递失败时记录行号与原因 */
    public static final String SYNC_OUTBOX_RETRY = "同步事件投递重试，记录 ";

    /** 入队或确认更新后输出实际变更行数 */
    public static final String SYNC_OUTBOX_ROWS_CHANGED = "同步事件 Outbox 更新行数：%s";

    /** 分别记录已发送和失败记录的清理行数 */
    public static final String SYNC_OUTBOX_CLEANED = "同步事件 Outbox 清理完成，已发送：%s，失败：%s";

    /** 同步入队失败时记录原事件与目标 */
    public static final String SYNC_OUTBOX_ENQUEUE_FAILED = "同步事件入队失败，事件：%s，资源：%s，目标：%s，原因：%s";

    /** 取消发布文章触发知识图谱删除的操作描述 */
    public static final String UNPUBLISH_GRAPH_SYNC_DESCRIPTION = "取消发布了1篇文章，同步删除知识图谱节点";

    // ===== GraphQL =====

    /** 文档中的实体 ID 无法转换为合法数据库主键时返回 */
    public static final String GRAPHQL_POSITIVE_ID_REQUIRED = "ID 必须为正整数";
    /** 列表查询的页码或每页数量越界时返回 */
    public static final String GRAPHQL_PAGE_INVALID = "页码必须大于零，每页数量必须在 1 到 100 之间";
    /** 记录子图字段路径和执行异常的日志模板 */
    public static final String GRAPHQL_FIELD_EXECUTION_FAILED = "GraphQL 字段执行失败 {}";

    // ===== 业务与基础设施异常 =====

    /** 下游响应解析失败的提示 */
    public static final String REMOTE_RESPONSE_PARSE_FAILED = "下游返回结果解析失败";
    /** FastAPI 用户配置读取失败的提示 */
    public static final String AI_USER_CONFIG_FETCH_FAILED = "无法读取 AI 用户配置";
    /** 转换同步事件消息时缺少源事件的提示 */
    public static final String SYNC_EVENT_REQUIRED = "同步事件不能为空";
    /** 浏览事件配置的合并窗口校验 */
    public static final String SYNC_OUTBOX_PERIOD_INVALID = "浏览事件合并窗口必须为正数";
    /** 创建 AI 用户时用户名为空的提示 */
    public static final String AI_USERNAME_REQUIRED = "AI 用户名不能为空";
    /** AI 评论使用无效作者的提示 */
    public static final String AI_COMMENT_AUTHOR_INVALID = "AI 评论作者无效";
    /** 同一作者重复评论的提示 */
    public static final String AI_COMMENT_DUPLICATE = "同一作者只能提交一条 AI 评论";
    /** 同步事件无法匹配到已注册下游时使用 */
    public static final String SYNC_TARGET_UNKNOWN = "未知同步目标";
    /** 关闭后再次向日志写入器提交数据时记录 */
    public static final String LOG_WRITER_CLOSED = "日志写入器已关闭";
    /** 日志目录创建失败时附加实际路径的前缀 */
    public static final String LOG_DIRECTORY_CREATE_FAILED_PREFIX = "无法创建日志目录 ";

    // ===== gRPC =====

    /** 注册项与契约不一致时的多余项前缀 */
    public static final String GRPC_RPC_CONTRACT_MISMATCH_EXTRA = " 多余=";
    /** 注册项与契约不一致时的缺失项前缀 */
    public static final String GRPC_RPC_CONTRACT_MISMATCH_PREFIX = "gRPC RPC 适配注册与 proto 契约不一致，缺失=";
    /** RPC 注册冲突的日志前缀 */
    public static final String GRPC_RPC_REGISTRATION_DUPLICATE_PREFIX = "重复的 gRPC RPC 适配注册: ";
    /** 动态消息反序列化失败的提示 */
    public static final String GRPC_DYNAMIC_MESSAGE_INVALID = "DynamicMessage 解析失败";
    /** 描述符依赖解析失败的前缀 */
    public static final String GRPC_DESCRIPTOR_DEPENDENCY_FAILED_PREFIX = "描述符集存在缺失依赖或循环依赖: ";
    /** 描述符无法定位 RPC 路径的前缀 */
    public static final String GRPC_RPC_PATH_NOT_FOUND_PREFIX = "描述符集中不存在 RPC: ";
    /** 描述符构建异常的前缀 */
    public static final String GRPC_DESCRIPTOR_LOAD_FAILED_PREFIX = "构建 gRPC 描述符失败: ";
    /** 启动时未找到已打包描述符的异常前缀 */
    public static final String GRPC_DESCRIPTOR_MISSING_PREFIX = "缺少 gRPC 描述符资源 ";
    /** 读取描述符资源流失败时使用 */
    public static final String GRPC_DESCRIPTOR_READ_FAILED = "读取 gRPC 描述符失败";
    /** 消息转换找不到字段类型适配器时使用 */
    public static final String GRPC_FIELD_TYPE_UNSUPPORTED_PREFIX = "不支持的字段类型: ";
    /** 输入名称或编号无法匹配枚举值时使用 */
    public static final String GRPC_ENUM_VALUE_UNKNOWN_PREFIX = "未知枚举值: ";
    /** 目标地址缺少合法主机或端口时使用 */
    public static final String GRPC_TARGET_INVALID_PREFIX = "非法 gRPC target: ";
    /** 从多个别名均无法取得必填值时使用 */
    public static final String GRPC_REQUIRED_PARAMETER_MISSING_PREFIX = "缺少必填参数: ";
    /** 必填标识未解析成正整数时使用 */
    public static final String GRPC_ID_PARAMETER_INVALID_PREFIX = "参数必须为正整数 ID: ";
    /** 整数参数超出目标类型取值范围时使用 */
    public static final String GRPC_PARAMETER_OUT_OF_RANGE_PREFIX = "参数超出整数范围: ";
    /** 日期时间参数无法转换成服务层类型时使用 */
    public static final String GRPC_DATETIME_INVALID_PREFIX = "日期时间格式不正确: ";
    /** 日期参数反序列化失败时使用 */
    public static final String GRPC_DATE_INVALID_PREFIX = "日期格式不正确: ";
    /** 数值参数无法转换时使用 */
    public static final String GRPC_NUMBER_INVALID_PREFIX = "参数数值格式不正确: ";
}
