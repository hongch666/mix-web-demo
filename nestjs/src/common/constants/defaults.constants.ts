/**
 * 配置默认值常量 — 数字、URL、超时等非消息型默认值
 */
export class Defaults {
  // ===== OSS =====

  /** OSS 上传使用的 HTTP 方法 */
  static readonly OSS_HTTP_PUT_METHOD = "PUT";
  /** OSS 上传文件的默认 Content-Type */
  static readonly OSS_DEFAULT_CONTENT_TYPE = "application/octet-stream";
  /** OSS 批量删除时允许同时进行的最大请求数 */
  static readonly OSS_DELETE_CONCURRENCY = 4;

  // ===== Redis 分布式锁过期时间 =====

  /** API 日志清理任务的分布式锁过期秒数 */
  static readonly LOCK_TASK_API_LOG_CLEANUP_EXPIRE = 3600;

  /** OSS 对象清理任务的分布式锁过期秒数 */
  static readonly LOCK_TASK_OSS_CLEANUP_EXPIRE = 1800;

  /** 手动触发任务等待分布式锁释放的重试间隔（毫秒） */
  static readonly LOCK_TASK_WAIT_INTERVAL_MS = 100;

  /** 手动触发任务等待分布式锁的最大时长（毫秒），超时返回任务忙碌异常 */
  static readonly LOCK_TASK_WAIT_MAX_MS = 3000;

  /** acquireLock 未显式传入 maxWaitMs 时的默认最大等待毫秒数，保证任何等待都有上限 */
  static readonly LOCK_DEFAULT_MAX_WAIT_MS = 10000;

  /** OSS 对象清理宽限期（毫秒）：创建未满 1h 的对象不清理，给业务建立引用的时间 */
  static readonly OSS_CLEANUP_GRACE_MS = 60 * 60 * 1000;

  /** OSS 对象清理阶段逐 key 删除的有界并发度 */
  static readonly OSS_CLEANUP_DELETE_CONCURRENCY = 4;

  /** OSS 对象清理单次列取每批数量 */
  static readonly OSS_LIST_PAGE_SIZE = 1000;

  /** multipart 单文件体积上限默认值（MB），可由配置 files.max_size 覆盖 */
  static readonly MAX_UPLOAD_SIZE_MB = 5;

  // ===== 手机验证码 =====

  /** 手机号格式，需与 Spring 侧 PHONE_PATTERN 保持一致 */
  static readonly PHONE_PATTERN = /^1[3-9]\d{9}$/;

  /** 短信认证模板中验证码变量的占位符，传该值表示由平台按 CodeType 生成验证码 */
  static readonly SMS_CODE_PLACEHOLDER = "##code##";

  /** OSS 清理允许操作的 key 前缀白名单，避免误删配置或其它业务对象 */
  static readonly OSS_CLEANUP_KEY_PREFIXES = [
    "pic/",
    "pdf/",
    "excel/",
    "articles/",
  ] as const;

  // ===== 链路追踪 =====

  /** 手动创建 span 时使用的 tracer 名称：定时任务等无请求入口的场景 */
  static readonly OTEL_TRACER_NAME = "nestjs";

  // ===== 日志保留期限 =====

  /** 日志保留月数：API 日志与文章日志超过该期限后由定时任务分批清理，数仓按同一保留期清理已过期日志 */
  static readonly LOG_RETENTION_MONTHS = 3;

  // ===== RabbitMQ 队列 =====

  /** API 日志生产者与消费者共用的队列名 */
  static readonly RABBITMQ_API_LOG_QUEUE = "api-log-queue";

  /** 文章日志生产者与消费者共用的队列名 */
  static readonly RABBITMQ_ARTICLE_LOG_QUEUE = "article-log-queue";

  /** 任务执行记录生产者与消费者共用的队列名 */
  static readonly RABBITMQ_TASK_RUN_RECORD_QUEUE = "task-record-queue";

  // ===== 任务执行记录 =====

  /** 任务执行记录中的 NestJS 服务名 */
  static readonly TASK_SERVICE_NAME = "nestjs";
  /** API 日志清理任务名 */
  static readonly TASK_NAME_API_LOG_CLEANUP = "api-log-cleanup";
  /** OSS 对象清理任务名 */
  static readonly TASK_NAME_OSS_CLEANUP = "oss-cleanup";
  /** 任务触发方式：定时调度 */
  static readonly TASK_TRIGGER_SCHEDULED = "scheduled";
  /** 任务触发方式：手动触发 */
  static readonly TASK_TRIGGER_MANUAL = "manual";
  /** 任务执行结果：成功 */
  static readonly TASK_STATUS_SUCCESS = "success";
  /** 任务执行结果：失败 */
  static readonly TASK_STATUS_FAILURE = "failure";

  /** 停机等待手动后台任务与解锁完成的最大毫秒数，超时后继续容器关闭 */
  static readonly TASK_SHUTDOWN_DRAIN_TIMEOUT_MS = 10000;

  // ===== RabbitMQ 日志攒批配置 =====

  /** 批量大小：达到此数量立即 flush */
  static readonly LOG_BATCH_SIZE = 100;
  /** flush 间隔（毫秒）：超过此时间未 flush 则自动触发 */
  static readonly LOG_BATCH_FLUSH_INTERVAL_MS = 1000;
  /** 缓冲区最大容量：超过后强制 flush 防止 OOM */
  static readonly LOG_BATCH_MAX_BUFFER_SIZE = 5000;

