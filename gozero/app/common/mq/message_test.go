package mq

import (
	"encoding/json"
	"testing"

	"app/common/constants"
)

// 验证三类消息投递使用各自队列并保持与消费端约定的 JSON 字段名
func TestPublishMessagesUseExpectedQueueAndFields(t *testing.T) {
	fake := &fakePublisher{}
	publisher := &Publisher{publisher: fake}

	if err := PublishApiLog(publisher, ApiLogMessage{UserID: 7, Username: "alice", APIPath: "/search", APIMethod: "GET"}); err != nil {
		t.Fatalf("投递 API 日志失败: %v", err)
	}
	if err := PublishArticleLog(publisher, ArticleLogMessage{Action: "search", UserID: 7, Content: map[string]any{"keyword": "redis"}, Msg: "搜索"}); err != nil {
		t.Fatalf("投递文章日志失败: %v", err)
	}
	if err := PublishTaskRunRecord(publisher, TaskRunRecordMessage{Service: "gozero", TaskName: "es-sync", TriggerType: "scheduled", Status: "success"}); err != nil {
		t.Fatalf("投递任务记录失败: %v", err)
	}

	if len(fake.calls) != 3 {
		t.Fatalf("Publish 调用次数 = %d", len(fake.calls))
	}
	expectedQueues := []string{
		constants.API_LOG_QUEUE,
		constants.ARTICLE_LOG_QUEUE,
		constants.TASK_RUN_RECORD_QUEUE,
	}
	expectedFields := []string{"userId", "action", "service"}
	for index, call := range fake.calls {
		if len(call.routingKeys) != 1 || call.routingKeys[0] != expectedQueues[index] {
			t.Fatalf("第 %d 条消息 routingKeys = %v", index, call.routingKeys)
		}
		var payload map[string]any
		if err := json.Unmarshal(call.data, &payload); err != nil {
			t.Fatalf("第 %d 条消息不是合法 JSON: %v", index, err)
		}
		if _, ok := payload[expectedFields[index]]; !ok {
			t.Fatalf("第 %d 条消息缺少字段 %s: %v", index, expectedFields[index], payload)
		}
	}
}
