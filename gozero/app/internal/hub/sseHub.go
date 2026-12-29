package hub

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"
	"app/internal/types"
)

// SSE客户端
type SSEClient struct {
	UserID       int64
	ConnectionID string
	SendCh       chan any
	CloseCh      chan bool
}

// SSE中心管理
type SSEHubManager struct {
	clients      map[int64]map[string]*SSEClient // userID -> connectionID -> SSEClient
	mu           sync.RWMutex
	active       sync.WaitGroup
	closing      bool
	initialState SSEInitialStateCallback
	replay       SSEReplayCallback
	audit        *AuditWriter
	*utils.ZeroLogger
}

// closeSSEAudit 使用不随请求取消的上下文上报连接关闭，避免断连时审计记录被丢弃
func closeSSEAudit(ctx context.Context, writer *AuditWriter, auditOpen bool, connectionID string, reason *string, connectedAt time.Time) {
	if auditOpen && writer != nil && reason != nil {
		if strings.TrimSpace(*reason) == "" {
			*reason = constants.CloseReasonClientDisconnect
		}
		writer.RecordClose(context.WithoutCancel(ctx), connectionID, *reason, connectedAt)
	}
}

// SSEInitialStateCallback 创建 SSE 首帧中的未读计数与游标基线
type SSEInitialStateCallback func(context.Context, int64) (types.ChatSSEMessage, error)

// SSEReplayResult 描述 SSE 单页补发的帧、游标与分页状态
type SSEReplayResult struct {
	Frames              []types.ChatSSEMessage
	NextChatSeq         uint64
	NextNotificationSeq uint64
	HasMore             bool
}

// SSEReplayCallback 按双游标查询一页 SSE 补发帧
type SSEReplayCallback func(context.Context, int64, uint64, uint64) (SSEReplayResult, error)

// NewSSEHub 创建 SSE 中心管理器并初始化空的客户端连接表
func NewSSEHub(logger *utils.ZeroLogger) *SSEHubManager {
	return &SSEHubManager{
		clients:    make(map[int64]map[string]*SSEClient),
		ZeroLogger: logger,
	}
}

// ConfigureRealtime 在服务装配阶段注入 SSE 初始状态与补发查询
func (hub *SSEHubManager) ConfigureRealtime(initialState SSEInitialStateCallback, replay SSEReplayCallback) {
	hub.initialState = initialState
	hub.replay = replay
}

// ConfigureAudit 在服务装配阶段注入连接审计 writer
func (hub *SSEHubManager) ConfigureAudit(writer *AuditWriter) {
	hub.audit = writer
}

// CanAcceptConnection 判断用户是否仍可建立一条新的 SSE 连接
func (hub *SSEHubManager) CanAcceptConnection(userID int64) bool {
	if hub == nil {
		return true
	}
	hub.mu.RLock()
	defer hub.mu.RUnlock()
	return len(hub.clients[userID]) < constants.RealtimeMaxConnectionsPerUser
}

// CloseAll 关闭当前实例的全部 SSE 连接并等待连接处理器退出
func (hub *SSEHubManager) CloseAll() {
	hub.mu.Lock()
	hub.closing = true
	clients := make([]*SSEClient, 0)
	for _, userClients := range hub.clients {
		for _, client := range userClients {
			clients = append(clients, client)
		}
	}
	hub.mu.Unlock()
	for _, client := range clients {
		if client == nil || client.CloseCh == nil {
			continue
		}
		select {
		case client.CloseCh <- true:
		default:
		}
	}
	done := make(chan struct{})
	utils.SafeGo(hub.ZeroLogger, "sse-close-wait", func() {
		defer close(done)
		hub.active.Wait()
	})
	timer := time.NewTimer(constants.RealtimeConnectionCloseWaitTimeout)
	defer timer.Stop()
	select {
	case <-done:
	case <-timer.C:
		if hub.ZeroLogger != nil {
			hub.ZeroLogger.Warning(constants.SSE_CLOSE_WAIT_TIMEOUT_WARNING)
		}
	}
}

