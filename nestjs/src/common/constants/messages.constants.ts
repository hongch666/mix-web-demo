/**
 * 消息常量类
 */
export class Messages {
  // ===== 内部令牌 =====

  /** 构造内部令牌服务名不匹配的错误消息 */
  static readonly INTERNAL_TOKEN_SERVICE_NAME_MISMATCH = (
    requiredServiceName: string,
    actualServiceName: string,
  ): string =>
    `${this.SERVICE_NAME_MISMATCH}. 期望: ${requiredServiceName}, 获得: ${actualServiceName}`;

  /** 构造内部令牌校验成功的日志消息 */
  static readonly INTERNAL_TOKEN_VERIFICATION_SUCCESS = (
    userId: number,
    serviceName: string,
  ): string => `内部令牌验证成功 - 用户ID: ${userId}, 服务: ${serviceName}`;

  /** 构造内部令牌校验失败的错误消息 */
  static readonly INTERNAL_TOKEN_VERIFICATION_FAILED = (
    message: string,
  ): string => `令牌验证失败: ${message}`;

  // ===== GitHub 登录失败日志 =====

  /** 构造 GitHub 登录流程失败日志，附带失败环节、原始错误消息与底层网络错误码 */
  static readonly GITHUB_LOGIN_PROCESS_FAILED = (detail: string): string =>
    `GitHub 登录处理失败: ${detail}`;

  /** 构造 GitHub 访问令牌交换失败的提示，附带 SDK 抛出的原始错误摘要 */
  static readonly GITHUB_ACCESS_TOKEN_FAILED_WITH_CAUSE = (
    detail: string,
  ): string => `GitHub 访问令牌交换失败: ${detail}`;

  /** 构造 GitHub 用户资料请求失败的提示，附带 SDK 抛出的原始错误摘要 */
  static readonly GITHUB_USER_PROFILE_FAILED_WITH_CAUSE = (
    detail: string,
  ): string => `GitHub 用户资料请求失败: ${detail}`;

  // ===== 微信扫码日志 =====

  /** 构造微信扫码 Redis 命令失败的日志消息，附带操作名、客户端状态与原始错误 */
  static readonly WECHAT_REDIS_COMMAND_FAILED = (
    label: string,
    status: string,
    message: string,
  ): string =>
    `微信扫码 Redis 命令失败 - 操作: ${label}, 状态: ${status}, 原因: ${message}`;

  /** 构造微信扫码 Redis 连接不可用的日志消息，用于区分命令报错与连接未就绪 */
  static readonly WECHAT_REDIS_CLIENT_UNAVAILABLE = (
    label: string,
    status: string,
  ): string => `微信扫码 Redis 连接不可用 - 操作: ${label}, 状态: ${status}`;

  // ===== 启动信息 =====

  /** 构造运行模式的启动提示 */
  static readonly STARTUP_SERVER_MODE = (mode: string): string =>
    `运行模式: ${mode}`;

  /** 构造服务监听地址的启动提示 */
  static readonly STARTUP_SERVICE_ADDRESS = (
    ip: string,
    port: number,
  ): string => `服务地址: http://${ip}:${port}`;

  /** 构造 Swagger 文档地址的启动提示 */
  static readonly STARTUP_SWAGGER_ADDRESS = (
    ip: string,
    port: number,
  ): string => `Swagger文档地址: http://${ip}:${port}/api-docs`;

  // ===== 数据表初始化 =====

  /** 构造补建缺失数据表的日志消息 */
  static readonly DATABASE_TABLE_CREATED = (tableName: string): string =>
    `已创建缺失的数据表: ${tableName}`;

  /** 构造数据表结构引导失败的错误消息 */
  static readonly DATABASE_TABLE_BOOTSTRAP_FAILED = (message: string): string =>
    `数据表结构初始化失败: ${message}`;

  /** 构造创建缺失 MongoDB 集合与索引的日志消息 */
  static readonly MONGO_COLLECTION_CREATED = (collectionName: string): string =>
    `已创建缺失的 MongoDB 集合: ${collectionName}`;

  /** 构造 MongoDB 集合结构引导失败的错误消息 */
  static readonly MONGO_COLLECTION_BOOTSTRAP_FAILED = (
    message: string,
  ): string => `MongoDB 集合结构初始化失败: ${message}`;

  // ===== 文章日志消息 =====

  /** 构造处理文章日志失败的错误消息 */
  static readonly ARTICLE_LOG_PROCESS_FAILED = (message: string): string =>
    `处理 ArticleLog 消息失败: ${message}`;

  /** 构造文章日志缺少 action 字段的错误消息 */
  static readonly ARTICLE_LOG_MISSING_ACTION = (message: string): string =>
    `ArticleLog 消息缺少 action 字段: ${message}`;

  /** 构造文章日志缺少 content 字段的错误消息 */
  static readonly ARTICLE_LOG_MISSING_CONTENT = (message: string): string =>
    `ArticleLog 消息缺少 content 字段: ${message}`;

  /** 构造文章日志 action 取值非法的错误消息 */
  static readonly ARTICLE_LOG_INVALID_ACTION_DETAIL = (
    action: string,
  ): string => `ArticleLog 消息包含无效的 action 值: ${action}`;

  // ===== API 日志消息 =====

  /** 构造处理 API 日志失败的错误消息 */
  static readonly API_LOG_PROCESS_FAILED = (message: string): string =>
    `处理 ApiLog 消息失败: ${message}`;

  // ===== 异常与请求日志 =====

  /** 构造全局异常日志的结构化消息 */
  static readonly EXCEPTION_LOG = (
    method: string,
    url: string,
    errorIdentifier: string,
    message: string,
    stack: string | undefined,
  ): string =>
    `[${method}] ${url} - [${errorIdentifier}] ${message} - ${stack}`;

  /** 构造接口请求日志的结构化消息 */
  static readonly API_LOG_REQUEST = (
    userId: number,
    username: string,
    sessionId: string,
    method: string,
    url: string,
    message: string,
  ): string =>
    `用户${userId}:${username} [${sessionId}] ${method} ${url}: ${message}`;

  /** 构造接口响应耗时的日志消息 */
  static readonly API_LOG_RESPONSE_TIME = (
    method: string,
    url: string,
    responseTime: number,
  ): string => `${method} ${url} 使用了${responseTime}ms`;

  /** 构造 API 日志入队失败的错误消息 */
  static readonly API_LOG_QUEUE_SEND_FAILED = (message: string): string =>
    `发送 API 日志到队列失败: ${message}`;

  /** 构造 API 日志入队成功的日志消息 */
  static readonly API_LOG_QUEUE_SENT = (message: string): string =>
    `API 日志已发送到队列: ${message}`;

  /** 构造 API 日志队列处理异常的错误消息 */
  static readonly API_LOG_QUEUE_ERROR = (message: string): string =>
    `向消息队列发送 API 日志出错: ${message}`;

  // ===== 业务与运维提示 =====

  /** 构造按文章 ID 查不到文章的消息 */
  static readonly ARTICLE_NOT_FOUND_BY_ID = (id: number): string =>
    `文章 ID ${id} 未找到`;

  /** 构造 OSS 上传失败的错误消息 */
  static readonly OSS_UPLOAD_ERROR_MESSAGE = (message: string): string =>
    `上传阿里云OSS错误: ${message}`;

  /** 构造 API 日志清理完成的日志消息 */
  static readonly API_LOG_CLEANUP_COMPLETED = (deletedCount: number): string =>
    `API 日志清理完成，删除了 ${deletedCount} 条超过3个月的日志`;

  /** 构造 API 日志清理失败的错误消息 */
  static readonly API_LOG_CLEANUP_FAILED = (errorMessage: string): string =>
    `清理 API 日志失败: ${errorMessage}`;

  /** 构造本机 IP 转换结果的日志消息 */
  static readonly LOCAL_IP_CONVERTED = (registrationIp: string): string =>
    `本地 IP 已转换为: ${registrationIp}`;

  // ===== 远程调用与降级 =====

  /** 构造没有可用服务实例的错误消息 */
  static readonly SERVICE_NO_AVAILABLE_INSTANCE = (
    serviceName: string,
  ): string => `服务 ${serviceName} 无可用实例`;

  /** 构造下游业务错误的详情消息 */
  static readonly SERVICE_BUSINESS_ERROR_DETAIL = (
    serviceName: string,
    code: string,
    msg: string,
  ): string => `服务 ${serviceName} 返回业务错误: code=${code}, msg=${msg}`;

