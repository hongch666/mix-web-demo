package com.hcsy.spring.common.constants;

/**
 * 配置默认值类 — AI用户ID/名称/头像、锁过期时间等
 */
public class Defaults {

    /**
     * 聚合默认文案、AI用户配置、缓存 TTL 与分布式锁过期时间等默认值常量
     */
    private Defaults() {
    }

    // ===== 默认值 =====

    /** 文章信息缺失时使用的兜底名称 */
    public static final String DEFAULT_ARTICLE = "未知文章";
    /** 用户信息缺失时使用的兜底名称 */
    public static final String DEFAULT_USER = "未知用户";
    /** AI 用户信息缺失时使用的兜底名称 */
    public static final String DEFAULT_AI = "未知AI";
    /** 服务连通性测试返回的固定消息 */
    public static final String TEST = "Hello,I am Spring!";

    // ===== AI 用户配置 =====

    /** Claude 评论作者的固定用户 ID */
    public static final long CLAUDE_ID = 1001L;
    /** Claude 评论作者的名称 */
    public static final String CLAUDE_NAME = "Claude";
    /** Claude 评论作者的邮箱 */
    public static final String CLAUDE_EMAIL = "claude@example.com";
    /** Claude 评论作者的头像地址 */
    public static final String CLAUDE_IMG = "https://mix-web-demo.oss-cn-guangzhou.aliyuncs.com/pic/claude.png";
    /** Gemini 评论作者的固定用户 ID */
    public static final long GEMINI_ID = 1002L;
    /** Gemini 评论作者的名称 */
    public static final String GEMINI_NAME = "Gemini";
    /** Gemini 评论作者的邮箱 */
    public static final String GEMINI_EMAIL = "gemini@example.com";
    /** Gemini 评论作者的头像地址 */
    public static final String GEMINI_IMG = "https://mix-web-demo.oss-cn-guangzhou.aliyuncs.com/pic/gemini.jpeg";
    /** GPT 评论作者的固定用户 ID */
    public static final long GPT_ID = 1003L;
    /** GPT 评论作者的名称 */
    public static final String GPT_NAME = "GPT";
    /** GPT 评论作者的邮箱 */
    public static final String GPT_EMAIL = "gpt@example.com";
    /** GPT 评论作者的头像地址 */
    public static final String GPT_IMG = "https://mix-web-demo.oss-cn-guangzhou.aliyuncs.com/pic/gpt.png";
    /** DeepSeek 评论作者的固定用户 ID */
    public static final long DEEPSEEK_ID = 1004L;
    /** DeepSeek 评论作者的名称 */
    public static final String DEEPSEEK_NAME = "DeepSeek";
    /** DeepSeek 评论作者的邮箱 */
    public static final String DEEPSEEK_EMAIL = "deepseek@example.com";
    /** DeepSeek 评论作者的头像地址 */
    public static final String DEEPSEEK_IMG = "https://mix-web-demo.oss-cn-guangzhou.aliyuncs.com/pic/deepseek.png";
    /** GLM 评论作者的固定用户 ID */
    public static final long GLM_ID = 1005L;
    /** GLM 评论作者的名称 */
    public static final String GLM_NAME = "GLM";
    /** GLM 评论作者的邮箱 */
    public static final String GLM_EMAIL = "glm@example.com";
    /** GLM 评论作者的头像地址 */
    public static final String GLM_IMG = "https://mix-web-demo.oss-cn-guangzhou.aliyuncs.com/pic/glm.png";
    /** Qwen 评论作者的固定用户 ID */
    public static final long QWEN_ID = 1006L;
    /** Qwen 评论作者的名称 */
    public static final String QWEN_NAME = "Qwen";
    /** Qwen 评论作者的邮箱 */
    public static final String QWEN_EMAIL = "qwen@example.com";
    /** Qwen 评论作者的头像地址 */
    public static final String QWEN_IMG = "https://mix-web-demo.oss-cn-guangzhou.aliyuncs.com/pic/qwen.png";
    /** 日志与响应中隐藏密码时使用的掩码 */
    public static final String HIDE_PASSWORD = "******";