// RegisterClient 注册SSE客户端，hub 是跨请求单例，日志所需链路只能由调用点传入，因此这里显式接收 context
func (hub *SSEHubManager) RegisterClient(ctx context.Context, userID int64, connectionID string, sendCh chan any, closeCh chan bool) bool {
	if connectionID == "" {
		return false
	}

	hub.mu.Lock()
	defer hub.mu.Unlock()

	if hub.closing {
		return false
	}
	if _, ok := hub.clients[userID]; !ok {
		hub.clients[userID] = make(map[string]*SSEClient)
	}
	if _, exists := hub.clients[userID][connectionID]; exists {
		return false
	}
	if len(hub.clients[userID]) >= constants.RealtimeMaxConnectionsPerUser {
		return false
	}

	hub.clients[userID][connectionID] = &SSEClient{
		UserID:       userID,
		ConnectionID: connectionID,
		SendCh:       sendCh,
		CloseCh:      closeCh,
	}
	hub.active.Add(1)
	if hub.ZeroLogger != nil {
		hub.ZeroLogger.WithContext(ctx).Info(constants.SSE_REGISTER_SUCCESS_MESSAGE)
	}
	return true
}

// UnregisterClient 注销SSE客户端，通过 connectionID 进行身份校验，防止旧连接的 defer 误关闭新连接
func (hub *SSEHubManager) UnregisterClient(ctx context.Context, userID int64, connectionID string) {
	if connectionID == "" {
		return
	}

	hub.mu.Lock()
	clients, ok := hub.clients[userID]
	if !ok {
		hub.mu.Unlock()
		return
	}
	if _, exists := clients[connectionID]; !exists {
		hub.mu.Unlock()
		return
	}
	delete(clients, connectionID)
	if len(clients) == 0 {
		delete(hub.clients, userID)
	}
	hub.mu.Unlock()
	hub.active.Done()
	if hub.ZeroLogger != nil {
		hub.ZeroLogger.WithContext(ctx).Info(constants.SSE_UNREGISTER_SUCCESS_MESSAGE)
	}
}

// SendNotificationToUser 发送通知给特定用户，ctx 由触发本次推送的链路（请求、定时任务或 MQ 消费）提供，日志据此关联 trace_id
func (hub *SSEHubManager) SendNotificationToUser(ctx context.Context, userID int64, notification *types.ChatSSEMessage) {
	logger := hub.ZeroLogger
	if logger != nil {
		logger = logger.WithContext(ctx)
	}

	if notification == nil {
		if logger != nil {
			logger.Warning(constants.SSE_SEND_EMPTY_WARNING_MESSAGE)
		}
		return
	}

	hub.mu.RLock()
	registered := hub.clients[userID]
	clients := make([]*SSEClient, 0, len(registered))
	for _, client := range registered {
		clients = append(clients, client)
	}
	hub.mu.RUnlock()

	if len(clients) == 0 {
		return
	}

	var sentAny bool
	for _, client := range clients {
		if client == nil {
			continue
		}

		select {
		case client.SendCh <- notification:
			sentAny = true
		default:
			if logger != nil {
				logger.Warning(constants.SSE_SEND_FAIL_WARNING_MESSAGE)
			}
		}
	}

	if sentAny && logger != nil {
		logger.Info(constants.SSE_SEND_SUCCESS_MESSAGE)
	}
}

// BroadcastNotification 广播通知给所有客户端
func (hub *SSEHubManager) BroadcastNotification(ctx context.Context, notification any) {
	logger := hub.ZeroLogger
	if logger != nil {
		logger = logger.WithContext(ctx)
	}

	hub.mu.RLock()
	defer hub.mu.RUnlock()

	for _, userClients := range hub.clients {
		for _, client := range userClients {
			if client == nil {
				continue
			}

			select {
			case client.SendCh <- notification:
				if logger != nil {
					logger.Debug(constants.SSE_BROADCAST_SUCCESS_MESSAGE)
				}
			default:
				if logger != nil {
					logger.Warning(constants.SSE_BROADCAST_FAIL_WARNING_MESSAGE)
				}
			}
		}
	}
}