  /** 构造带下游错误信息的调用失败消息 */
  static readonly SERVICE_CALL_FAILED_WITH_MSG = (
    serviceName: string,
    errorMsg: string,
  ): string => `调用 ${serviceName} 失败: ${errorMsg}`;

  /** 构造熔断器触发的降级消息 */
  static readonly SERVICE_CIRCUIT_BREAKER_TRIGGERED = (
    serviceName: string,
  ): string => `调用 ${serviceName} 已触发熔断，直接返回降级结果`;

  /** 构造服务降级返回给调用方的消息 */
  static readonly SERVICE_DEGRADED_MSG = (serviceName: string): string =>
    `调用 ${serviceName} 已降级，请稍后再试`;

  /** 构造服务调用异常的错误消息 */
  static readonly SERVICE_CALL_ERROR = (
    serviceName: string,
    error: string,
  ): string => `调用 ${serviceName} 失败: ${error}`;

  /** 构造服务调用失败请稍后重试的提示 */
  static readonly SERVICE_CALL_FAILED_RETRY_LATER = (
    serviceName: string,
  ): string => `调用 ${serviceName} 失败，请稍后重试`;

  /** 构造当前实例调用失败并切换下一实例重试的日志消息 */
  static readonly SERVICE_INSTANCE_FAILOVER = (
    serviceName: string,
    url: string,
    reason: string,
    attempt: number,
    maxAttempts: number,
  ): string =>
    `服务 ${serviceName} 实例 ${url} 调用失败（${reason}），切换下一实例重试（第 ${attempt}/${maxAttempts} 个候选）`;

  // ===== 邮件验证码 =====

  /** 构造发送邮箱验证码预处理失败的消息 */
  static readonly VERIFICATION_CODE_EMAIL_SENDING = (
    maskedEmail: string,
    type: string,
  ): string => `发送验证码邮件到: ${maskedEmail}, 场景: ${type}`;

  /** 构造邮箱验证码发送成功的日志消息 */
  static readonly VERIFICATION_CODE_EMAIL_SENT = (
    maskedEmail: string,
  ): string => `验证码邮件已成功发送到: ${maskedEmail}`;

  /** 构造邮箱验证码发送失败的错误消息 */
  static readonly VERIFICATION_CODE_EMAIL_FAILED = (
    maskedEmail: string,
  ): string => `验证码邮件发送失败: ${maskedEmail}`;

  /** 构造验证码邮件的纯文本正文，首行仅含验证码便于手机邮箱通知直接展示 */
  static readonly EMAIL_VERIFICATION_CODE_TEXT = (
    code: string,
    expireMinutes: number,
  ): string =>
    `${code}\n您的验证码是 ${code}，${expireMinutes} 分钟内有效，如非本人操作请忽略`;

  /** 构造带验证码的邮件主题，兼容只展示主题的手机邮箱通知 */
  static readonly EMAIL_VERIFICATION_CODE_SUBJECT_WITH_CODE = (
    subject: string,
    code: string,
  ): string => `${subject} ${code}`;

  // ===== 手机验证码 =====

  /** 构造发送手机验证码预处理失败的消息 */
  static readonly VERIFICATION_CODE_SMS_SENDING = (
    maskedPhone: string,
    type: string,
  ): string => `发送验证码短信到: ${maskedPhone}, 场景: ${type}`;

  /** 构造手机验证码发送成功的日志消息 */
  static readonly VERIFICATION_CODE_SMS_SENT = (maskedPhone: string): string =>
    `验证码短信已成功发送到: ${maskedPhone}`;

  /** 构造手机验证码发送失败的错误消息 */
  static readonly VERIFICATION_CODE_SMS_FAILED = (
    maskedPhone: string,
    code?: string,
    message?: string,
  ): string =>
    `验证码短信发送失败: ${maskedPhone}${code ? `, 错误码: ${code}` : ""}${message ? `, 原因: ${message}` : ""}`;

  // ===== 进程内日志 =====

  /** 构造日志配置加载成功的日志消息 */
  static readonly LOG_CONFIG_LOADED = (path: string): string =>
    `日志配置加载成功，路径: ${path}`;

  /** 构造日志配置加载失败的错误消息 */
  static readonly LOG_CONFIG_LOAD_FAILED = (errorMessage: string): string =>
    `加载日志配置失败: ${errorMessage}`;

  /** 构造日志写入失败的错误消息 */
  static readonly LOG_WRITE_FAILED = (errorMessage: string): string =>
    `写入日志失败: ${errorMessage}`;

  /** 构造 MongoDB 查询调试日志 */
  static readonly MONGO_DEBUG_LOG = (
    collectionName: string,
    methodName: string,
    args: string,
  ): string => `Mongoose: ${collectionName}.${methodName}(${args})`;

  // ===== 文件上传 =====

  /** 构造图片上传开始的日志消息 */
  static readonly UPLOAD_IMAGE_START = (filename: string | undefined): string =>
    `uploadImage 开始，文件信息: filename=${filename}`;

  /** 构造上传文件类型信息的调试日志 */
  static readonly UPLOAD_FILE_TYPE_INFO = (
    type: string,
    hasReadable: unknown,
    hasPipe: unknown,
  ): string =>
    `文件对象类型: ${type}, 是否有 readable: ${String(hasReadable)}, 是否有 pipe: ${String(hasPipe)}`;

  /** 构造上传文件字段名的调试日志 */
  static readonly UPLOAD_FILE_KEYS = (keys: string): string =>
    `文件对象键: ${keys}`;

  /** 构造生成文件名结果的日志消息 */
  static readonly UPLOAD_GENERATED_FILENAME = (filename: string): string =>
    `生成唯一文件名: ${filename}`;

  /** 构造文件写入临时目录的日志消息 */
  static readonly UPLOAD_FILE_SAVED_TO_TEMP = (path: string): string =>
    `文件已保存到临时目录: ${path}`;

  /** 构造 OSS 目标路径的日志消息 */
  static readonly UPLOAD_OSS_TARGET_PATH = (path: string): string =>
    `OSS 目标路径: ${path}`;

  /** 构造 OSS 上传完成的日志消息 */
  static readonly UPLOAD_OSS_COMPLETED = (url: string): string =>
    `OSS 上传完成，URL: ${url}`;

  /** 构造 PDF 上传开始的日志消息 */
  static readonly UPLOAD_PDF_START = (filename: string | undefined): string =>
    `uploadPdf 开始，文件信息: filename=${filename}`;

  /** 构造上传文件超过体积上限的提示 */
  static readonly UPLOAD_FILE_TOO_LARGE = (maxSizeMb: number): string =>
    `文件体积超过上限: 最大支持 ${maxSizeMb} MB`;

  /** 构造上传格式不支持的错误消息 */
  static readonly UPLOAD_UNSUPPORTED_FORMAT = (
    ext: string,
    allowedFormats: string,
  ): string => `不支持的文件格式: ${ext}，允许格式: ${allowedFormats}`;

  /** 构造允许上传格式清单的提示 */
  static readonly UPLOAD_ALLOWED_FORMATS = (formats: string): string =>
    `仅支持以下格式: ${formats}`;

  /** 构造文件字段类型判断的调试日志 */
  static readonly UPLOAD_CHECK_FILE_PROPERTY = (type: string): string =>
    `检查 file.file 属性, 类型: ${type}`;

  /** 构造使用文件流方式处理的日志消息 */
  static readonly UPLOAD_USE_FILE_STREAM = (
    type: string,
    hasPipe: unknown,
  ): string =>
    `使用 file.file 作为流, 类型: ${type}, 是否有 pipe: ${String(hasPipe)}`;

  /** 构造文件写入临时目录失败的错误消息 */
  static readonly UPLOAD_SAVE_TO_TEMP_FAILED = (message: string): string =>
    `保存文件到临时目录失败: ${message}`;

  /** 构造临时文件删除成功的日志消息 */
  static readonly UPLOAD_TEMP_FILE_DELETED = (path: string): string =>
    `临时文件已删除: ${path}`;

  /** 构造临时文件删除失败的错误消息 */
  static readonly UPLOAD_DELETE_TEMP_FAILED = (message: string): string =>
    `删除临时文件失败: ${message}`;

  // ===== OSS 上传 =====

  /** 构造 OSS 上传开始的详细日志 */
  static readonly OSS_UPLOAD_START_DETAIL = (
    localFile: string,
    ossFile: string,
  ): string => `开始上传文件到 OSS: localFile=${localFile}, ossFile=${ossFile}`;

  /** 构造 OSS 客户端配置信息的日志消息 */
  static readonly OSS_CLIENT_CONFIG_INFO = (
    bucket: string,
    endpoint: string,
  ): string => `OSS 客户端配置: bucket=${bucket}, endpoint=${endpoint}`;

