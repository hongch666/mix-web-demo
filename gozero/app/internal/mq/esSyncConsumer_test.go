package mq

import (
	"context"
	"encoding/json"
	"errors"
	"testing"

	"app/common/constants"
	commonmq "app/common/mq"
	"app/internal/svc"
)

func validESSyncBody(t *testing.T) []byte {
	t.Helper()
	body, err := json.Marshal(commonmq.SyncEventMessage{
		SchemaVersion: constants.SYNC_EVENT_SCHEMA_VERSION,
		EventID:       "evt-1",
		Target:        constants.SYNC_TARGET_ES,
		Resource:      constants.SYNC_RESOURCE_ARTICLES,
		ChangeType:    constants.SYNC_CHANGE_TYPE_UPDATE,
		IDs:           []int64{7, 9},
		OccurredAt:    "2026-12-19T16:49:28.638",
	})
	if err != nil {
		t.Fatalf("构造测试消息失败: %v", err)
	}
	return body
}

// TestStartESSyncConsumerIgnoresInvalidContext 校验上下文缺失时安全跳过同步消费者启动
func TestStartESSyncConsumerIgnoresInvalidContext(t *testing.T) {
	StartESSyncConsumer(nil)
	StartESSyncConsumer(&svc.ServiceContext{})
}

// TestParseESSyncEvent 校验 JSON 消息解析成功与非法载荷失败
func TestParseESSyncEvent(t *testing.T) {
	event, err := parseESSyncEvent(validESSyncBody(t))
	if err != nil || event.EventID != "evt-1" || len(event.IDs) != 2 {
		t.Fatalf("解析合法事件失败: event=%+v err=%v", event, err)
	}
	if _, err := parseESSyncEvent([]byte("not-json")); err == nil {
		t.Fatal("非法 JSON 应返回错误")
	}
}

// TestValidateESSyncEvent 校验事件目标、版本、资源、变更类型、主键和时间字段约束
func TestValidateESSyncEvent(t *testing.T) {
	valid := &commonmq.SyncEventMessage{
		SchemaVersion: constants.SYNC_EVENT_SCHEMA_VERSION,
		EventID:       "evt-1",
		Target:        constants.SYNC_TARGET_ES,
		Resource:      constants.SYNC_RESOURCE_ARTICLES,
		ChangeType:    constants.SYNC_CHANGE_TYPE_DELETE,
		IDs:           []int64{1},
		OccurredAt:    "2026-12-19T16:49:28.638",
	}
	if err := validateESSyncEvent(valid); err != nil {
		t.Fatalf("合法事件校验失败: %v", err)
	}
	cases := []struct {
		name   string
		mutate func(*commonmq.SyncEventMessage)
	}{
		{name: "空事件", mutate: nil},
		{name: "版本不支持", mutate: func(event *commonmq.SyncEventMessage) { event.SchemaVersion = 2 }},
		{name: "缺少事件 ID", mutate: func(event *commonmq.SyncEventMessage) { event.EventID = "" }},
		{name: "目标不是 ES", mutate: func(event *commonmq.SyncEventMessage) { event.Target = "vector" }},
		{name: "资源不是文章", mutate: func(event *commonmq.SyncEventMessage) { event.Resource = "user" }},
		{name: "变更类型非法", mutate: func(event *commonmq.SyncEventMessage) { event.ChangeType = "unknown" }},
		{name: "主键为空", mutate: func(event *commonmq.SyncEventMessage) { event.IDs = nil }},
		{name: "主键非正数", mutate: func(event *commonmq.SyncEventMessage) { event.IDs = []int64{0} }},
		{name: "缺少发生时间", mutate: func(event *commonmq.SyncEventMessage) { event.OccurredAt = "" }},
	}
	for _, test := range cases {
		t.Run(test.name, func(t *testing.T) {
			var event *commonmq.SyncEventMessage
			if test.mutate != nil {
				copyEvent := *valid
				test.mutate(&copyEvent)
				event = &copyEvent
			}
			if err := validateESSyncEvent(event); err == nil || err.Error() != constants.ES_SYNC_EVENT_INVALID_ERROR {
				t.Fatalf("非法事件应返回校验错误: %v", err)
			}
		})
	}
}

// TestHandleESSyncMessageDispatchesAndHandlesErrors 校验合法消息调用精确同步、非法消息丢弃、同步失败可重试
func TestHandleESSyncMessageDispatchesAndHandlesErrors(t *testing.T) {
	original := syncArticleESChangesFunc
	t.Cleanup(func() { syncArticleESChangesFunc = original })

	var gotChangeType string
	var gotIDs []int64
	callCount := 0
	syncArticleESChangesFunc = func(_ context.Context, _ *svc.ServiceContext, changeType string, ids []int64) error {
		callCount++
		gotChangeType = changeType
		gotIDs = ids
		return nil
	}
	discard, err := handleESSyncMessage(context.Background(), nil, validESSyncBody(t))
	if err != nil || discard || callCount != 1 ||
		gotChangeType != constants.SYNC_CHANGE_TYPE_UPDATE || len(gotIDs) != 2 || gotIDs[0] != 7 || gotIDs[1] != 9 {
		t.Fatalf("合法消息处理不正确: discard=%v err=%v changeType=%q ids=%v", discard, err, gotChangeType, gotIDs)
	}

	discard, err = handleESSyncMessage(context.Background(), nil, []byte("not-json"))
	if err == nil || !discard {
		t.Fatalf("非法 JSON 应丢弃: discard=%v err=%v", discard, err)
	}
	invalidBody, _ := json.Marshal(commonmq.SyncEventMessage{Target: "vector"})
	discard, err = handleESSyncMessage(context.Background(), nil, invalidBody)
	if err == nil || !discard {
		t.Fatalf("契约非法事件应丢弃: discard=%v err=%v", discard, err)
	}

	syncArticleESChangesFunc = func(context.Context, *svc.ServiceContext, string, []int64) error {
		return errors.New("es failed")
	}
	discard, err = handleESSyncMessage(context.Background(), nil, validESSyncBody(t))
	if err == nil || discard {
		t.Fatalf("同步失败应允许重试而不是丢弃: discard=%v err=%v", discard, err)
	}
}