// HandleConnection 处理 SSE 连接的完整生命周期，包括：注册客户端、发送初始化消息、事件循环（心跳+消息分发），Handler 层只需调用此方法，无需关心 SSE 协议细节
func (hub *SSEHubManager) HandleConnection(w http.ResponseWriter, r *http.Request, userID int64, cursors ...*uint64) {
	connectionID := NewConnectionID("sse")
	sendCh := make(chan any, constants.SSESendBufferSize)
	// 关闭信号使用缓冲通道，慢客户端返回事件循环时可立即收到服务关闭通知
	closeCh := make(chan bool, 1)

	// 注册客户端，SSE 长连接期间请求上下文始终有效，日志可正常关联链路
	if !hub.RegisterClient(r.Context(), userID, connectionID, sendCh, closeCh) {
		utils.HandleError(w, exceptions.NewBusinessErrorSame(constants.HttpTooManyRequests, constants.REALTIME_CONNECTION_LIMIT_ERROR))
		return
	}
	// 设置 SSE 响应头
	w.Header().Set(constants.HeaderContentType, "text/event-stream")
	w.Header().Set(constants.HeaderCacheControl, "no-cache")
	w.Header().Set(constants.HeaderConnection, "keep-alive")
	w.Header().Set(constants.HeaderXAccelBuffering, "no")
	// 传入 connectionID 作为身份标识，防止旧连接的 defer 误关闭新连接
	defer hub.UnregisterClient(r.Context(), userID, connectionID)
	connectedAt := time.Now()
	auditOpen := false
	if hub.audit != nil {
		auditOpen = hub.audit.RecordOpen(context.WithoutCancel(r.Context()), "sse", connectionID, userID, utils.ResolveClientIP(r), r.UserAgent())
	}
	closeReason := constants.CloseReasonClientDisconnect
	defer closeSSEAudit(r.Context(), hub.audit, auditOpen, connectionID, &closeReason, connectedAt)

	// 发送包含真实未读数与当前游标基线的初始化帧
	initMessage := types.ChatSSEMessage{Type: constants.RealtimeConnectedFrameType, UserId: userID, UnreadCounts: make(map[int64]int64)}
	if hub.initialState != nil {
		state, err := hub.initialState(r.Context(), userID)
		if err != nil {
			closeReason = constants.CloseReasonServerInitializationError
			if hub.ZeroLogger != nil {
				hub.ZeroLogger.WithContext(r.Context()).Error(fmt.Sprintf(constants.SSE_INIT_MESSAGE_SEND_FAIL, err))
			}
			return
		}
		initMessage = state
		initMessage.Type = constants.RealtimeConnectedFrameType
		initMessage.UserId = userID
	}
	sseMessage := FormatSSEMessage(initMessage)
	if _, err := io.WriteString(w, sseMessage); err != nil {
		closeReason = constants.CloseReasonServerWriteError
		if hub.ZeroLogger != nil {
			hub.ZeroLogger.WithContext(r.Context()).Error(fmt.Sprintf(constants.SSE_INIT_MESSAGE_SEND_FAIL, err))
		}
		return
	}
	if f, ok := w.(http.Flusher); ok {
		f.Flush()
	}
	if hub.replay != nil {
		chatSeq, notificationSeq, shouldReplay := resolveSSECursors(r, cursors, initMessage.LastMessageSeq, initMessage.LastNotificationSeq)
		if shouldReplay {
			var hasMore bool
			for {
				select {
				case <-closeCh:
					closeReason = constants.CloseReasonServerShutdown
					return
				default:
				}
				if r.Context().Err() != nil {
					return
				}
				replay, err := hub.replay(r.Context(), userID, chatSeq, notificationSeq)
				if err != nil {
					closeReason = constants.CloseReasonServerSyncError
					if hub.ZeroLogger != nil {
						hub.Error(fmt.Sprintf(constants.WS_SYNC_HANDLE_FAIL, err))
					}
					return
				}
				for index := range replay.Frames {
					frame := &replay.Frames[index]
					frame.Replayed = true
					if _, err := io.WriteString(w, FormatSSEMessage(frame)); err != nil {
						closeReason = constants.CloseReasonServerWriteError
						return
					}
					if f, ok := w.(http.Flusher); ok {
						f.Flush()
					}
				}
				if !replay.HasMore {
					chatSeq, notificationSeq = replay.NextChatSeq, replay.NextNotificationSeq
					break
				}
				if replay.NextChatSeq == chatSeq && replay.NextNotificationSeq == notificationSeq {
					hasMore = replay.HasMore
					break
				}
				chatSeq, notificationSeq = replay.NextChatSeq, replay.NextNotificationSeq
			}
			done := &types.ChatSSEMessage{
				Type: constants.ChatSyncDoneFrameType, UserId: userID,
				NextMessageSeq: chatSeq, NextNotificationSeq: notificationSeq,
				HasMore: hasMore,
				Ts:      time.Now().Format(constants.DateTimeFormat),
			}
			if _, err := io.WriteString(w, FormatSSEMessage(done)); err != nil {
				closeReason = constants.CloseReasonServerWriteError
				return
			}
			if f, ok := w.(http.Flusher); ok {
				f.Flush()
			}
		}
	}

	// 创建心跳定时器
	ticker := time.NewTicker(constants.SSEHeartbeatInterval)
	defer ticker.Stop()

	// 事件循环
	for {
		select {
		case <-r.Context().Done():
			// 客户端主动断开连接
			return
		case <-closeCh:
			closeReason = constants.CloseReasonServerShutdown
			return
		case <-ticker.C:
			// 发送心跳消息
			heartbeat := constants.SSE_HEARTBEAT
			_, err := io.WriteString(w, heartbeat)
			if err != nil {
				closeReason = constants.CloseReasonServerWriteError
				if hub.ZeroLogger != nil {
					hub.Error(constants.SSE_HEARTBEAT_WRITE_FAIL + err.Error())
				}
				return
			}
			if f, ok := w.(http.Flusher); ok {
				f.Flush()
			}
		case notification := <-sendCh:
			// 发送SSE格式的消息
			sseMessage := FormatSSEMessage(notification)
			// 如果格式化后消息为空,跳过此次发送
			if sseMessage == "" {
				if hub.ZeroLogger != nil {
					hub.Warning(constants.EMPTY_SSE)
				}
				continue
			}
			_, err := io.WriteString(w, sseMessage)
			if err != nil {
				closeReason = constants.CloseReasonServerWriteError
				if hub.ZeroLogger != nil {
					hub.Error(constants.SSE_WRITE_FAIL + err.Error())
				}
				return
			}
			if f, ok := w.(http.Flusher); ok {
				f.Flush()
			}
		}
	}
}

