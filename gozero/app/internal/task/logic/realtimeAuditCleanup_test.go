package logic

import (
	"context"
	"testing"

	"app/internal/hub"
	"app/internal/svc"
)

// TestCleanupExpiredConnectionsSkipsMissingAudit 校验缺少审计写入器时安全跳过清理
func TestCleanupExpiredConnectionsSkipsMissingAudit(t *testing.T) {
	cases := []*svc.ServiceContext{
		nil,
		{},
		{HubContext: &svc.HubContext{}},
	}
	for _, svcCtx := range cases {
		if err := CleanupExpiredConnections(context.Background(), svcCtx); err != nil {
			t.Fatalf("缺少审计组件时不应报错: %v", err)
		}
	}
}

// TestCleanupExpiredConnectionsReturnsWriterError 校验审计写入器未初始化时向上返回错误
func TestCleanupExpiredConnectionsReturnsWriterError(t *testing.T) {
	svcCtx := &svc.ServiceContext{HubContext: &svc.HubContext{RealtimeAudit: &hub.AuditWriter{}}}
	if err := CleanupExpiredConnections(context.Background(), svcCtx); err == nil {
		t.Fatal("审计写入器未初始化时应返回错误")
	}
}
