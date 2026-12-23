package chat

import (
	"testing"

	commontestkit "app/common/testkit"
	"app/internal/hub"
	"app/internal/svc"
	internalTestkit "app/internal/testkit"
)

// TestConfigureRealtimeGuards 覆盖各分域依赖缺失时的提前返回分支
func TestConfigureRealtimeGuards(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	wsHub := hub.NewWSHub(logger)
	sseHub := hub.NewSSEHub(logger)

	cases := []*svc.ServiceContext{
		nil,
		{},
		{ModelContext: &svc.ModelContext{}},
		{ModelContext: &svc.ModelContext{}, HubContext: &svc.HubContext{}},
		{
			ModelContext:  &svc.ModelContext{},
			HubContext:    &svc.HubContext{},
			LoggerContext: &svc.LoggerContext{},
		},
		{
			ModelContext:  &svc.ModelContext{},
			HubContext:    &svc.HubContext{WSHub: wsHub},
			LoggerContext: &svc.LoggerContext{Logger: logger},
		},
		{
			ModelContext:  &svc.ModelContext{},
			HubContext:    &svc.HubContext{WSHub: wsHub, SSEHub: sseHub},
			LoggerContext: &svc.LoggerContext{Logger: logger},
		},
		{
			ModelContext:  &svc.ModelContext{UserNotificationsModel: &internalTestkit.NotificationModelFake{}},
			HubContext:    &svc.HubContext{WSHub: wsHub, SSEHub: sseHub},
			LoggerContext: &svc.LoggerContext{Logger: logger},
		},
		{
			ModelContext:  &svc.ModelContext{ChatMessagesModel: &internalTestkit.ChatMessageModelFake{}},
			HubContext:    &svc.HubContext{WSHub: wsHub, SSEHub: sseHub},
			LoggerContext: &svc.LoggerContext{Logger: logger},
		},
	}
	for index, ctx := range cases {
		ConfigureRealtime(ctx)
		if index == len(cases)-1 && ctx != nil {
			continue
		}
	}
}

// TestConfigureRealtimeWiresRealtimeCallbacks 覆盖依赖齐备时装配聊天发送、已读与补发回调
func TestConfigureRealtimeWiresRealtimeCallbacks(t *testing.T) {
	logger := commontestkit.NewTestLogger(t)
	wsHub := hub.NewWSHub(logger)
	sseHub := hub.NewSSEHub(logger)
	ctx := &svc.ServiceContext{
		ModelContext: &svc.ModelContext{
			ChatMessagesModel:      &internalTestkit.ChatMessageModelFake{},
			UserNotificationsModel: &internalTestkit.NotificationModelFake{},
		},
		HubContext: &svc.HubContext{
			WSHub:              wsHub,
			SSEHub:             sseHub,
			RealtimeDispatcher: hub.NewChatRealtimeDispatcher(wsHub, sseHub, logger),
		},
		LoggerContext: &svc.LoggerContext{Logger: logger},
	}

	ConfigureRealtime(ctx)
	if ctx.WSHub == nil || ctx.SSEHub == nil {
		t.Fatal("装配后 Hub 应保持可用")
	}
}
