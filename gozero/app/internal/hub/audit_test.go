package hub

import (
	"context"
	"database/sql"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"

	commontestkit "app/common/testkit"
	"app/model/realtimeConnections"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

type auditStoreFake struct {
	realtimeConnections.RealtimeConnectionsModel
	mu      sync.Mutex
	events  []AuditEvent
	writeCh chan int
}

func (s *auditStoreFake) WriteBatch(_ context.Context, events []AuditEvent) error {
	s.mu.Lock()
	s.events = append(s.events, events...)
	s.mu.Unlock()
	if s.writeCh != nil {
		select {
		case s.writeCh <- len(events):
		default:
		}
	}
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

// auditFailingStore 按脚本返回写入与过期标记错误的审计存储替身
type auditFailingStore struct {
	realtimeConnections.RealtimeConnectionsModel
	mu       sync.Mutex
	attempts int
	errs     []error
	markErr  error
}

// WriteBatch 按调用次序返回预设错误，序列用尽后返回成功
func (s *auditFailingStore) WriteBatch(context.Context, []AuditEvent) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.attempts++
	if s.attempts <= len(s.errs) {
		return s.errs[s.attempts-1]
	}
	return nil
}

// CloseInstanceConnections 返回成功，测试不关注启动清理
func (*auditFailingStore) CloseInstanceConnections(context.Context, string, time.Time) error {
	return nil
}

// MarkExpiredConnections 返回预设错误
func (s *auditFailingStore) MarkExpiredConnections(context.Context, time.Time) error {
	return s.markErr
}

// failingExecConn 建表与审计清理执行均返回错误的连接替身
type failingExecConn struct {
	sqlx.SqlConn
	err error
}

// ExecCtx 返回预设错误
func (c *failingExecConn) ExecCtx(context.Context, string, ...any) (sql.Result, error) {
	return nil, c.err
}

// TestAuditWriterValidationAndTruncation 覆盖参数校验、字段截断与关闭原因缺省分支
func TestAuditWriterValidationAndTruncation(t *testing.T) {
	var nilWriter *AuditWriter
	if nilWriter.RecordOpen(context.Background(), "ws", "c1", 7, "", "") {
		t.Fatal("nil writer 不应入队")
	}
	if nilWriter.RecordClose(context.Background(), "c1", "", time.Now()) {
		t.Fatal("nil writer 不应入队关闭事件")
	}
	if err := nilWriter.MarkExpiredConnections(context.Background()); err == nil {
		t.Fatal("nil writer 应返回未初始化错误")
	}

	emptyWriter := &AuditWriter{}
	if emptyWriter.RecordOpen(context.Background(), "ws", "c1", 7, "", "") {
		t.Fatal("缺少存储时不应入队")
	}
	if emptyWriter.RecordClose(context.Background(), "c1", "", time.Now()) {
		t.Fatal("缺少存储时不应入队关闭事件")
	}
	if err := emptyWriter.MarkExpiredConnections(context.Background()); err == nil {
		t.Fatal("缺少存储时应返回未初始化错误")
	}

	store := &auditStoreFake{}
	writer := NewAuditWriterWithStore(store, nil, "unit-test:8082")
	if writer.RecordOpen(context.Background(), "ws", "", 7, "", "") {
		t.Fatal("空连接标识不应入队")
	}
	if writer.RecordOpen(context.Background(), "ws", "c1", 0, "", "") {
		t.Fatal("非正用户 ID 不应入队")
	}
	if writer.RecordClose(context.Background(), "", "", time.Now()) {
		t.Fatal("空连接标识关闭事件不应入队")
	}
	connectedAt := time.Date(2026, 12, 19, 10, 0, 0, 0, time.UTC)
	if !writer.RecordOpen(context.Background(), "ws", "c1", 7, strings.Repeat("a", 70), strings.Repeat("b", 300)) {
		t.Fatal("合法建立事件应入队")
	}
	if !writer.RecordClose(context.Background(), "c1", "   ", connectedAt) {
		t.Fatal("空白关闭原因应回退默认值并入队")
	}
	if !writer.RecordClose(context.Background(), "c2", strings.Repeat("原", 40), connectedAt) {
		t.Fatal("超长关闭原因应截断并入队")
	}
	writer.Close()

	if len(store.events) != 3 {
		t.Fatalf("应写入 3 条审计事件，实际 %d", len(store.events))
	}
	if len(store.events[0].RemoteAddr) != 64 || len(store.events[0].UserAgent) != 255 {
		t.Fatalf("客户端信息未按长度截断: addr=%d agent=%d", len(store.events[0].RemoteAddr), len(store.events[0].UserAgent))
	}
	if store.events[1].CloseReason != "client_disconnect" {
		t.Fatalf("空白关闭原因未回退默认值: %q", store.events[1].CloseReason)
	}
	if len([]rune(store.events[2].CloseReason)) != 32 {
		t.Fatalf("关闭原因未按字符截断: %d", len([]rune(store.events[2].CloseReason)))
	}
}

// TestAuditWriterClosedAndQueueFullBranches 覆盖关闭后入队与队列写满超时分支
func TestAuditWriterClosedAndQueueFullBranches(t *testing.T) {
	writer := NewAuditWriterWithStore(&auditStoreFake{}, nil, "inst")
	writer.Close()
	writer.Close()
	if writer.RecordOpen(context.Background(), "ws", "c1", 7, "", "") {
		t.Fatal("关闭后不应继续入队")
	}

	fullWriter := &AuditWriter{store: &auditStoreFake{}, instanceID: "inst", queue: make(chan AuditEvent)}
	if fullWriter.RecordOpen(context.Background(), "ws", "c1", 7, "", "") {
		t.Fatal("队列写满时应在超时后返回失败")
	}
	loggedWriter := &AuditWriter{
		store: &auditStoreFake{}, instanceID: "inst", queue: make(chan AuditEvent),
		logger: commontestkit.NewTestLogger(t),
	}
	if loggedWriter.RecordOpen(context.Background(), "ws", "c2", 7, "", "") {
		t.Fatal("队列写满时应在超时后返回失败")
	}
}

// TestAuditWriterTickerAndBatchFlush 覆盖周期刷新与达到批量阈值立即刷新分支
func TestAuditWriterTickerAndBatchFlush(t *testing.T) {
	t.Run("周期刷新单条事件", func(t *testing.T) {
		store := &auditStoreFake{writeCh: make(chan int, 4)}
		writer := NewAuditWriterWithStore(store, nil, "inst")
		if !writer.RecordOpen(context.Background(), "ws", "c1", 7, "", "") {
			t.Fatal("事件应入队")
		}
		select {
		case <-store.writeCh:
		case <-time.After(time.Second):
			t.Fatal("周期刷新未触发")
		}
		writer.Close()
	})

	t.Run("达到批量阈值立即刷新", func(t *testing.T) {
		store := &auditStoreFake{writeCh: make(chan int, 8)}
		writer := NewAuditWriterWithStore(store, nil, "inst")
		for index := 0; index < 100; index++ {
			if !writer.RecordOpen(context.Background(), "ws", "c", 7, "", "") {
				t.Fatalf("第 %d 条事件应入队", index)
			}
		}
		select {
		case size := <-store.writeCh:
			if size != 100 {
				t.Fatalf("整批刷新条数不正确: %d", size)
			}
		case <-time.After(time.Second):
			t.Fatal("达到批量阈值未触发刷新")
		}
		writer.Close()
	})
}

// TestAuditWriterFlushRetryBranches 覆盖空批次、重试后成功与重试耗尽分支
func TestAuditWriterFlushRetryBranches(t *testing.T) {
	emptyWriter := &AuditWriter{}
	emptyWriter.flushUntilClosed(nil)

	store := &auditFailingStore{errs: []error{errors.New("fail-1"), errors.New("fail-2")}}
	writer := &AuditWriter{store: store, logger: commontestkit.NewTestLogger(t)}
	writer.flushUntilClosed([]AuditEvent{{ConnectionID: "c1"}})
	if store.attempts != 3 {
		t.Fatalf("失败两次后应第三次成功，实际尝试 %d 次", store.attempts)
	}

	exhausted := &auditFailingStore{errs: []error{errors.New("fail-1"), errors.New("fail-2"), errors.New("fail-3")}}
	(&AuditWriter{store: exhausted}).flushUntilClosed([]AuditEvent{{ConnectionID: "c2"}})
	if exhausted.attempts != 3 {
		t.Fatalf("重试耗尽应尝试 3 次，实际 %d 次", exhausted.attempts)
	}
}

// TestAuditWriterMarkExpiredAndHelpers 覆盖过期标记错误、实例标识回退与截断边界分支
func TestAuditWriterMarkExpiredAndHelpers(t *testing.T) {
	store := &auditFailingStore{markErr: errors.New("mark failed")}
	writer := &AuditWriter{store: store}
	if err := writer.MarkExpiredConnections(context.Background()); err == nil {
		t.Fatal("过期标记失败应返回错误")
	}

	if got := resolveInstanceID(8082, "  custom-instance  "); got != "custom-instance" {
		t.Fatalf("显式实例标识应去除首尾空白: %q", got)
	}
	if got := resolveInstanceID(8082, "   "); !strings.HasSuffix(got, ":8082") {
		t.Fatalf("缺省实例标识应回退 hostname:port: %q", got)
	}
	if got := truncateLogValue("短文本", 10); got != "短文本" {
		t.Fatalf("未超长不应截断: %q", got)
	}
	if got := truncateLogValue("一二三四五", 3); got != "一二三" {
		t.Fatalf("应按字符截断: %q", got)
	}

	conn := &failingExecConn{err: errors.New("startup cleanup failed")}
	audit := NewAuditWriter(conn, commontestkit.NewTestLogger(t), 8082, "inst")
	audit.Close()
	nilLoggerAudit := NewAuditWriter(conn, nil, 8082, "")
	nilLoggerAudit.Close()
}