func resolveSSECursors(r *http.Request, cursors []*uint64, baseChatSeq, baseNotificationSeq uint64) (uint64, uint64, bool) {
	chatSeq := baseChatSeq
	notificationSeq := baseNotificationSeq
	shouldReplay := false
	if len(cursors) == 2 {
		if cursors[0] != nil || cursors[1] != nil {
			shouldReplay = true
			if cursors[0] != nil {
				chatSeq = *cursors[0]
			}
			if cursors[1] != nil {
				notificationSeq = *cursors[1]
			}
		}
	}
	if shouldReplay {
		return chatSeq, notificationSeq, true
	}
	lastEventID := strings.TrimSpace(r.Header.Get("Last-Event-ID"))
	if strings.HasPrefix(lastEventID, "chat:") {
		if value, err := strconv.ParseUint(strings.TrimPrefix(lastEventID, "chat:"), 10, 64); err == nil {
			return value, notificationSeq, true
		}
	}
	if strings.HasPrefix(lastEventID, "notice:") {
		if value, err := strconv.ParseUint(strings.TrimPrefix(lastEventID, "notice:"), 10, 64); err == nil {
			return chatSeq, value, true
		}
	}
	return chatSeq, notificationSeq, false
}

// FormatSSEMessage 格式化SSE消息
func FormatSSEMessage(data any) string {
	if data == nil {
		return ""
	}

	jsonData, err := json.Marshal(data)
	if err != nil {
		return ""
	}

	// 检查是否为null
	if string(jsonData) == "null" {
		return ""
	}

	var message *types.ChatSSEMessage
	switch value := data.(type) {
	case *types.ChatSSEMessage:
		message = value
	case types.ChatSSEMessage:
		message = &value
	}
	if message != nil && message.Id != "" && !message.SelfSent {
		return fmt.Sprintf("id: %s\ndata: %s\n\n", message.Id, string(jsonData))
	}
	return fmt.Sprintf("data: %s\n\n", string(jsonData))
}