  /** 构造检查 OSS 文件是否存在的日志消息 */
  static readonly OSS_CHECK_FILE_EXISTS = (localFile: string): string =>
    `检查本地文件是否存在: ${localFile}`;

  /** 构造 OSS 文件存在性判断结果的日志消息 */
  static readonly OSS_FILE_EXISTS_RESULT = (exists: boolean): string =>
    `文件存在性检查结果: ${exists}`;

  /** 构造本地待上传文件不存在的日志消息 */
  static readonly OSS_LOCAL_FILE_NOT_FOUND = (localFile: string): string =>
    `本地文件不存在: ${localFile}`;

  /** 构造本地文件大小的日志消息 */
  static readonly OSS_LOCAL_FILE_SIZE = (size: number): string =>
    `本地文件大小: ${size} bytes`;

  /** 构造 OSS put 返回结果的日志消息 */
  static readonly OSS_PUT_RESULT_INFO = (result: string): string =>
    `OSS put 返回结果: ${result}`;

  /** 构造 OSS 上传成功后的地址日志 */
  static readonly OSS_FILE_UPLOAD_SUCCESS = (url: string): string =>
    `OSS 文件上传成功: ${url}`;

  /** 构造 OSS 上传失败的错误日志 */
  static readonly OSS_UPLOAD_ERROR_LOG = (message: string): string =>
    `OSS 上传失败: ${message}`;

  /** 构造 OSS 上传失败的详情日志 */
  static readonly OSS_UPLOAD_ERROR_DETAIL_INFO = (
    localFile: string,
    ossFile: string,
  ): string => `失败的 localFile: ${localFile}, ossFile: ${ossFile}`;

  /** 构造 OSS 上传失败的堆栈日志 */
  static readonly OSS_UPLOAD_ERROR_STACK_INFO = (stack: string): string =>
    `错误堆栈: ${stack}`;

  // ===== SQL 工具表配置 =====

  /** 构造 SQL 工具表配置更新的日志消息 */
  static readonly TABLE_SETTINGS_UPDATED = (
    userId: number,
    tableKey: string,
  ): string => `用户 ${userId} 更新了页面 ${tableKey} 的列设置`;

  /** 构造 SQL 工具表配置新增的日志消息 */
  static readonly TABLE_SETTINGS_CREATED = (
    userId: number,
    tableKey: string,
  ): string => `用户 ${userId} 创建了页面 ${tableKey} 的列设置`;

  /** 构造 SQL 工具表配置删除的日志消息 */
  static readonly TABLE_SETTINGS_DELETED = (
    userId: number,
    tableKey: string,
  ): string => `用户 ${userId} 删除了页面 ${tableKey} 的列设置`;

  // ===== 权限校验 =====

  /** 构造越权访问其他用户数据的拒绝消息 */
  static readonly USER_SCOPE_DENIED = (
    currentUserId: number,
    targetUserId: number,
  ): string =>
    `用户作用域校验未通过: 当前用户 ${currentUserId}, 目标用户 ${targetUserId}`;

  /** 构造管理员跨用户访问的审计日志 */
  static readonly USER_SCOPE_ADMIN_ACCESS = (
    currentUserId: number,
    targetUserId: number,
  ): string =>
    `用户 ${currentUserId} 以管理员身份访问用户 ${targetUserId} 的数据`;

  /** 构造管理员权限校验失败的错误消息 */
  static readonly ADMIN_PERMISSION_CHECK_FAILED = (message: string): string =>
    `管理员权限校验失败: ${message}`;

  // ===== 日志攒批 =====

  /** 构造攒批缓冲区初始化的日志消息 */
  static readonly BATCH_INITIALIZED = (
    name: string,
    batchSize: number,
    intervalMs: number,
  ): string =>
    `[攒批] ${name} 初始化完成 (batchSize=${batchSize}, interval=${intervalMs}ms)`;

  /** 构造关停后丢弃攒批数据的日志消息 */
  static readonly BATCH_DISCARDED_AFTER_SHUTDOWN = (name: string): string =>
    `[攒批] ${name} 已关闭，丢弃数据`;

  /** 构造缓冲区超限强制刷写的日志消息 */
  static readonly BATCH_FORCE_FLUSH_MAX_CAPACITY = (
    name: string,
    maxBufferSize: number,
  ): string => `[攒批] ${name} 缓冲区达到最大容量 ${maxBufferSize}，强制 flush`;

  /** 构造攒批刷写成功的日志消息 */
  static readonly BATCH_FLUSH_SUCCESS = (
    name: string,
    batchSize: number,
  ): string => `[攒批] ${name} flush 成功，批次大小: ${batchSize}`;

  /** 构造攒批刷写失败后安排重试的日志消息 */
  static readonly BATCH_FLUSH_RETRY_SCHEDULED = (
    name: string,
    batchSize: number,
    retryCount: number,
    maxRetries: number,
    errorMessage: string,
  ): string =>
    `[攒批] ${name} flush 失败，批次大小: ${batchSize}，已放回缓冲区头部等待第 ${retryCount}/${maxRetries} 次重试，错误: ${errorMessage}`;

  /** 构造重试耗尽后丢弃攒批数据的日志消息 */
  static readonly BATCH_FLUSH_DROPPED_AFTER_RETRIES = (
    name: string,
    batchSize: number,
    retryCount: number,
    errorMessage: string,
  ): string =>
    `[攒批] ${name} flush 连续失败 ${retryCount} 次，丢弃批次大小: ${batchSize}，错误: ${errorMessage}`;

  /** 构造关停时丢弃未刷写数据的日志消息 */
  static readonly BATCH_FLUSH_DROPPED_ON_SHUTDOWN = (
    name: string,
    batchSize: number,
    errorMessage: string,
  ): string =>
    `[攒批] ${name} 关闭期间 flush 失败，丢弃批次大小: ${batchSize}，错误: ${errorMessage}`;

  /** 构造关停时刷写剩余数据的日志消息 */
  static readonly BATCH_SHUTDOWN_FLUSH_REMAINING = (
    name: string,
    remaining: number,
  ): string => `[攒批] ${name} 优雅关闭，flush 剩余 ${remaining} 条数据`;

  /** 构造攒批组件关停完成的日志消息 */
  static readonly BATCH_SHUTDOWN_COMPLETED = (name: string): string =>
    `[攒批] ${name} 已关闭`;

  // ===== Nacos 注册 =====

  /** 构造 Nacos 注销实例失败的错误消息 */
  static readonly NACOS_DEREGISTER_FAILED = (errorMessage: string): string =>
    `从 nacos 注销实例失败: ${errorMessage}`;

  // ===== 熔断与重试 =====

  /** 构造熔断器打开的日志消息 */
  static readonly SERVICE_CIRCUIT_BREAKER_OPEN = (
    serviceName: string,
  ): string => `服务 ${serviceName} 的熔断器已打开`;

  /** 构造熔断器半开的日志消息 */
  static readonly SERVICE_CIRCUIT_BREAKER_HALF_OPEN = (
    serviceName: string,
  ): string => `服务 ${serviceName} 的熔断器进入半开状态`;

  /** 构造熔断器关闭的日志消息 */
  static readonly SERVICE_CIRCUIT_BREAKER_CLOSE = (
    serviceName: string,
  ): string => `服务 ${serviceName} 的熔断器已关闭`;

  /** 构造熔断降级兜底的日志消息 */
  static readonly SERVICE_CIRCUIT_BREAKER_FALLBACK = (
    serviceName: string,
    result: unknown,
  ): string =>
    `服务 ${serviceName} 触发熔断降级，返回结果: ${JSON.stringify(result)}`;

  /** 构造远程调用重试的日志消息 */
  static readonly SERVICE_RETRY = (
    url: string,
    retryCount: number,
    message: string,
  ): string => `请求 ${url} 第 ${retryCount} 次重试，原因: ${message}`;

  // ===== 链路追踪 =====

  /** 构造无效采样比例的错误消息 */
  static readonly OTEL_INVALID_SAMPLER_RATIO = (ratio: string): string =>
    `无效的 OpenTelemetry 采样比例: ${ratio}`;

  /** 构造不支持的采样器类型的错误消息 */
  static readonly OTEL_UNSUPPORTED_SAMPLER = (sampler: string): string =>
    `不支持的 OpenTelemetry 采样器: ${sampler}`;

  // ===== 多级缓存 =====

