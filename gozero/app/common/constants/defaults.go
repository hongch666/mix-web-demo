package constants

import "time"

// ===== 日期时间格式常量 =====

const (
	// DateTimeFormat 用于日志输出、ES 索引、API 响应等场景的标准日期时间格式
	DateTimeFormat = "2006-01-02 15:04:05"
	// EmptyTraceID 用于无活动链路上下文的日志
	EmptyTraceID = "-"
	// TraceLogFormat 统一文件日志中的 Trace ID 字段格式
	TraceLogFormat = "%s - %s - trace_id=%s - %s\n"
	// TraceLogFormatNoTime 不写时间戳的文件日志格式，用于容器部署（时间由 Loki 采集侧提供）
	TraceLogFormatNoTime = "%s - trace_id=%s - %s\n"
)

// ===== 配置默认值类 — 锁过期时间等 =====

const (
	// 搜索增强控制，召回放大档位：浅页按该粒度向上取整召回，使同一档位内各页共享同一候选集，归一化分母因此保持一致，跨页 FinalScore 可比较
	SEARCH_RECALL_STEP_SIZE = 100
	// 召回放大上限：page*size 超出该值时退化为窗口内重排，避免深分页拖垮 ES 与增强服务
	SEARCH_RECALL_MAX_SIZE = 200
	// 向量增强候选上限，需不小于召回放大上限，否则未参与增强的候选会缺失语义分
	SEARCH_VECTOR_CANDIDATE_LIMIT = 200
	// 图谱增强候选上限，需不小于召回放大上限
	SEARCH_GRAPH_CANDIDATE_LIMIT = 200
	// 单次搜索允许并入的图谱扩召回文章条数上限，需与 FastAPI 侧 GRAPH_RECALL_LIMIT 对齐
	SEARCH_GRAPH_RECALL_MAX = 10
	// 搜索结果 L1 本地缓存有效期，覆盖连续点击与快速翻页的相同查询
	SEARCH_RESULT_CACHE_LOCAL_TTL = 10 * time.Second
	// 搜索结果 L2 Redis 缓存有效期，供多实例复用，过期后重新检索
	SEARCH_RESULT_CACHE_REDIS_TTL = 30 * time.Second
	// 允许写入搜索结果缓存的单页条数上限，响应体过大的深分页不进入缓存
	SEARCH_RESULT_CACHE_MAX_SIZE = 20
	// 搜索算法配置 L1 本地缓存有效期，脚本、权重与参数名映射变更频率低，按此周期回源刷新
	SEARCH_CONFIG_CACHE_LOCAL_TTL = 5 * time.Minute
	// 搜索算法配置 L2 Redis 缓存有效期，供多实例复用并减少跨实例回源
	SEARCH_CONFIG_CACHE_REDIS_TTL = 24 * time.Hour
)

// 搜索统计回填指标，顺序与检索时并行拉取的顺序一一对应，作为 SEARCH_STATS_FILL_DEGRADE_LOG 的 metrics 字段使用，新增回填指标时同步追加，模型层按下标与回填结果对应
var SEARCH_STATS_FILL_METRICS = []string{
	"views", "likes", "collects", "author_follows", "comment_scores",
}

// ===== 多级缓存默认值 =====

const (
	// L1 本地缓存默认有效期，多级缓存未显式配置时使用，跨实例的本地值最多滞后该时长
	CACHE_LOCAL_TTL = time.Minute
	// L2 Redis 缓存默认有效期，多级缓存未显式配置时使用，取比 L1 更长的有效期以减少跨实例回源
	CACHE_REDIS_TTL = 5 * time.Minute
	// L1 本地缓存默认最大条目数，超出后淘汰最早写入的条目
	CACHE_LOCAL_MAX_ENTRIES = 128
)

// ===== WebSocket 相关默认值 =====

const (
	// WebSocket 读缓冲区大小（字节）
	WebSocketReadLimit = 64 * 1024
	// 单条聊天内容最多允许的 Unicode 字符数
	WebSocketMessageMaxRunes = 8000
	// WebSocket 发送数据库操作超时
	WebSocketSendTimeout = 5 * time.Second
	// 聊天幂等键的最大长度
	ClientMessageIDMaxLength = 64
	// 单用户允许建立的实时连接数量上限
	RealtimeMaxConnectionsPerUser = 20
	// 单次聊天或通知补发批次的最大条数
	RealtimeSyncBatchSize = 100
	// 连接审计 writer 的有界队列容量
	RealtimeAuditQueueSize = 1024
	// 连接审计单批最大写入条数
	RealtimeAuditBatchSize = 100
	// 连接审计批次刷新间隔
	RealtimeAuditFlushInterval = 100 * time.Millisecond
	// 连接审计队列写入等待上限
	RealtimeAuditEnqueueTimeout = 100 * time.Millisecond
	// 连接审计数据库写入失败重试次数
	RealtimeAuditMaxFlushRetries = 3
	// 连接审计数据库写入失败重试间隔
	RealtimeAuditRetryInterval = 250 * time.Millisecond
	// 超过此时间仍 open 的连接将被标记为 assumed_dead
	RealtimeAuditStaleAfter = 90 * time.Minute
	// 单次向 Spring 查询关注作者粉丝的批次数量
	NOTIFICATION_FOLLOWER_BATCH_SIZE = 500
	// RabbitMQ 通知消费者的后台任务标识
	NOTIFICATION_EVENT_CONSUMER_NAME = "notification-event-consumer"
	// RabbitMQ ES 同步消费者的后台任务标识
	ES_SYNC_CONSUMER_NAME = "es-sync-consumer"
	// 通知列表接口的默认分页条数
	NOTIFICATION_DEFAULT_PAGE_SIZE = 20
	// WebSocket 发送通道缓冲区大小
	WebSocketSendBufferSize = 256
	// WebSocket 服务端主动 ping 间隔
	WebSocketPingInterval = 30 * time.Second
	// WebSocket 等待客户端 pong 的最大时长
	WebSocketPongWait = 60 * time.Second
	// WebSocket 单次写操作超时
	WebSocketWriteWait = 10 * time.Second
	// WebSocket 已读回执数据库操作超时
	WebSocketReadReceiptTimeout = 5 * time.Second
	// 单连接已读回执异步任务的并发上限，超出时丢弃当前帧防止堆积协程
	WebSocketAsyncTaskLimit = 4
	// 单连接补发同步异步任务的独立并发槽位上限，与已读回执槽位隔离避免补发占满回执
	WebSocketSyncTaskLimit = 2
)