    // ===== 密码规则 =====

    /** 前端提交的 SHA256 摘要格式，64 位十六进制字符串 */
    public static final String SHA256_PATTERN = "^[a-fA-F0-9]{64}$";

    // ===== 认证协议 =====

    /** Authorization 与内部令牌请求头里令牌值的前缀 */
    public static final String BEARER_PREFIX = "Bearer ";
    /** 登录与刷新响应中返回的令牌类型 */
    public static final String TOKEN_TYPE_BEARER = "Bearer";
    /** 长连接从 query 读取令牌时使用的参数名 */
    public static final String QUERY_PARAM_TOKEN = "token";

    // ===== 指标状态 =====

    /** 指标与响应中成功状态字面量 */
    public static final String METRIC_STATUS_SUCCESS = "success";
    /** 指标中失败状态字面量 */
    public static final String METRIC_STATUS_FAILURE = "failure";

    // ===== 邮件验证码 TTL（秒） =====

    /** 邮箱验证码在 Redis 中的有效期秒数 */
    public static final long EMAIL_CODE_TTL_SECONDS = 10 * 60L;
    /** 传给 NestJS 邮件服务的验证码有效期分钟数，需与 EMAIL_CODE_TTL_SECONDS 保持一致 */
    public static final int EMAIL_CODE_TTL_MINUTES = 10;
    /** 邮箱已验证标记的保留秒数 */
    public static final long EMAIL_VERIFIED_TTL_SECONDS = 24 * 60 * 60L;

    // ===== 手机验证码 =====

    /** 手机验证码在 Redis 中的有效期秒数，需与短信模板文案及 NestJS 侧 valid_time 保持一致 */
    public static final long SMS_CODE_TTL_SECONDS = 5 * 60L;
    /** 手机号格式，需与 NestJS 侧 PHONE_PATTERN 保持一致 */
    public static final String PHONE_PATTERN = "^1[3-9]\\d{9}$";
    /** 手机号自动注册时生成的用户名前缀，后接完整手机号保证唯一 */
    public static final String PHONE_USER_NAME_PREFIX = "phone_";

    // ===== 缓存失效通知 =====

    /** 本地缓存失效频道发布的通知消息内容 */
    public static final String CACHE_INVALIDATION_MESSAGE = "evict";

    // ===== 服务与任务名 =====

    /** 本服务在 Nacos 与内部令牌中的服务名 */
    public static final String SPRING_SERVICE_NAME = "spring";
    /** 过期 Token 清理任务的任务名，用于指标与 tracer */
    public static final String TOKEN_CLEANUP_TASK_NAME = "token-cleanup";
    /** 任务执行记录的触发方式：定时调度 */
    public static final String TASK_TRIGGER_SCHEDULED = "scheduled";
    /** 任务执行记录的触发方式：手动触发 */
    public static final String TASK_TRIGGER_MANUAL = "manual";
    /** 任务执行记录中失败原因字段的最大字符数 */
    public static final int TASK_RECORD_ERROR_MAX_LENGTH = 512;

    // ===== 启动 =====

    /** 服务启动成功的日志消息 */
    public static final String INIT_MSG = "Spring Boot应用已启动";
    /** 运行模式的日志消息模板 */
    public static final String INIT_MODE = "运行模式: %s";
    /** 服务地址的日志消息模板 */
    public static final String INIT_ADDR = "服务地址: http://%s:%s/";
    /** Swagger 文档地址的日志消息模板 */
    public static final String INIT_SWAGGER_ADDR = "Swagger文档地址: http://%s:%s/swagger-ui/index.html";

    // ===== Swagger =====

