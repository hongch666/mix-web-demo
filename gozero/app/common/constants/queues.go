package constants

// MQ 队列名 — 跨服务消息队列，生产方与消费方必须保持一致
const (
	// ===== 日志队列 =====

	// API 请求日志队列，gozero 与 fastapi 生产、nestjs 攒批落库 MongoDB
	API_LOG_QUEUE = "api-log-queue"
	// 文章操作日志队列，gozero 生产、nestjs 攒批落库 MongoDB
	ARTICLE_LOG_QUEUE = "article-log-queue"

	// ===== 文章通知队列 =====

	// 文章发布后的粉丝通知队列
	ARTICLE_NOTIFY_QUEUE = "article-notify-queue"
	// 文章通知死信交换机
	ARTICLE_NOTIFY_DLX = "article-notify-dlx"
	// 文章通知死信队列
	ARTICLE_NOTIFY_DLQ = "article-notify-dead-letter-queue"
	// 文章通知死信路由键
	ARTICLE_NOTIFY_DLQ_ROUTING_KEY = "article-notify-dead-letter"

	// ===== 任务记录队列 =====

	// 任务执行记录队列，各服务生产、nestjs 消费落 MySQL
	TASK_RUN_RECORD_QUEUE = "task-record-queue"
)
