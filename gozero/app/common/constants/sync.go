package constants

// 同步任务事件常量，队列消息字段与跨服务契约保持一致
const (
	// ===== 同步事件契约 =====

	// 同步事件消息契约版本
	SYNC_EVENT_SCHEMA_VERSION = 1
	// ES 同步事件目标标识
	SYNC_TARGET_ES = "es"
	// ES 同步事件资源名，固定文章
	SYNC_RESOURCE_ARTICLES = "articles"

	// ===== 同步变更类型 =====

	// 同步事件变更类型：新增
	SYNC_CHANGE_TYPE_INSERT = "insert"
	// 同步事件变更类型：更新
	SYNC_CHANGE_TYPE_UPDATE = "update"
)