    /** 文档标题 */
    public static final String SWAGGER_TITLE = "Spring部分的Swagger文档";
    /** 接口版本号 */
    public static final String SWAGGER_VERSION = "1.0.0";
    /** 文档描述：服务定位、统一响应、命名与认证约定，展示在 Apifox 项目文档页顶部 */
    public static final String SWAGGER_DESC = """
        **服务职责**：用户与登录认证、文章与分类、评论、点赞、收藏、关注，以及供 FastAPI Agent 调用的 SQL 工具和定时任务手动触发入口；对外统一经 APISIX 网关（8080）访问。

        **统一响应**：所有接口返回 `{"code": 200, "msg": "...", "data": ...}`，code 与 HTTP 状态码一致；无返回数据的接口 data 为 null。

        **字段命名**：请求参数、响应字段与示例统一 snake_case，与网关及下游服务的约定保持一致。

        **认证方式**：需登录的接口由网关透传的用户身份校验，未登录或令牌失效返回 401；服务间调用使用 X-Internal-Token 请求头。

        **文档来源**：springdoc 从控制器注解生成（OpenAPI 3.1），docs/openapi.json 与 openapi.yaml 为离线产物。
        """;
    /** 文档中服务地址的固定前缀 */
    public static final String SWAGGER_URL_PREFIX = "http://localhost:";

    // ===== 分布式锁配置 =====

    /** 过期 Token 清理任务的分布式锁过期秒数 */
    public static final long LOCK_TASK_TOKEN_CLEANUP_EXPIRE = 3600L;
    /** 通知 outbox 投递任务的分布式锁过期秒数 */
    public static final long LOCK_TASK_NOTIFICATION_OUTBOX_EXPIRE = 300L;
    /** 等待分布式锁释放时的重试间隔（毫秒） */
    public static final long LOCK_WAIT_INTERVAL_MS = 100L;
    /** 刷新令牌换发锁的过期秒数 */
    public static final long LOCK_TOKEN_REFRESH_EXPIRE = 10L;

    // ===== 用户角色 =====

    /** AI 用户的角色标识 */
    public static final String AI_ROLE = "ai";
    /** 普通用户的角色标识 */
    public static final String USER_ROLE = "user";

    // ===== GitHub OAuth 票据过期时间（秒） =====

    /** GitHub 登录票据的缓存有效期秒数 */
    public static final long GITHUB_TOKEN_TICKET_TTL_SECONDS = 60L;

    // ===== 多级缓存 TTL（秒） =====

    // 所有缓存统一：L1 为本地 Caffeine，L2 为 Redis
    // L1 应短于 L2，以缩小跨实例失效广播漏收时的脏数据窗口
    public static final long CACHE_L1_TTL_SECONDS = 5 * 60L;
    /** Redis 二级缓存存活秒数，需长于 L1 */
    public static final long CACHE_L2_TTL_SECONDS = 24 * 60 * 60L;

    // ===== Neo4j 同步 =====

    /**
     * Neo4j 同步单次抓取上限，点赞/收藏等表数据量可达百万级
     * 全量同步仅取最近若干条，避免一次性加载全部导致耗时过长
     */
    public static final int NEO4J_SYNC_LIMIT = 10_000;

    // ===== 实时通知 outbox =====

    /** 通知 Outbox 投递任务的任务名，用于指标与 tracer */
    public static final String NOTIFICATION_OUTBOX_TASK_NAME = "notification-outbox";
    /** 通知 outbox 扫描间隔（毫秒） */
    public static final long NOTIFICATION_OUTBOX_POLL_INTERVAL_MS = 5_000L;
    // ===== 同步事件投递 =====

    /** 同步事件投递任务名称 */
    public static final String SYNC_OUTBOX_TASK_NAME = "sync-outbox";

    /** 同步事件扫描周期 */
    public static final long SYNC_OUTBOX_POLL_INTERVAL_MS = 5_000L;

    /** 同步事件任务锁有效秒数 */
    public static final long LOCK_TASK_SYNC_OUTBOX_EXPIRE = 300L;
}