  /** 构造 L1 本地缓存命中的调试日志 */
  static readonly CACHE_L1_HIT = (key: string, ageSeconds: number): string =>
    `命中 L1 本地缓存 - key: ${key}, 缓存年龄: ${ageSeconds.toFixed(1)} 秒`;

  /** 构造 L2 Redis 缓存命中的调试日志 */
  static readonly CACHE_L2_HIT = (key: string): string =>
    `命中 L2 Redis 缓存 - key: ${key}`;

  /** 构造两级缓存均未命中的调试日志 */
  static readonly CACHE_MISS = (key: string): string =>
    `两级缓存未命中 - key: ${key}`;

  /** 构造两级缓存写入成功的调试日志 */
  static readonly CACHE_WRITTEN = (key: string, ttlSeconds: number): string =>
    `缓存已写入 - key: ${key}, Redis 有效期: ${ttlSeconds} 秒`;

  /** 构造缓存删除成功的调试日志 */
  static readonly CACHE_EVICTED = (key: string): string =>
    `缓存已失效 - key: ${key}`;

  /** 构造收到跨实例失效通知后清理本地缓存的调试日志 */
  static readonly CACHE_L1_INVALIDATED = (count: number): string =>
    `收到跨实例缓存失效通知，已清理本地缓存 ${count} 条`;

  /** 构造缓存失效频道订阅失败的日志消息 */
  static readonly CACHE_INVALIDATE_SUBSCRIBE_FAILED = (
    message: string,
  ): string => `订阅缓存失效频道失败: ${message}`;

  /** 构造缓存失效频道退订失败的日志消息 */
  static readonly CACHE_INVALIDATE_UNSUBSCRIBE_FAILED = (
    message: string,
  ): string => `释放缓存失效订阅连接失败: ${message}`;

  /** 构造缓存失效通知解析失败的日志消息 */
  static readonly CACHE_INVALIDATE_MESSAGE_FAILED = (message: string): string =>
    `解析缓存失效通知失败: ${message}`;

  /** 构造缓存失效广播失败的日志消息 */
  static readonly CACHE_PUBLISH_FAILED = (
    keys: string,
    message: string,
  ): string => `广播缓存失效通知失败 - keys: ${keys}, 原因: ${message}`;

  /** 构造注解执行器读取缓存异常降级的日志消息 */
  static readonly CACHE_EXPLORER_READ_FAILED = (
    key: string,
    message: string,
  ): string => `读取缓存异常，降级为直接回源 - key: ${key}, 原因: ${message}`;

  /** 构造注解执行器写入缓存异常降级的日志消息 */
  static readonly CACHE_EXPLORER_WRITE_FAILED = (
    key: string,
    message: string,
  ): string => `写入缓存异常，本次结果不缓存 - key: ${key}, 原因: ${message}`;

  /** 构造注解执行器失效缓存异常降级的日志消息 */
  static readonly CACHE_EXPLORER_EVICT_FAILED = (
    keys: string,
    message: string,
  ): string => `失效缓存异常 - keys: ${keys}, 原因: ${message}`;

  /** 构造 Redis 缓存读取失败的日志消息 */
  static readonly CACHE_L2_READ_FAILED = (
    key: string,
    message: string,
  ): string => `读取 Redis 缓存失败 - key: ${key}, 原因: ${message}`;

  /** 构造 Redis 缓存写入失败的日志消息 */
  static readonly CACHE_L2_WRITE_FAILED = (
    key: string,
    message: string,
  ): string => `写入 Redis 缓存失败 - key: ${key}, 原因: ${message}`;

  /** 构造 Redis 缓存删除失败的日志消息 */
  static readonly CACHE_L2_DELETE_FAILED = (
    key: string,
    message: string,
  ): string => `删除 Redis 缓存失败 - key: ${key}, 原因: ${message}`;

  // ===== MongoDB 与 SQL 代理 =====

  /** 构造 MongoDB 集合不在白名单的错误消息 */
  static readonly MONGO_COLLECTION_NOT_ALLOWED_MSG = (
    collectionName: string,
  ): string => `不允许查询集合: ${collectionName}`;

  /** 构造使用了禁用查询操作符的错误消息 */
  static readonly MONGO_FORBIDDEN_OPERATOR_MSG = (key: string): string =>
    `不允许使用操作符: ${key}`;

  /** 构造聚合管道阶段数超限的错误消息 */
  static readonly MONGO_AGGREGATE_PIPELINE_TOO_LONG_MSG = (
    max: number,
  ): string => `聚合管道阶段数不能超过 ${max}`;

  /** 构造聚合阶段结构不合法的错误消息 */
  static readonly MONGO_AGGREGATE_STAGE_SHAPE_INVALID_MSG = (
    position: number,
    stage: string,
  ): string =>
    `聚合管道第 ${position} 个阶段必须是只包含一个操作符的对象，实际收到: ${stage}`;

  /** 构造聚合阶段不在白名单的错误消息 */
  static readonly MONGO_AGGREGATE_STAGE_NOT_ALLOWED_MSG = (
    position: number,
    stage: string,
  ): string => `聚合管道第 ${position} 个阶段的阶段名 ${stage} 不受支持`;

  /** 构造聚合阶段取值不合法的错误消息 */
  static readonly MONGO_AGGREGATE_STAGE_VALUE_INVALID_MSG = (
    stage: string,
  ): string => `聚合阶段 ${stage} 的参数格式不正确`;

  /** 构造 SQL 代理表名不在白名单的错误消息 */
  static readonly SQL_PROXY_TABLE_NOT_ALLOWED = (tableName: string): string =>
    `安全限制：表 '${tableName}' 不在白名单内`;

  /** 构造 SQL 代理查询失败的错误消息 */
  static readonly SQL_PROXY_QUERY_FAILED = (message: string): string =>
    `执行SQL查询失败: ${message}`;

  /** 构造表结构查询失败的错误消息 */
  static readonly SQL_PROXY_TABLE_SCHEMA_FAILED = (message: string): string =>
    `获取表结构信息失败: ${message}`;

  // ===== 文件导出 =====

  /** 构造 Word 模板文件缺失的错误消息，附带已尝试的路径便于定位部署目录问题 */
  static readonly WORD_TEMPLATE_NOT_FOUND = (paths: string): string =>
    `Word 模板文件不存在，已尝试路径：${paths}`;

  // ===== OSS 对象账本与清理 =====

  /** OSS 列取开始的日志消息 */
  static readonly OSS_LIST_START = (prefix: string): string =>
    `开始列取 OSS 对象，前缀: ${prefix}`;

  /** OSS 列取完成的日志消息 */
  static readonly OSS_LIST_COMPLETED = (count: number): string =>
    `OSS 对象列取完成，共 ${count} 个`;

  /** OSS 删除开始的日志消息 */
  static readonly OSS_DELETE_START = (count: number): string =>
    `开始删除 ${count} 个 OSS 对象`;

  /** OSS 删除完成的日志消息 */
  static readonly OSS_DELETE_COMPLETED = (count: number): string =>
    `OSS 对象删除完成，成功 ${count} 个`;

  /** OSS 对象 key 不在白名单前缀时的跳过日志 */
  static readonly OSS_KEY_PREFIX_SKIPPED = (key: string): string =>
    `OSS 对象 key 不在清理白名单前缀内，跳过: ${key}`;

  /** OSS URL 域名不属于当前 bucket 时的跳过日志 */
  static readonly OSS_URL_HOST_SKIPPED = (url: string): string =>
    `OSS URL 域名不属于当前 bucket，跳过: ${url}`;

  /** 账本写入失败的日志消息 */
  static readonly OSS_LEDGER_INSERT_FAILED = (key: string): string =>
    `OSS 对象账本写入失败: ${key}`;

  /** 账本写入失败后回滚删除 OSS 对象失败的日志 */
  static readonly OSS_LEDGER_ROLLBACK_FAILED = (key: string): string =>
    `OSS 对象账本写入失败后回滚删除 OSS 对象失败: ${key}`;

  /** OSS 清理任务开始的日志 */
  static readonly OSS_CLEANUP_START = (dryRun: boolean): string =>
    `开始 OSS 对象清理任务，dry-run: ${dryRun}`;

  /** OSS 清理任务补录数统计 */
  static readonly OSS_CLEANUP_BACKFILLED = (count: number): string =>
    `OSS 清理补录历史对象 ${count} 个`;

  /** OSS 清理任务完成的日志 */
  static readonly OSS_CLEANUP_COMPLETED = (
    scanned: number,
    backfilled: number,
    deleted: number,
    failed: number,
  ): string =>
    `OSS 清理完成，扫描 ${scanned}，补录 ${backfilled}，删除 ${deleted}，失败 ${failed}`;