  /** 文件日志异步队列允许排队的最大任务数，超出后跳过文件写入只保留控制台输出以限制内存增长 */
  static readonly LOG_PENDING_LIMIT = 10000;

  /** 停机排空文件日志队列的最大轮数，队列引用不再变化即视为排空，防止持续写入造成死循环 */
  static readonly LOG_DRAIN_MAX_ROUNDS = 10;
  /** 日志清理单批删除上限：分批执行 deleteMany，避免一次性删除整月数据造成数据库压力尖峰 */
  static readonly LOG_CLEANUP_BATCH_SIZE = 5000;

  // ===== 日志删除墓碑 =====

  /** 删除墓碑的保留秒数（90 天）：数仓同步后墓碑即可回收，超出该窗口仍未被同步的删除会由数仓保留期清理兜底 */
  static readonly LOG_DELETION_TTL_SECONDS = 7776000;

  /** 删除墓碑单页返回上限：供数仓按游标拉取，与日志同步接口的单页上限保持一致 */
  static readonly LOG_DELETION_SYNC_MAX_LIMIT = 5000;

  // ===== 远程调用服务名 =====

  /** Nacos 中 Spring 服务的注册名 */
  static readonly SPRING_SERVICE_NAME = "spring";

  /** Nacos 中 FastAPI 服务的注册名 */
  static readonly FASTAPI_SERVICE_NAME = "fastapi";

  // ===== 远程调用连接池 =====

  /** 内网服务调用的最大并发连接数 */
  static readonly REMOTE_CALL_MAX_SOCKETS = 50;

  /** GitHub 外部接口单次请求超时时间（毫秒），跨境链路实测在 5 到 10 秒之间浮动 */
  static readonly GITHUB_HTTP_TIMEOUT_MS = 15000;

  /** GitHub 幂等 GET 接口的最大尝试次数，超时或 5xx 时整轮重试一次，一次性授权码交换不适用 */
  static readonly GITHUB_API_ATTEMPTS = 2;

  // ===== OAuth 登录 =====

  /** OAuth state 在 Redis 中的有效期（秒），覆盖用户完成第三方授权的最长耗时 */
  static readonly OAUTH_STATE_TTL_SECONDS = 600;

  // ===== 多级缓存 =====

  /** 多级缓存在 Redis 中的 key 统一前缀，隔离业务 key 与锁、OAuth 状态等其它 Redis 用法 */
  static readonly CACHE_KEY_PREFIX = "cache:";

  /** L1 本地缓存有效期（秒，5 分钟），跨实例的本地值最多滞后该时长，与 Spring/FastAPI 侧 L1 TTL 对齐 */
  static readonly CACHE_LOCAL_TTL_SECONDS = 300;

  /** L2 Redis 缓存有效期（秒），需与 FastAPI 侧 L2_CACHE_TTL 对齐 */
  static readonly CACHE_REDIS_TTL_SECONDS = 86400;

  /** L1 本地缓存最大条目数，超出后淘汰最早写入的条目 */
  static readonly CACHE_LOCAL_MAX_ENTRIES = 1000;

  /** 文章日志名称映射的 L1 本地缓存有效期（秒），只用于单实例内合并并发翻页，不追求跨实例实时 */
  static readonly ARTICLE_LOG_MAPPING_LOCAL_TTL_SECONDS = 10;

  /** 文章日志名称映射的 L2 Redis 缓存有效期（秒），5 分钟内复用一次远程批量查询结果 */
  static readonly ARTICLE_LOG_MAPPING_REDIS_TTL_SECONDS = 300;

  // ===== 微信小程序扫码 =====

  /** 微信接口请求的超时时间 */
  static readonly WECHAT_HTTP_TIMEOUT_MS = 10000;
  /** 网页扫码会话的默认有效期 */
  static readonly WECHAT_QRCODE_TICKET_TTL_SECONDS = 300;
  /** 小程序确认令牌的默认有效期 */
  static readonly WECHAT_CONFIRM_TOKEN_TTL_SECONDS = 120;

  // ===== 数据库结构初始化 =====

  /** MySQL 重复索引或外键的驱动 errno 列表，并发建表冲突命中时忽略继续 */
  static readonly MYSQL_DUPLICATE_DDL_ERRNOS = [
    1061, 1022, 1826,
  ] as readonly number[];

  /** MySQL 重复索引或约束的驱动 code 标识列表，命中时忽略而不是按错误文案判断 */
  static readonly MYSQL_DUPLICATE_DDL_CODES = [
    "ER_DUP_KEYNAME",
    "ER_DUP_KEY",
    "ER_FK_DUPLICATE_KEY",
    "ER_DUP_CONSTRAINT",
  ] as readonly string[];

  /** MongoDB 集合或索引已存在的错误码列表（48 NamespaceExists、85/86 索引冲突） */
  static readonly MONGO_DUPLICATE_DDL_CODES = [48, 85, 86] as readonly number[];
  /** 微信全局凭证缓存的提前刷新时间 */
  static readonly WECHAT_ACCESS_TOKEN_SAFETY_SECONDS = 300;
}
