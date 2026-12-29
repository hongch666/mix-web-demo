package hub

import (
	"context"
	"fmt"
	"os"
	"strings"
	"sync"
	"time"

	"app/common/constants"
	"app/common/utils"
	"app/model/realtimeConnections"

	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

type (
	// AuditEvent 保存一条连接打开或关闭审计记录
	AuditEvent = realtimeConnections.Event
	// AuditWriter 按单一队列顺序批量写入连接审计记录
	AuditWriter struct {
		store      realtimeConnections.RealtimeConnectionsModel
		logger     *utils.ZeroLogger
		instanceID string
		queue      chan AuditEvent
		done       chan struct{}
		mu         sync.Mutex
		isClosed   bool
	}
)

// NewAuditWriter 创建连接审计 writer，启动时先关闭本实例上次运行遗留的 open 记录
func NewAuditWriter(conn sqlx.SqlConn, logger *utils.ZeroLogger, port int, configuredInstanceID string) *AuditWriter {
	instanceID := resolveInstanceID(port, configuredInstanceID)
	store := realtimeConnections.NewRealtimeConnectionsModel(conn)
	ctx, cancel := context.WithTimeout(context.Background(), constants.DDLOperationTimeout)
	if err := store.CloseInstanceConnections(ctx, instanceID, time.Now()); err != nil && logger != nil {
		logger.Errorf(constants.REALTIME_AUDIT_STARTUP_CLEANUP_FAIL, err)
	}
	cancel()
	writer := &AuditWriter{
		store: store, logger: logger, instanceID: instanceID,
		queue: make(chan AuditEvent, constants.RealtimeAuditQueueSize),
		done:  make(chan struct{}),
	}
	utils.SafeGo(logger, "realtime-audit-writer", writer.run)
	return writer
}

// NewAuditWriterWithStore 创建测试可注入存储的审计 writer
func NewAuditWriterWithStore(store realtimeConnections.RealtimeConnectionsModel, logger *utils.ZeroLogger, instanceID string) *AuditWriter {
	writer := &AuditWriter{
		store: store, logger: logger, instanceID: instanceID,
		queue: make(chan AuditEvent, constants.RealtimeAuditQueueSize),
		done:  make(chan struct{}),
	}
	utils.SafeGo(logger, "realtime-audit-writer", writer.run)
	return writer
}

// RecordOpen 非阻塞记录连接建立事件，返回 false 表示队列关闭或已满
func (w *AuditWriter) RecordOpen(_ context.Context, connectionType, connectionID string, userID int64, remoteAddr, userAgent string) bool {
	if w == nil || w.store == nil || connectionID == "" || userID <= 0 {
		return false
	}
	return w.enqueue(AuditEvent{
		ConnectionID: connectionID, ConnectionType: connectionType, UserID: userID,
		InstanceID: w.instanceID, RemoteAddr: truncateLogValue(remoteAddr, 64),
		UserAgent: truncateLogValue(userAgent, 255), ConnectedAt: time.Now(),
	})
}

// RecordClose 记录连接关闭事件，并确保已入队的 open 记录先于 close 写入
func (w *AuditWriter) RecordClose(_ context.Context, connectionID, closeReason string, connectedAt time.Time) bool {
	if w == nil || w.store == nil || connectionID == "" {
		return false
	}
	closedAt := time.Now()
	if strings.TrimSpace(closeReason) == "" {
		closeReason = constants.CloseReasonClientDisconnect
	}
	return w.enqueue(AuditEvent{
		ConnectionID: connectionID, ConnectedAt: connectedAt,
		DisconnectedAt: closedAt, CloseReason: truncateLogValue(closeReason, 32),
	})
}

// MarkExpiredConnections 将超过阈值仍为 open 的连接标记为超时失效
func (w *AuditWriter) MarkExpiredConnections(ctx context.Context) error {
	if w == nil || w.store == nil {
		return fmt.Errorf("%s", constants.REALTIME_AUDIT_NOT_INITIALIZED_ERROR)
	}
	return w.store.MarkExpiredConnections(ctx, time.Now().Add(-constants.RealtimeAuditStaleAfter))
}

// enqueue 将审计事件写入有界队列，不因调用方 context 取消而丢弃审计记录
func (w *AuditWriter) enqueue(event AuditEvent) bool {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.isClosed {
		return false
	}
	timer := time.NewTimer(constants.RealtimeAuditEnqueueTimeout)
	defer timer.Stop()
	select {
	case w.queue <- event:
		return true
	case <-timer.C:
		w.logWarning(constants.REALTIME_AUDIT_QUEUE_FULL_WARNING)
	}
	return false
}

// run 定时批量消费审计队列并刷新到数据库
func (w *AuditWriter) run() {
	defer close(w.done)
	ticker := time.NewTicker(constants.RealtimeAuditFlushInterval)
	defer ticker.Stop()
	batch := make([]AuditEvent, 0, constants.RealtimeAuditBatchSize)
	for {
		select {
		case event, ok := <-w.queue:
			if !ok {
				w.flushUntilClosed(batch)
				return
			}
			batch = append(batch, event)
			if len(batch) >= constants.RealtimeAuditBatchSize {
				w.flushUntilClosed(batch)
				batch = batch[:0]
			}
		case <-ticker.C:
			if len(batch) > 0 {
				w.flushUntilClosed(batch)
				batch = batch[:0]
			}
		}
	}
}

// Close 停止接收新审计事件并等待队列中的记录刷新完成
func (w *AuditWriter) Close() {
	if w == nil {
		return
	}
	w.mu.Lock()
	if !w.isClosed {
		w.isClosed = true
		close(w.queue)
	}
	w.mu.Unlock()
	<-w.done
}

// flushUntilClosed 带有限重试地把一批审计事件写入数据库
func (w *AuditWriter) flushUntilClosed(events []AuditEvent) {
	if len(events) == 0 {
		return
	}
	for attempt := 0; attempt < constants.RealtimeAuditMaxFlushRetries; attempt++ {
		ctx, cancel := context.WithTimeout(context.Background(), constants.DDLOperationTimeout)
		err := w.store.WriteBatch(ctx, events)
		cancel()
		if err == nil {
			return
		}
		w.logError(fmt.Sprintf(constants.REALTIME_AUDIT_FLUSH_FAIL, err))
		if attempt+1 < constants.RealtimeAuditMaxFlushRetries {
			time.Sleep(constants.RealtimeAuditRetryInterval)
		}
	}
}

// logWarning 记录审计队列繁忙告警
func (w *AuditWriter) logWarning(message string) {
	if w.logger != nil {
		w.logger.Warning(message)
	}
}

// logError 记录审计写入错误
func (w *AuditWriter) logError(message string) {
	if w.logger != nil {
		w.logger.Error(message)
	}
}

// resolveInstanceID 优先使用配置的实例标识，缺省回退为 hostname:port
func resolveInstanceID(port int, configured string) string {
	if value := strings.TrimSpace(configured); value != "" {
		return value
	}
	hostname, err := os.Hostname()
	if err != nil || hostname == "" {
		hostname = "unknown"
	}
	return fmt.Sprintf("%s:%d", hostname, port)
}

// truncateLogValue 按字符数截断审计字段，避免超出表字段长度
func truncateLogValue(value string, maxLength int) string {
	characters := []rune(value)
	if len(characters) <= maxLength {
		return value
	}
	return string(characters[:maxLength])
}