  /** OSS 清理任务失败的日志 */
  static readonly OSS_CLEANUP_FAILED = (message: string): string =>
    `OSS 对象清理任务失败: ${message}`;

  // ===== 动态校验与日志文案 =====

  /** 构造聚合管道阶段数超过上限的校验消息 */
  static readonly MONGO_PIPELINE_STAGES_EXCEEDED = (
    maxStages: number,
  ): string => `聚合管道阶段数不能超过 ${maxStages}`;

  /** 构造 MongoDB 返回条数超过上限的校验消息 */
  static readonly MONGO_RESULT_LIMIT_EXCEEDED = (maxDocs: number): string =>
    `返回条数最大为${maxDocs}`;

  /** 构造 multipart 请求类型的日志文本 */
  static readonly MULTIPART_REQUEST_TYPE = (uploadMark: string): string =>
    `RequestType: multipart/form-data ${uploadMark}`;

  /** 构造 OpenAPI 文档生成成功的日志消息 */
  static readonly OPENAPI_DOC_GENERATED = (
    jsonPath: string,
    yamlPath: string,
    pathCount: number,
  ): string =>
    `NestJS OpenAPI 文档已生成: ${jsonPath}、${yamlPath}（接口路径 ${pathCount} 个）`;

  /** 构造 OpenAPI 文档生成失败的日志消息 */
  static readonly OPENAPI_DOC_GENERATION_FAILED = (): string =>
    "NestJS OpenAPI 文档生成失败";

  // ===== 并发与可靠性保护消息 =====

  /** 构造锁心跳续期失败的告警消息，附带锁 key 与失败原因 */
  static readonly REDIS_LOCK_HEARTBEAT_FAILED = (
    lockKey: string,
    detail: string,
  ): string => `分布式锁心跳续期失败，key: ${lockKey}，原因: ${detail}`;

  /** 构造锁已丢失的错误消息，用于在任务结束后拒绝返回 */
  static readonly REDIS_LOCK_LOST = (lockKey: string): string =>
    `分布式锁已丢失（过期或易主），本次任务结果不可信，key: ${lockKey}`;

  /** 构造日志文件队列超限跳过落盘的告警消息 */
  static readonly LOG_QUEUE_OVERFLOW_SKIPPED = (limit: number): string =>
    `文件日志排队任务数已达上限 ${limit}，本条日志仅输出到控制台`;

  /** 构造停机等待后台手动任务超时继续关闭的告警消息 */
  static readonly TASK_SHUTDOWN_DRAIN_TIMEOUT = (timeoutMs: number): string =>
    `停机等待后台手动任务超过 ${timeoutMs}ms 未完成，继续关闭容器`;

  /** 构造 OAuth state 使用 getdel 失败后降级 Lua 脚本的告警消息 */
  static readonly OAUTH_STATE_GETDEL_FALLBACK = (detail: string): string =>
    `Redis getdel 执行失败，降级 Lua 脚本原子消费 state: ${detail}`;

  /** 构造数据库并发建索引或集合遇到已存在冲突时忽略的日志消息 */
  static readonly DATABASE_DUPLICATE_DDL_IGNORED = (target: string): string =>
    `数据库对象已存在（并发初始化冲突），忽略重复定义继续启动: ${target}`;

  // ===== 微信小程序扫码日志 =====

  /** 构造微信上游接口调用失败的日志消息，附带 SDK 给出的错误码与错误说明 */
  static readonly WECHAT_UPSTREAM_ERROR = (
    action: string,
    detail: string,
  ): string => `微信${action}失败: ${detail}`;

  /** 在用引用来源查询不完整时跳过删除的日志消息 */
  static readonly OSS_CLEANUP_SKIP_DELETE_ON_PARTIAL_SCAN =
    "在用引用来源查询不完整，跳过本轮删除以避免误删";

  /** 聚合管道为空的校验消息 */
  static readonly MONGO_AGGREGATE_PIPELINE_EMPTY = "聚合管道不能为空";

  // ===== 内部令牌短消息 =====

  /** 内部令牌密钥未配置的错误消息 */
  static readonly INTERNAL_TOKEN_SECRET_NOT_CONFIGURED = "内部令牌密钥未配置";

  /** 请求头缺少内部令牌的错误消息 */
  static readonly INTERNAL_TOKEN_MISSING = "请求头中缺少内部令牌";

  /** 内部令牌无效的错误消息 */
  static readonly INTERNAL_TOKEN_INVALID = "内部令牌无效";

  /** 内部令牌已过期的错误消息 */
  static readonly INTERNAL_TOKEN_EXPIRED = "内部令牌已过期";

  /** 内部令牌服务名不匹配的错误消息 */
  static readonly SERVICE_NAME_MISMATCH = "服务名称不匹配";

  // ===== 通用与兜底文案 =====

  /** 未传入文件路径的错误消息 */
  static readonly EMPTY_FILE_PATH = "未配置文件保存路径";

  // ===== 定时任务 =====

  /** 定时任务开始清理超期 API 日志的日志消息 */
  static readonly TASK_CLEAN = "开始清理超过3个月的 API 日志";
  /** 手动触发任务等待锁超时时返回给调用方的忙碌提示 */
  static readonly TASK_BUSY = "任务正在执行中，请稍后重试";

  // ===== 通用错误消息 =====

  /** 未预期异常返回给调用方的兜底消息 */
  static readonly ERROR_DEFAULT_MSG = "NestJS服务器错误";

  /** 参数校验失败的提示 */
  static readonly PARAM_ERROR = "参数解析失败";

  /** 未授权用户的拒绝提示 */
  static readonly UNAUTHORIZED_USER = "未授权的用户，无法访问";

  /** 请求上下文缺少登录用户身份的错误消息 */
  static readonly USER_IDENTITY_MISSING = "请求上下文中缺少登录用户标识";

  /** 仅本人或管理员可访问的错误消息 */
  static readonly SELF_OR_ADMIN_REQUIRED =
    "仅允许访问本人数据，或需要管理员权限";

  /** 下载他人文章且非管理员时的错误消息 */
  static readonly ARTICLE_DOWNLOAD_FORBIDDEN =
    "仅允许下载本人的文章，或需要管理员权限";

  /** 目标用户标识非法的错误消息 */
  static readonly USER_SCOPE_TARGET_INVALID = "目标用户标识必须为正整数";

  /** 当前用户没有管理员权限的提示 */
  static readonly NO_ADMIN_USER = "当前用户没有管理员权限，无法访问此功能";

  /** 用户名缺失时的占位名 */
  static readonly UNKNOWN_USERNAME = "unknown";

  /** 用户信息缺失时的兜底名称 */
  static readonly UNKNOWN_USER = "未知用户";

  /** 绑定发起缺少认证态 */
  static readonly OAUTH_BIND_LOGIN_REQUIRED = "请登录后绑定第三方账号";
  /** 绑定回跳配置有误 */
  static readonly OAUTH_BIND_URL_INVALID = "绑定回跳地址配置无效";
  /** Google 配置缺少必要字段 */
  static readonly GOOGLE_OAUTH_CONFIG_INCOMPLETE = "Google OAuth 配置不完整";
  /** Google 授权失败 */
  static readonly GOOGLE_OAUTH_FAILED = "Google OAuth 授权失败";

  /** 未知异常的兜底文案 */
  static readonly UNKNOWN_ERROR = "未知错误";

  // ===== 日志模块消息 =====

  /** 文章日志记录不存在的错误消息 */
  static readonly ARTICLE_LOG_NOT_FOUND = "文章日志记录不存在";

  /** 部分文章日志记录不存在的提示 */
  static readonly ARTICLE_LOG_PARTIAL_NOT_FOUND =
    "部分或全部文章日志记录不存在";

  /** API 日志记录不存在的错误消息 */
  static readonly API_LOG_NOT_FOUND = "API日志记录不存在";

  /** 部分或全部 API 日志记录不存在的提示 */
  static readonly API_LOG_PARTIAL_NOT_FOUND = "部分或全部API日志记录不存在";

  // ===== Nacos 注册消息 =====

  /** 注册到 Nacos 成功的日志消息 */
  static readonly REGISTER_NACOS = "注册到 nacos 成功";

  /** Nacos 服务地址未配置的错误消息 */
  static readonly NACOS_HOST_NOT_CONFIGURED = "Nacos 服务地址未配置";

  /** Nacos 服务端口未配置的错误消息 */
  static readonly NACOS_PORT_NOT_CONFIGURED = "Nacos 服务端口未配置";

