package mq

import "app/common/constants"

// ApiLogMessage API 请求日志消息，字段名与 NestJS 消费者约定保持一致
type ApiLogMessage struct {
	UserID         int64          `json:"userId"`         // 触发请求的用户ID
	Username       string         `json:"username"`       // 触发请求的用户名
	APIDescription string         `json:"apiDescription"` // 接口描述
	APIPath        string         `json:"apiPath"`        // 归一化后的接口路径
	APIMethod      string         `json:"apiMethod"`      // HTTP 方法
	QueryParams    map[string]any `json:"queryParams"`    // 查询参数
	PathParams     map[string]any `json:"pathParams"`     // 路径参数
	RequestBody    any            `json:"requestBody"`    // 脱敏后的请求体
	ResponseTime   int64          `json:"responseTime"`   // 接口耗时（毫秒）
}

// PublishApiLog 将 API 请求日志投递到 API 日志队列
func PublishApiLog(publisher *Publisher, message ApiLogMessage) error {
	return publisher.PublishJSON(constants.API_LOG_QUEUE, message)
}

// ArticleLogMessage 文章操作日志消息，字段名与 NestJS 消费者约定保持一致
type ArticleLogMessage struct {
	Action  string `json:"action"`  // 操作类型
	UserID  int64  `json:"userId"`  // 触发操作的用户ID
	Content any    `json:"content"` // 操作内容明细
	Msg     string `json:"msg"`     // 操作描述
}

// PublishArticleLog 将文章操作日志投递到文章日志队列
func PublishArticleLog(publisher *Publisher, message ArticleLogMessage) error {
	return publisher.PublishJSON(constants.ARTICLE_LOG_QUEUE, message)
}

// TaskRunRecordMessage 任务执行记录消息，字段名与 NestJS 消费者约定保持一致
type TaskRunRecordMessage struct {
	Service      string         `json:"service"`          // 上报服务名
	TaskName     string         `json:"taskName"`         // 任务名
	TriggerType  string         `json:"triggerType"`      // 触发方式：scheduled/manual
	Status       string         `json:"status"`           // 执行结果：success/failure
	StartedAt    string         `json:"startedAt"`        // 开始时间，RFC3339 格式
	FinishedAt   string         `json:"finishedAt"`       // 结束时间，RFC3339 格式
	DurationMs   int64          `json:"durationMs"`       // 执行耗时（毫秒）
	ErrorMessage string         `json:"errorMessage"`     // 失败原因摘要
	Detail       map[string]any `json:"detail,omitempty"` // 任务补充信息
}

// PublishTaskRunRecord 将任务执行记录投递到任务记录队列
func PublishTaskRunRecord(publisher *Publisher, message TaskRunRecordMessage) error {
	return publisher.PublishJSON(constants.TASK_RUN_RECORD_QUEUE, message)
}

// SyncEventMessage 跨服务同步增量事件消息，字段与 Spring 发布方契约保持一致
type SyncEventMessage struct {
	SchemaVersion   int     `json:"schema_version"`
	EventID         string  `json:"event_id"`
	Target          string  `json:"target"`
	Resource        string  `json:"resource"`
	ChangeType      string  `json:"change_type"`
	IDs             []int64 `json:"ids"`
	Action          string  `json:"action,omitempty"`
	TriggerUserID   int64   `json:"trigger_user_id,omitempty"`
	TriggerUsername string  `json:"trigger_username,omitempty"`
	OccurredAt      string  `json:"occurred_at"`
}
