package hub

import (
	"context"
	"sync"
	"testing"
	"time"

	"app/model/realtimeConnections"
)

type auditStoreFake struct {
	realtimeConnections.RealtimeConnectionsModel
	mu     sync.Mutex
	events []AuditEvent
}

func (s *auditStoreFake) WriteBatch(_ context.Context, events []AuditEvent) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.events = append(s.events, events...)
	return nil
}

func (*auditStoreFake) CloseInstanceConnections(context.Context, string, time.Time) error {
	return nil
}

func (*auditStoreFake) MarkExpiredConnections(context.Context, time.Time) error {
	return nil
}

func TestAuditWriterFlushesConnectionOpenBeforeClose(t *testing.T) {
	store := &auditStoreFake{}
	writer := NewAuditWriterWithStore(store, nil, "unit-test:8082")
	connectedAt := time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
	canceledCtx, cancel := context.WithCancel(context.Background())
	cancel()
	if !writer.RecordOpen(canceledCtx, "ws", "ws-1", 7, "127.0.0.1", "test-agent") {
		t.Fatal("建立事件入队不应因调用方 context 取消而丢弃")
	}
	if !writer.RecordClose(canceledCtx, "ws-1", "client_disconnect", connectedAt) {
		t.Fatal("关闭事件入队不应因调用方 context 取消而丢弃")
	}
	writer.Close()

	if len(store.events) != 2 {
		t.Fatalf("应写入 open 与 close 两条记录，实际为 %d", len(store.events))
	}
	if !store.events[0].DisconnectedAt.IsZero() || store.events[1].DisconnectedAt.IsZero() {
		t.Fatalf("连接状态事件顺序不正确: %+v", store.events)
	}
	if store.events[1].CloseReason != "client_disconnect" {
		t.Fatalf("关闭原因未保留: %s", store.events[1].CloseReason)
	}
}