// ===== SSE 相关默认值 =====

const (
	// SSE 发送通道缓冲区大小
	SSESendBufferSize = 256
	// SSE 心跳间隔
	SSEHeartbeatInterval = 30 * time.Second
)

// ===== Elasticsearch 相关默认值 =====

const (
	// ES 最大重试次数
	ESMaxRetries = 3
	// ES 健康检查间隔
	ESHealthcheckInterval = 10 * time.Second
	// ES 启动超时
	ESHealthcheckTimeoutStartup = 5 * time.Second
)

// ===== RabbitMQ / 消息队列相关默认值 =====

const (
	// ES 同步批次间延迟
	ESSyncBatchDelay = 200 * time.Millisecond
)

// ===== Nacos 相关默认值 =====

const (
	// Nacos 客户端超时（毫秒）
	NacosClientTimeoutMs = 5000
	// Nacos 实例注册最大尝试次数
	NacosRegisterRetries = 5
	// Nacos 实例后台补注册最大尝试次数
	NacosRegisterBackgroundRetries = 15
	// Nacos 实例注册重试间隔
	NacosRegisterRetryInterval = 2 * time.Second
	// Nacos 后台补注册任务名，用于异常日志标识
	NacosRegisterTaskName = "nacos-register"
	// Nacos SDK 缓存目录名
	NacosCacheDirName = "cache"
	// Nacos SDK 日志目录名
	NacosLogDirName = "log"
	// Nacos SDK 目录不可写时的临时目录名
	NacosTempDirName = "nacos"
)

// ===== 数据库连接超时 =====

const (
	// Redis 连接超时
	RedisConnectTimeout = 5 * time.Second
	// DDL 执行超时（如建表）
	DDLOperationTimeout = 10 * time.Second

	// ===== 定时任务 =====

	// ES 同步定时任务的名称，用作监控指标与日志标签
	TASK_ES_SYNC_NAME = "es-sync"
	// 任务执行记录的触发方式：定时调度
	TASK_TRIGGER_SCHEDULED = "scheduled"
	// 任务执行记录的触发方式：手动触发
	TASK_TRIGGER_MANUAL = "manual"
	// 定时任务链路追踪 span 名称前缀
	TASK_SPAN_PREFIX = "job:"
	// 分布式锁被占用时等待重试的间隔
	LOCK_WAIT_INTERVAL = 100 * time.Millisecond
	// 手动触发任务等待分布式锁（含进程内锁）的最长时间
	LOCK_TASK_MANUAL_WAIT_TIMEOUT = 30 * time.Second
	// MQ 精确同步事件获取 ES 分布式锁的最长等待时间，超时快速失败交由 MQ 重投
	LOCK_EVENT_SYNC_WAIT_TIMEOUT = time.Second
	// 手动任务持锁后单次业务执行的最长超时时间
	LOCK_TASK_MANUAL_EXEC_TIMEOUT = 30 * time.Minute
	// 分布式锁心跳续期间隔上限（实际间隔取 lockExpire/3 与该值的较小者）
	LOCK_TASK_HEARTBEAT_INTERVAL = 10 * time.Second
	// 释放分布式锁时的独立操作超时时间，避免上下文已取消导致锁无法释放
	LOCK_TASK_UNLOCK_TIMEOUT = 5 * time.Second
	// 手动任务后台执行器的默认最大并发槽位数
	MANUAL_TASK_MAX_CONCURRENT = 4
	// 服务停机时等待在途手动任务完成的最长时间
	MANUAL_TASK_DRAIN_TIMEOUT = 15 * time.Second

	// ===== 数据同步变更类型 =====

	// ES 文章的删除变更类型，其余类型统一按写入处理
	SYNC_CHANGE_TYPE_DELETE = "delete"
)

// 敏感字段掩码
const SENSITIVE_FIELD_MASK = "******"