  /** 服务运行模式未配置的错误消息 */
  static readonly SERVER_MODE_NOT_CONFIGURED = "服务运行模式未配置";

  /** 从 Nacos 注销实例成功的日志消息 */
  static readonly NACOS_DEREGISTER = "从 nacos 注销实例成功";

  /** 远程调用连接池已释放的日志消息 */
  static readonly REMOTE_CALL_AGENT_DESTROYED = "远程调用连接池已释放";

  // ===== GitHub 登录提示 =====

  /** Redis 不可用导致无法完成 GitHub 登录的提示 */
  static readonly GITHUB_REDIS_UNAVAILABLE =
    "Redis 未配置，无法发起 GitHub 登录";

  /** GitHub 授权回调参数缺失的错误消息 */
  static readonly GITHUB_AUTH_PARAMS_MISSING = "GitHub 授权参数缺失";

  /** GitHub OAuth 配置不完整日志的固定前缀 */
  static readonly GITHUB_OAUTH_CONFIG_INCOMPLETE_PREFIX =
    "GitHub OAuth 配置不完整，缺少 ";

  /** Redis 不可用导致无法读取授权状态的错误消息 */
  static readonly GITHUB_REDIS_STATE_UNAVAILABLE =
    "Redis 未配置，无法处理 GitHub 登录状态";

  /** 授权状态过期的提示 */
  static readonly GITHUB_STATE_EXPIRED = "GitHub 授权状态已过期，请重新登录";

  /** 授权状态解析失败的错误消息 */
  static readonly GITHUB_STATE_PARSE_FAILED =
    "GitHub 授权状态解析失败，请重新登录";

  /** GitHub 访问令牌获取失败的提示 */
  static readonly GITHUB_ACCESS_TOKEN_FAILED = "GitHub 访问令牌获取失败";

  /** GitHub 用户资料不完整的提示 */
  static readonly GITHUB_USER_PROFILE_INVALID = "GitHub 用户资料不完整";

  /** 向 Spring 换取登录票据失败的提示 */
  static readonly GITHUB_SPRING_TOKEN_TICKET_FAILED =
    "Spring 未正确返回 GitHub 登录票据";

  /** Spring 未返回登录票据的提示 */
  static readonly GITHUB_SPRING_TOKEN_TICKET_MISSING =
    "Spring 未返回 GitHub 登录票据";

  // ===== 启动与自检 =====

  /** 服务连通性测试返回的欢迎语 */
  static readonly TEST_WELCOME = "Hello,I am Nest.js!";

  /** 服务启动成功的提示 */
  static readonly START_WELCOME = "NestJS应用已启动";

  /** 服务启动失败的日志消息 */
  static readonly SERVER_START_FAILED = "NestJS 服务启动失败";

  // ===== OSS 与文件 =====

  /** 上传失败落入 OSS 错误的日志消息 */
  static readonly OSS_UPLOAD_ERR = "上传阿里云OSS错误";

  /** OSS 配置不完整的错误消息 */
  static readonly OSS_CONFIG_INCOMPLETE =
    "OSS 配置不完整，请检查 application.yaml 中的 oss 配置";

  /** OSS put 操作开始的日志消息 */
  static readonly OSS_PUT_OPERATION_START = "开始执行 OSS put 操作...";

  /** OSS 上传失败的错误消息 */
  static readonly OSS_UPLOAD_FAILED = "OSS 上传失败";

  /** Bun 运行时下 OSS 兼容处理的提示 */
  static readonly OSS_BUN_RUNTIME_COMPAT_MESSAGE =
    "检测到 Bun 运行时，OSS 上传将使用兼容实现";

  /** OSS 客户端未初始化的错误消息 */
  static readonly OSS_CLIENT_NOT_INITIALIZED = "OSS 客户端尚未初始化";

  /** OSS put 操作超时的错误消息 */
  static readonly OSS_PUT_OPERATION_TIMEOUT = "OSS put 操作超时";

  /** OSS 返回非成功状态的日志前缀 */
  static readonly OSS_RESPONSE_NON_SUCCESS_PREFIX = "OSS 返回非成功状态码";

  /** OSS 响应正文的日志前缀 */
  static readonly OSS_RESPONSE_CONTENT_PREFIX = "响应内容:";

  // ===== 文件上传 =====

  /** 文件写入临时目录开始的日志消息 */
  static readonly FILE_SAVE_TEMP_START = "开始保存文件到临时目录...";

  /** 文件上传 OSS 开始的日志消息 */
  static readonly FILE_UPLOAD_OSS_START = "开始上传文件到 OSS...";

  /** 临时文件清理开始的日志消息 */
  static readonly FILE_CLEANUP_START = "开始清理临时文件...";

  /** 临时文件清理完成的日志消息 */
  static readonly FILE_CLEANUP_COMPLETED = "临时文件清理完成";

  /** 仅支持上传 PDF 的提示 */
  static readonly ONLY_PDF_SUPPORTED = "只支持上传 PDF 文件";

  /** 未上传文件的提示 */
  static readonly NO_FILE_UPLOADED = "未上传文件";

  /** 使用 toBuffer 读取文件的日志消息 */
  static readonly USING_TO_BUFFER_METHOD = "使用 toBuffer() 方法读取文件";

  /** 文件对象缺少可用读取方法的错误消息 */
  static readonly FILE_NO_VALID_METHOD =
    "文件对象既没有 file 属性也没有 toBuffer 方法";

  /** 未找到文件分片的错误消息 */
  static readonly FILE_PART_NOT_FOUND = "未找到文件部分";

  // ===== 邮件与验证码 =====

  /** 通用邮箱验证码邮件主题 */
  static readonly EMAIL_VERIFICATION_CODE_SUBJECT = "邮箱验证码";

  /** 注册验证码邮件主题 */
  static readonly EMAIL_VERIFICATION_CODE_REGISTER_SUBJECT = "注册验证码";

  /** 登录验证码邮件主题 */
  static readonly EMAIL_VERIFICATION_CODE_LOGIN_SUBJECT = "登录验证码";

  /** 绑定邮箱验证码邮件主题 */
  static readonly EMAIL_VERIFICATION_CODE_BIND_SUBJECT = "绑定邮箱验证码";

  /** 重置密码验证码邮件主题 */
  static readonly EMAIL_VERIFICATION_CODE_RESET_SUBJECT = "重置密码验证码";

  /** 邮件服务配置不完整的错误消息 */
  static readonly MAIL_SERVICE_CONFIG_INCOMPLETE =
    "邮件 SMTP 配置不完整，邮件服务不可用";

  /** 邮件服务配置不正确的错误消息 */
  static readonly MAIL_SERVICE_CONFIG_INCORRECT =
    "邮件服务未正确配置，请检查 SMTP 配置";

  // ===== 短信 =====

  /** 短信认证配置不完整的错误消息 */
  static readonly SMS_SERVICE_CONFIG_INCOMPLETE =
    "短信认证 AccessKey 或系统签名模板配置不完整，短信服务不可用";

  /** 短信认证配置不正确的错误消息 */
  static readonly SMS_SERVICE_CONFIG_INCORRECT =
    "短信服务未正确配置，请检查 AccessKey、系统签名与模板";

  /** 短信发送失败的用户提示 */
  static readonly SMS_SEND_FAILED = "短信发送失败，请稍后再试";

  /** 阿里云返回成功但未带回验证码时的日志说明 */
  static readonly SMS_VERIFY_CODE_MISSING = "响应未返回验证码";

  /** 手机号格式不正确的校验提示 */
  static readonly DTO_PHONE_FORMAT_INVALID = "手机号格式不正确";

  /** 手机号不能为空的校验提示 */
  static readonly DTO_PHONE_NOT_EMPTY = "手机号不能为空";

  /** 短信验证码类型不受支持的校验提示 */
  static readonly DTO_SMS_VERIFICATION_CODE_TYPE_INVALID =
    "不支持的类型，请使用 login、reset 或 bind";

  // ===== Redis 分布式锁 =====

  /** 分布式锁获取成功的日志消息 */
  static readonly REDIS_LOCK_ACQUIRE_SUCCESS = "获取分布式锁成功，key: %s";

  /** 分布式锁获取失败的日志消息 */
  static readonly REDIS_LOCK_ACQUIRE_FAIL =
    "获取分布式锁失败，跳过本次执行，key: %s";

  /** 分布式锁释放成功的日志消息 */
  static readonly REDIS_LOCK_RELEASE_SUCCESS = "释放分布式锁成功，key: %s";

  /** 分布式锁释放失败的日志消息 */
  static readonly REDIS_LOCK_RELEASE_FAIL = "释放分布式锁失败，key: %s";

  /** 心跳续期脚本返回非持有者标识的说明 */
  static readonly REDIS_LOCK_RENEW_REJECTED = "续期脚本返回当前实例未持有锁";

  // ===== SQL 代理校验 =====

  /** SQL 查询语句必须是字符串的校验消息 */
  static readonly SQL_PROXY_QUERY_MUST_BE_STRING = "SQL查询语句必须是字符串";

  /** SQL 查询语句不能为空的校验消息 */
  static readonly SQL_PROXY_QUERY_NOT_EMPTY = "SQL查询语句不能为空";

  /** SQL 命名参数必须是对象的校验消息 */
  static readonly SQL_PROXY_PARAMS_MUST_BE_OBJECT = "参数必须是对象";

  /** 命中禁用语句的校验消息 */
  static readonly SQL_PROXY_FORBIDDEN_STATEMENT =
    "安全限制：只允许执行只读查询（SELECT/WITH/SHOW/DESC/DESCRIBE/EXPLAIN）";

  /** 要求必须带 LIMIT 的校验消息 */
  static readonly SQL_PROXY_LIMIT_REQUIRED =
    "安全限制：SQL查询必须包含LIMIT子句";

  /** LIMIT 超过上限的校验消息 */
  static readonly SQL_PROXY_LIMIT_EXCEEDED = "安全限制：LIMIT超过最大限制100";

  /** 禁止执行多条 SQL 的校验消息 */
  static readonly SQL_PROXY_MULTIPLE_STATEMENTS =
    "安全限制：禁止执行多条SQL语句";

  // ===== API 日志参数文案 =====

  /** 文件上传请求体在日志中的占位标记 */
  static readonly FILE_UPLOAD_MARK = "[文件上传]";

  /** GET 请求无法推断查询参数名时使用的兜底名称 */
  static readonly QUERY_PARAM_FALLBACK = "Query参数";

  // ===== 通用 DTO 校验消息 =====

  /** 用户 ID 必须为数字的校验消息 */
  static readonly DTO_USER_ID_MUST_BE_NUMBER = "用户ID必须是数字";

  /** 用户 ID 不能为空的校验消息 */
  static readonly DTO_USER_ID_NOT_EMPTY = "用户ID不能为空";

  /** 用户名必须为字符串的校验消息 */
  static readonly DTO_USERNAME_MUST_BE_STRING = "用户名必须是字符串";

  /** 用户名不能为空的校验消息 */
  static readonly DTO_USERNAME_NOT_EMPTY = "用户名不能为空";

  /** 开始时间必须为字符串的校验消息 */
  static readonly DTO_START_TIME_MUST_BE_STRING = "开始时间必须是字符串";

  /** 结束时间必须为字符串的校验消息 */
  static readonly DTO_END_TIME_MUST_BE_STRING = "结束时间必须是字符串";

  /** 页码必须为数字字符串的校验消息 */
  static readonly DTO_PAGE_MUST_BE_NUMBER_STRING = "页码必须是数字字符串";

  /** 每页条数必须为数字字符串的校验消息 */
  static readonly DTO_PAGE_SIZE_MUST_BE_NUMBER_STRING =
    "每页条数必须是数字字符串";

  /** 翻页游标必须为字符串的校验消息 */
  static readonly DTO_CURSOR_MUST_BE_STRING = "翻页游标必须是字符串";

  /** 用户 ID 必须为数字字符串的校验消息 */
  static readonly DTO_USER_ID_MUST_BE_NUMBER_STRING = "用户ID必须是数字字符串";

  // ===== API 日志 DTO 校验消息 =====

  /** API 描述必须为字符串的校验消息 */
  static readonly DTO_API_DESCRIPTION_MUST_BE_STRING = "API描述必须是字符串";

  /** API 描述不能为空的校验消息 */
  static readonly DTO_API_DESCRIPTION_NOT_EMPTY = "API描述不能为空";

  /** API 路径必须为字符串的校验消息 */
  static readonly DTO_API_PATH_MUST_BE_STRING = "API路径必须是字符串";

  /** API 路径不能为空的校验消息 */
  static readonly DTO_API_PATH_NOT_EMPTY = "API路径不能为空";

  /** API 方法必须为有效枚举值的校验消息 */
  static readonly DTO_API_METHOD_INVALID_ENUM = "API方法必须是有效的枚举值";

  /** API 方法不能为空的校验消息 */
  static readonly DTO_API_METHOD_NOT_EMPTY = "API方法不能为空";

  /** 响应时间必须为数字的校验消息 */
  static readonly DTO_RESPONSE_TIME_MUST_BE_NUMBER = "响应时间必须是数字";

  /** 响应时间不能为空的校验消息 */
  static readonly DTO_RESPONSE_TIME_NOT_EMPTY = "响应时间不能为空";

  // ===== 文章日志 DTO 校验消息 =====

  /** 文章 ID 必须为数字的校验消息 */
  static readonly DTO_ARTICLE_ID_MUST_BE_NUMBER = "文章ID必须是数字";

  /** 文章 ID 不能为空的校验消息 */
  static readonly DTO_ARTICLE_ID_NOT_EMPTY = "文章ID不能为空";

  /** 文章 ID 必须为数字字符串的校验消息 */
  static readonly DTO_ARTICLE_ID_MUST_BE_NUMBER_STRING =
    "文章ID必须是数字字符串";

  /** 操作类型必须为有效枚举值的校验消息 */
  static readonly DTO_ACTION_INVALID_ENUM = "操作类型必须是有效的枚举值";

  /** 操作说明必须为字符串的校验消息 */
  static readonly DTO_ACTION_MESSAGE_MUST_BE_STRING = "操作说明必须是字符串";

  /** 文章标题必须为字符串的校验消息 */
  static readonly DTO_ARTICLE_TITLE_MUST_BE_STRING = "文章标题必须是字符串";

  // ===== MongoDB DTO 校验消息 =====

  /** 集合名称必须为字符串的校验消息 */
  static readonly DTO_COLLECTION_NAME_MUST_BE_STRING = "集合名称必须是字符串";

  /** 集合名称不能为空的校验消息 */
  static readonly DTO_COLLECTION_NAME_NOT_EMPTY = "集合名称不能为空";

  /** 过滤条件必须为对象的校验消息 */
  static readonly DTO_FILTER_MUST_BE_OBJECT = "过滤条件必须是对象";

  /** 返回条数必须为整数的校验消息 */
  static readonly DTO_LIMIT_MUST_BE_INT = "返回条数必须是整数";

  /** 返回条数不得小于 1 的校验消息 */
  static readonly DTO_LIMIT_MIN_ONE = "返回条数最小为1";

  /** 返回条数不得大于 50 的校验消息 */
  static readonly DTO_LIMIT_MAX_FIFTY = "返回条数最大为50";

  /** 聚合管道必须为数组的校验消息 */
  static readonly DTO_PIPELINE_MUST_BE_ARRAY = "聚合管道必须是数组";

  /** 聚合管道至少需要一个阶段的校验消息 */
  static readonly DTO_PIPELINE_MIN_ONE_STAGE = "聚合管道至少需要一个阶段";

  // ===== 表格设置 DTO 校验消息 =====

  /** 列标识不能为空的校验消息 */
  static readonly DTO_COLUMN_KEY_NOT_EMPTY = "列标识不能为空";

  /** 列配置必须为数组的校验消息 */
  static readonly DTO_COLUMNS_MUST_BE_ARRAY = "列配置必须是数组";

  /** 列配置项格式不正确的校验消息 */
  static readonly DTO_COLUMN_ITEM_INVALID = "列配置项格式不正确";

  /** 目标用户 ID 必须为整数的校验消息 */
  static readonly DTO_TARGET_USER_ID_MUST_BE_INT = "目标用户ID必须是整数";

  /** 目标用户 ID 必须大于 0 的校验消息 */
  static readonly DTO_TARGET_USER_ID_POSITIVE = "目标用户ID必须大于0";

  /** 页面标识长度超出范围的校验消息 */
  static readonly DTO_TABLE_KEY_LENGTH_INVALID = "页面标识长度必须在1到64之间";

  /** 页面标识包含非法字符的校验消息 */
  static readonly DTO_TABLE_KEY_CHARSET_INVALID =
    "页面标识只能包含字母、数字、下划线与中划线";

  // ===== 上传 DTO 校验消息 =====

  /** 本地文件路径必须为字符串的校验消息 */
  static readonly DTO_LOCAL_FILE_MUST_BE_STRING = "本地文件路径必须是字符串";

  /** 本地文件路径不能为空的校验消息 */
  static readonly DTO_LOCAL_FILE_NOT_EMPTY = "本地文件路径不能为空";

  /** OSS 目标路径必须为字符串的校验消息 */
  static readonly DTO_OSS_FILE_MUST_BE_STRING = "OSS目标路径必须是字符串";

  /** OSS 目标路径不能为空的校验消息 */
  static readonly DTO_OSS_FILE_NOT_EMPTY = "OSS目标路径不能为空";

  // ===== 邮件 DTO 校验消息 =====

  /** 邮箱格式不正确的校验消息 */
  static readonly DTO_EMAIL_FORMAT_INVALID = "邮箱格式不正确";

  /** 邮箱不能为空的校验消息 */
  static readonly DTO_EMAIL_NOT_EMPTY = "邮箱不能为空";

  /** 验证码必须为字符串的校验消息 */
  static readonly DTO_VERIFICATION_CODE_MUST_BE_STRING = "验证码必须是字符串";

  /** 验证码不能为空的校验消息 */
  static readonly DTO_VERIFICATION_CODE_NOT_EMPTY = "验证码不能为空";

  /** 验证码类型取值非法的校验消息 */
  static readonly DTO_VERIFICATION_CODE_TYPE_INVALID =
    "验证码类型只能是 register、login、reset 或 bind";

  /** 验证码类型不能为空的校验消息 */
  static readonly DTO_VERIFICATION_CODE_TYPE_NOT_EMPTY = "验证码类型不能为空";

  /** 过期时间必须为整数的校验消息 */
  static readonly DTO_EXPIRE_MINUTES_MUST_BE_INT = "过期时间必须是整数";

  /** 过期时间小于下限的校验消息 */
  static readonly DTO_EXPIRE_MINUTES_TOO_SMALL = "过期时间不能小于 1 分钟";

  // ===== 微信小程序扫码 =====

  /** 微信小程序配置缺失或无效时的提示 */
  static readonly WECHAT_CONFIG_INCOMPLETE = "微信小程序配置缺失或无效";
  /** 微信扫码登录暂不可用时的提示 */
  static readonly WECHAT_REDIS_UNAVAILABLE = "微信扫码登录暂不可用";
  /** 请求微信接口失败时的提示 */
  static readonly WECHAT_UPSTREAM_FAILED = "请求微信接口失败";
  /** 获取微信调用凭证失败时的提示 */
  static readonly WECHAT_ACCESS_TOKEN_FAILED = "获取微信调用凭证失败";
  /** 生成微信小程序码失败时的提示 */
  static readonly WECHAT_QRCODE_CREATE_FAILED = "生成微信小程序码失败";
  /** 小程序主体未通过微信认证导致无法出码时的提示 */
  static readonly WECHAT_QRCODE_UNVERIFIED =
    "小程序主体未通过微信认证，暂时无法生成小程序码";
  /** 微信登录凭证已失效，请重新扫码时的提示 */
  static readonly WECHAT_CODE_INVALID = "微信登录凭证已失效，请重新扫码";
  /** 扫码会话已失效，请重新获取小程序码时的提示 */
  static readonly WECHAT_QRCODE_EXPIRED = "扫码会话已失效，请重新获取小程序码";
  /** 确认令牌已失效，请重新扫码时的提示 */
  static readonly WECHAT_CONFIRM_TOKEN_INVALID = "确认令牌已失效，请重新扫码";
  /** 签发微信登录票据失败时的提示 */
  static readonly WECHAT_SPRING_TICKET_FAILED = "签发微信登录票据失败";

  // ===== 微信小程序绑定 =====

  /** 微信身份已归属其他站内账号时的提示 */
  static readonly WECHAT_BIND_CONFLICT = "该微信已绑定其他账号";
  /** 微信绑定服务调用失败时的提示 */
  static readonly WECHAT_BIND_FAILED = "微信绑定失败，请稍后重试";

  // ===== 审计记录 =====

  /** OAuth2 回调记录写入失败时的日志前缀 */
  static readonly OAUTH_CALLBACK_SAVE_FAILED = "写入 OAuth2 回调记录失败: ";
  /** 下载记录写入失败时的日志前缀 */
  static readonly DOWNLOAD_SAVE_FAILED = "写入下载记录失败: ";
  /** 验证码发送记录写入失败时的日志前缀 */
  static readonly VERIFICATION_CODE_SAVE_FAILED = "写入验证码发送记录失败: ";
  /** 任务执行记录写入失败时的日志前缀 */
  static readonly TASK_RUN_SAVE_FAILED = "写入任务执行记录失败: ";
  /** 任务执行记录消息缺少必填字段的告警消息 */
  static readonly TASK_RUN_MESSAGE_INVALID =
    "任务执行记录消息缺少必填字段，已忽略";
  /** 任务执行记录消息解析失败时的日志前缀 */
  static readonly TASK_RUN_MESSAGE_INVALID_DETAIL =
    "解析任务执行记录消息失败: ";
  /** 任务执行记录投递失败时的日志前缀 */
  static readonly TASK_RUN_PUBLISH_FAILED = "投递任务执行记录失败: ";

  // ===== GraphQL =====

  /** 内部子图收到不受支持的 HTTP 方法时返回 */
  static readonly GRAPHQL_POST_REQUIRED = "只支持 POST 请求";
  /** 子图请求参数校验失败时返回 */
  static readonly GRAPHQL_ARGUMENTS_INVALID = "GraphQL 查询参数无效";
  /** 无法从请求上下文解析已登录用户时返回 */
  static readonly GRAPHQL_LOGIN_REQUIRED = "用户未登录";
  /** 公开入口收到无法解析的查询文档时返回 */
  static readonly GRAPHQL_SYNTAX_INVALID = "GraphQL 查询语法无效";
  /** 统计类查询超过用户请求配额时返回 */
  static readonly GRAPHQL_RATE_LIMITED = "请求过于频繁，请稍后再试";
  /** 公开入口收到批量请求或非对象请求体时返回 */
  static readonly GRAPHQL_BODY_INVALID = "请求体必须是一个 GraphQL 对象";
  /** 查询体过大或操作名称未获发布时返回 */
  static readonly GRAPHQL_QUERY_NOT_ALLOWED =
    "GraphQL 查询超出大小限制或未登记";
  /** 请求文档包含多项操作或操作类型不受支持时返回 */
  static readonly GRAPHQL_OPERATION_INVALID =
    "请求必须包含一个已登记的只读操作";
  /** 遍历选择集达到深度或复杂度门限时返回 */
  static readonly GRAPHQL_COMPLEXITY_EXCEEDED =
    "GraphQL 查询超出深度或复杂度限制";
  /** 查询超过字段数或别名数配额时返回 */
  static readonly GRAPHQL_FIELDS_EXCEEDED = "GraphQL 查询字段或别名过多";
  /** 查询未使用登记操作对应的根字段时返回 */
  static readonly GRAPHQL_ROOT_MISMATCH = "GraphQL 根字段与操作清单不符";
  /** 查询引用缺失或循环片段时返回 */
  static readonly GRAPHQL_FRAGMENT_INVALID = "GraphQL 片段引用无效";
  /** 下游子图拒绝网关令牌时返回 */
  static readonly GRAPHQL_SUBGRAPH_AUTH_FAILED = "子图认证失败";
  /** 下游子图无法完成请求时返回 */
  static readonly GRAPHQL_SUBGRAPH_UNAVAILABLE = "服务繁忙，请稍后再试";
  /** 操作计数器的 Prometheus HELP 文案 */
  static readonly METRIC_HELP_GRAPHQL_OPERATIONS = "GraphQL 查询按执行结果计数";
  /** 操作耗时直方图的 Prometheus HELP 文案 */
  static readonly METRIC_HELP_GRAPHQL_DURATION = "GraphQL 查询耗时";

  // ===== gRPC =====

  /** 注册处理器时发现重复 RPC 路径的错误前缀 */
  static readonly GRPC_HANDLER_DUPLICATE_PREFIX =
    "gRPC handler 重复注册，路由冲突: ";
  /** 映射字段收到无法编码的值时的错误前缀 */
  static readonly GRPC_MAP_ENCODING_INVALID_PREFIX =
    "gRPC 编码失败：map 字段期望普通对象，但收到非对象类型 ";
  /** 消息字段收到无法编码的值时的错误前缀 */
  static readonly GRPC_MESSAGE_ENCODING_INVALID_PREFIX =
    "gRPC 编码失败：message 字段期望对象，但收到不匹配类型 ";
}
