package hub

import (
	"context"
	"encoding/json"
	"fmt"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"app/common/constants"
	"app/common/exceptions"
	"app/common/utils"
	"app/internal/types"

	"github.com/gorilla/websocket"
)

// WebSocket客户端
type Client struct {
	Context        context.Context
	UserID         int64
	ConnectionID   string
	hub            *WSHub
	Conn           *websocket.Conn
	Send           chan []byte
	SendRequests   chan *types.ChatWsMessage
	Done           chan struct{}
	MarkRead       func(context.Context, int64, int64, uint64) error
	SendMessage    SendMessageCallback
	SyncMessages   SyncMessagesCallback
	InitialState   WSInitialStateCallback
	Audit          *AuditWriter
	AuditOpen      bool
	ConnectedAt    time.Time
	CloseReason    string
	cancel         context.CancelFunc
	closeReasonMu  sync.Mutex
	syncMu         sync.Mutex
	closeOnce      sync.Once
	asyncSlotsOnce sync.Once
	asyncSlots     chan struct{}
	syncSlotsOnce  sync.Once
	syncSlots      chan struct{}
	*utils.ZeroLogger
}

var chatConnectionSeq atomic.Uint64

// 聊天在线连接队列，按用户与连接 ID 两级索引管理 WebSocket 客户端
type ChatQueue struct {
	clients map[int64]map[string]*Client // userID -> connectionID -> client
	mu      sync.RWMutex
}

// WebSocket 连接中心管理，聚合连接队列与消息已读回执写入能力
type WSHub struct {
	queue    *ChatQueue
	markRead func(context.Context, int64, int64, uint64) error
	send     SendMessageCallback
	sync     SyncMessagesCallback
	initial  WSInitialStateCallback
	audit    *AuditWriter
	*utils.ZeroLogger
}

// SendMessageCallback 保存消息并返回服务端确认信息
type SendMessageCallback func(context.Context, int64, int64, string, string) (uint64, uint64, string, error)

// SyncMessagesCallback 查询一页补发帧并返回同步完成帧
type SyncMessagesCallback func(context.Context, int64, uint64, uint64) ([]types.ChatWsMessage, error)

// WSInitialStateCallback 查询 WebSocket 首帧需要的未读数和游标基线
type WSInitialStateCallback func(context.Context, int64) (types.ChatWsMessage, error)

// WebSocketConnectionOptions 保存连接游标与审计所需的客户端元数据
type WebSocketConnectionOptions struct {
	LastMessageSeq      *uint64
	LastNotificationSeq *uint64
	RemoteAddr          string
	UserAgent           string
}

// NewChatQueue 创建空的聊天连接队列
func NewChatQueue() *ChatQueue {
	return &ChatQueue{clients: make(map[int64]map[string]*Client)}
}

// NewWSHub 创建 WebSocket Hub 并初始化空队列
func NewWSHub(logger *utils.ZeroLogger) *WSHub {
	return &WSHub{queue: NewChatQueue(), ZeroLogger: logger}
}

// ConfigureReadMarker 在服务装配阶段注入消息已读操作
func (s *WSHub) ConfigureReadMarker(markRead func(context.Context, int64, int64, uint64) error) {
	s.markRead = markRead
}

// ConfigureMessageSender 在服务装配阶段注入共享聊天发送服务
func (s *WSHub) ConfigureMessageSender(send SendMessageCallback) {
	s.send = send
}

// ConfigureSynchronizer 在服务装配阶段注入聊天与通知补发查询
func (s *WSHub) ConfigureSynchronizer(syncMessages SyncMessagesCallback) {
	s.sync = syncMessages
}

// ConfigureInitialState 在服务装配阶段注入 WebSocket 首帧状态查询
func (s *WSHub) ConfigureInitialState(initial WSInitialStateCallback) {
	s.initial = initial
}

// ConfigureAudit 在服务装配阶段注入连接审计 writer
func (s *WSHub) ConfigureAudit(writer *AuditWriter) {
	s.audit = writer
}

// HandleWebSocketConnection 接管已升级的连接并启动读写处理，ctx 取请求上下文：连接级 logger 由它派生，加入/离开队列等日志才能带上建立连接时的 trace_id
//
//nolint:contextcheck // HTTP handler 返回后请求 context 会被取消，连接级后续操作使用脱离取消的连接 context，由 Shutdown 统一释放
func (s *WSHub) HandleWebSocketConnection(ctx context.Context, conn *websocket.Conn, userID int64, options ...WebSocketConnectionOptions) {
	var option WebSocketConnectionOptions
	if len(options) > 0 {
		option = options[0]
	}
	// HTTP handler 返回后请求 context 会被取消，连接级后续操作使用脱离取消的连接 context，由 Shutdown 统一释放
	//nolint:contextcheck // 连接生命周期必须脱离 HTTP 请求返回时的自动取消
	connectionCtx, cancel := context.WithCancel(context.WithoutCancel(ctx))
	client := &Client{
		Context:      connectionCtx,
		cancel:       cancel,
		UserID:       userID,
		ConnectionID: NewConnectionID("ws"),
		Conn:         conn,
		Send:         make(chan []byte, constants.WebSocketSendBufferSize),
		SendRequests: make(chan *types.ChatWsMessage, constants.WebSocketSendBufferSize),
		Done:         make(chan struct{}),
		MarkRead:     s.markRead,
		SendMessage:  s.send,
		SyncMessages: s.sync,
		InitialState: s.initial,
		Audit:        s.audit,
		ConnectedAt:  time.Now(),
		CloseReason:  constants.CloseReasonClientDisconnect,
	}
	if s.ZeroLogger != nil && ctx != nil {
		client.ZeroLogger = s.ZeroLogger.WithContext(ctx)
	}
	if !s.JoinQueue(userID, client) {
		cancel()
		_ = conn.Close()
		return
	}
	if client.Audit != nil {
		client.AuditOpen = client.Audit.RecordOpen(connectionCtx, "ws", client.ConnectionID, userID, option.RemoteAddr, option.UserAgent)
	}
	if client.InitialState != nil {
		initCtx, initCancel := context.WithTimeout(connectionCtx, constants.WebSocketSendTimeout)
		initialFrame, err := client.InitialState(initCtx, userID)
		initCancel()
		if err != nil {
			client.setCloseReason(constants.CloseReasonServerInitializationError)
			s.LeaveQueueIfMatch(connectionCtx, userID, client.ConnectionID, client)
			return
		}
		initialFrame.Type = constants.RealtimeConnectedFrameType
		if err := client.sendFrame(connectionCtx, initialFrame); err != nil {
			return
		}
	}
	utils.SafeGo(s.ZeroLogger, "websocket_write_pump", client.WritePump)
	utils.SafeGo(s.ZeroLogger, "websocket_send_worker", client.SendWorker)
	utils.SafeGo(s.ZeroLogger, "websocket_read_pump", client.ReadPump)
	if option.LastMessageSeq != nil || option.LastNotificationSeq != nil {
		var chatSeq, notificationSeq uint64
		if option.LastMessageSeq != nil {
			chatSeq = *option.LastMessageSeq
		}
		if option.LastNotificationSeq != nil {
			notificationSeq = *option.LastNotificationSeq
		}
		clientCtx := client.context()
		client.dispatchSyncTask("websocket_initial_sync", func() {
			if err := client.handleSync(clientCtx, chatSeq, notificationSeq); err != nil && client.ZeroLogger != nil {
				client.Error(fmt.Sprintf(constants.WS_SYNC_HANDLE_FAIL, err))
			}
		})
	}
}

// NewConnectionID 生成连接标识
func NewConnectionID(prefix string) string {
	return prefix + "-" + strconv.FormatInt(time.Now().UnixNano(), 10) + "-" + strconv.FormatUint(chatConnectionSeq.Add(1), 10)
}

// 加入队列
func (s *WSHub) JoinQueue(userID int64, client *Client) bool {
	if client == nil {
		return false
	}
	if client.ConnectionID == "" {
		client.ConnectionID = NewConnectionID("ws")
	}

	queue := s.queue
	if queue == nil {
		queue = NewChatQueue()
		s.queue = queue
	}
	queue.mu.Lock()
	if _, ok := queue.clients[userID]; !ok {
		queue.clients[userID] = make(map[string]*Client)
	}
	if _, exists := queue.clients[userID][client.ConnectionID]; !exists && len(queue.clients[userID]) >= constants.RealtimeMaxConnectionsPerUser {
		queue.mu.Unlock()
		return false
	}
	queue.clients[userID][client.ConnectionID] = client
	client.hub = s
	queue.mu.Unlock()
	// 已有连接级 logger（带请求链路）时保留，不要被根 logger 覆盖
	if client.ZeroLogger == nil && s.ZeroLogger != nil {
		client.ZeroLogger = s.ZeroLogger
	}
	if client.ZeroLogger != nil {
		client.ZeroLogger.Info(constants.USER_JOINED_QUEUE_MESSAGE)
	}
	return true
}

// 离开队列
func (s *WSHub) LeaveQueue(userID int64) {
	queue := s.queue
	if queue == nil {
		return
	}
	// 优先沿用连接级 logger（带建立连接时的链路），没有时回落到根 logger
	var logger *utils.ZeroLogger
	queue.mu.Lock()
	clients, ok := queue.clients[userID]
	if ok {
		delete(queue.clients, userID)
	}
	queue.mu.Unlock()

	// 释放队列锁后再执行 Shutdown 与审计入队，避免审计队列满时阻塞全 Hub 连接管理
	for _, client := range clients {
		client.setCloseReason(constants.CloseReasonServerLeave)
		if logger == nil {
			logger = client.ZeroLogger
		}
		client.Shutdown(client.context())
	}
	if logger == nil {
		logger = s.ZeroLogger
	}
	if logger != nil {
		logger.Info(constants.USER_LEFT_QUEUE_MESSAGE)
	}
}

// LeaveQueueIfMatch 仅当当前队列中的 client 与传入实例一致时才移除，避免旧连接退出时误删新连接
func (s *WSHub) LeaveQueueIfMatch(ctx context.Context, userID int64, connectionID string, client *Client) {
	if client == nil || connectionID == "" {
		return
	}

	queue := s.queue
	if queue == nil {
		return
	}
	queue.mu.Lock()
	currentClients, ok := queue.clients[userID]
	currentClient, exists := currentClients[connectionID]
	matched := ok && exists && currentClient == client
	if matched {
		delete(currentClients, connectionID)
		if len(currentClients) == 0 {
			delete(queue.clients, userID)
		}
	}
	queue.mu.Unlock()
	if matched {
		// 队列锁释放后再关闭连接与写入关闭审计，避免审计入队阻塞其他连接的增删查
		client.Shutdown(ctx)
		logger := client.ZeroLogger
		if logger == nil {
			logger = s.ZeroLogger
		}
		if logger != nil {
			logger.Info(constants.USER_LEFT_QUEUE_MESSAGE)
		}
	}
}

// 检查用户是否在队列中
func (s *WSHub) IsUserInQueue(userID int64) bool {
	queue := s.queue
	if queue == nil {
		return false
	}
	queue.mu.RLock()
	clients, exists := queue.clients[userID]
	userExists := exists && len(clients) > 0
	queue.mu.RUnlock()
	return userExists
}

// CanAcceptConnection 判断用户是否仍可建立一条新的 WebSocket 连接
func (s *WSHub) CanAcceptConnection(userID int64) bool {
	if s == nil || s.queue == nil {
		return true
	}
	s.queue.mu.RLock()
	defer s.queue.mu.RUnlock()
	return len(s.queue.clients[userID]) < constants.RealtimeMaxConnectionsPerUser
}

// 获取队列中的用户
func (s *WSHub) GetUserFromQueue(userID int64) (*Client, bool) {
	queue := s.queue
	if queue == nil {
		return nil, false
	}
	queue.mu.RLock()
	clients, exists := queue.clients[userID]
	var client *Client
	if exists {
		for _, item := range clients {
			client = item
			break
		}
	}
	queue.mu.RUnlock()
	return client, client != nil
}

// GetUserClients 获取指定用户的全部连接副本
func (s *WSHub) GetUserClients(userID int64) []*Client {
	queue := s.queue
	if queue == nil {
		return nil
	}
	queue.mu.RLock()
	defer queue.mu.RUnlock()

	clients, exists := queue.clients[userID]
	if !exists || len(clients) == 0 {
		return nil
	}

	result := make([]*Client, 0, len(clients))
	for _, client := range clients {
		result = append(result, client)
	}
	return result
}

// 向队列中的用户发送消息，ctx 由触发本次投递的链路提供，日志据此关联 trace_id
func (s *WSHub) SendMessageToQueue(ctx context.Context, userID int64, message []byte) bool {
	clients := s.GetUserClients(userID)
	if len(clients) == 0 {
		return false
	}

	sentAny := false
	failedClients := make([]*Client, 0)
	for _, client := range clients {
		if client == nil {
			continue
		}
		if client.Conn == nil {
			continue
		}

		if client.SafeSend(message) {
			sentAny = true
			continue
		}
		failedClients = append(failedClients, client)
	}

	for _, client := range failedClients {
		s.LeaveQueueIfMatch(ctx, userID, client.ConnectionID, client)
	}

	// 优先沿用连接级 logger（带建立连接时的链路），没有时回落到根 logger
	logger := s.ZeroLogger
	if logger != nil {
		if len(clients) > 0 && clients[0] != nil && clients[0].ZeroLogger != nil {
			logger = clients[0].ZeroLogger
		} else {
			logger = logger.WithContext(ctx)
		}
	}
	if !sentAny && logger != nil {
		logger.Warning(constants.USER_IN_QUEUE_NOT_CONNECTED_WARNING)
	}

	return sentAny
}

// 获取队列中所有用户
func (s *WSHub) GetAllUsersInQueue() []int64 {
	queue := s.queue
	if queue == nil {
		return nil
	}
	queue.mu.RLock()
	defer queue.mu.RUnlock()

	users := make([]int64, 0, len(queue.clients))
	for userID := range queue.clients {
		users = append(users, userID)
	}
	return users
}

// CloseAll 关闭当前实例的全部 WebSocket 连接并写入服务关闭原因
func (s *WSHub) CloseAll(reason string) {
	if strings.TrimSpace(reason) == "" {
		reason = constants.CloseReasonServerShutdown
	}
	for _, userID := range s.GetAllUsersInQueue() {
		for _, client := range s.GetUserClients(userID) {
			client.setCloseReason(reason)
			s.LeaveQueueIfMatch(context.Background(), userID, client.ConnectionID, client)
		}
	}
}

// Shutdown 安全关闭客户端资源，允许重复调用
func (c *Client) Shutdown(ctx context.Context) {
	if c == nil {
		return
	}

	c.closeOnce.Do(func() {
		if c.AuditOpen && c.Audit != nil {
			c.Audit.RecordClose(ctx, c.ConnectionID, c.getCloseReason(), c.ConnectedAt)
		}
		if c.Done != nil {
			close(c.Done)
		}
		if c.Conn != nil {
			_ = c.Conn.Close()
		}
		if c.Send != nil {
			close(c.Send)
		}
		if c.cancel != nil {
			c.cancel()
		}
	})
}

func (c *Client) setCloseReason(reason string) {
	c.closeReasonMu.Lock()
	if c.CloseReason == "" || c.CloseReason == constants.CloseReasonClientDisconnect {
		c.CloseReason = reason
	}
	c.closeReasonMu.Unlock()
}

func (c *Client) getCloseReason() string {
	c.closeReasonMu.Lock()
	defer c.closeReasonMu.Unlock()
	if c.CloseReason == "" {
		return constants.CloseReasonClientDisconnect
	}
	return c.CloseReason
}

func (c *Client) context() context.Context {
	if c.Context != nil {
		return c.Context
	}
	return context.Background()
}

// SafeSend 向客户端发送消息；如果连接已关闭或 channel 已关闭，返回 false 而不是 panic
func (c *Client) SafeSend(message []byte) (ok bool) {
	defer func() {
		if recover() != nil {
			ok = false
		}
	}()

	select {
	case c.Send <- message:
		return true
	default:
		return false
	}
}

// ReadPump 持续读取 WebSocket 消息并分发心跳应答、已读回执、聊天发送与补发请求
func (c *Client) ReadPump() {
	defer func() {
		wsHub := c.hub
		if wsHub == nil {
			wsHub = NewWSHub(c.ZeroLogger)
		}
		// 离开队列的日志优先使用连接级 logger（已带建立连接时的 trace_id），此处 ctx 仅占位
		wsHub.LeaveQueueIfMatch(c.context(), c.UserID, c.ConnectionID, c)
	}()

	c.Conn.SetReadLimit(constants.WebSocketReadLimit)
	_ = c.Conn.SetReadDeadline(time.Now().Add(constants.WebSocketPongWait))
	c.Conn.SetPongHandler(func(string) error {
		return c.Conn.SetReadDeadline(time.Now().Add(constants.WebSocketPongWait))
	})
	for {
		_, messageBytes, err := c.Conn.ReadMessage()
		if err != nil {
			c.setCloseReason(constants.CloseReasonClientDisconnect)
			if websocket.IsUnexpectedCloseError(err, websocket.CloseGoingAway, websocket.CloseAbnormalClosure) {
				c.setCloseReason(constants.CloseReasonNetworkError)
				if c.ZeroLogger != nil {
					c.Error(fmt.Sprintf(constants.WS_ERROR, err))
				}
			}
			break
		}

		// 解析消息
		var wsMessage types.ChatWsMessage
		if err := json.Unmarshal(messageBytes, &wsMessage); err != nil {
			if c.ZeroLogger != nil {
				c.Error(fmt.Sprintf(constants.PARSE_MESSAGE_FAIL, err))
			}
			continue
		}

		switch wsMessage.Type {
		case constants.HEARTBEAT_MESSAGE:
			pongMessage := types.ChatWsMessage{Type: constants.HEARTBEAT_RESPONSE}
			pongBytes, err := json.Marshal(pongMessage)
			if err != nil {
				if c.ZeroLogger != nil {
					c.Error(fmt.Sprintf(constants.WS_HEARTBEAT_RESPONSE_FAIL, err))
				}
				return
			}
			if !c.SafeSend(pongBytes) {
				return
			}
		case constants.READ_RECEIPT_MESSAGE:
			readMessage := wsMessage
			c.dispatchAsyncTask("websocket_read_receipt", func() {
				if err := c.handleReadReceipt(&readMessage); err != nil && c.ZeroLogger != nil {
					c.Error(fmt.Sprintf(constants.WS_READ_RECEIPT_HANDLE_FAIL, err))
				}
			})
		case constants.ChatSendFrameType:
			c.handleSendRequest(&wsMessage)
		case constants.ChatSyncFrameType:
			syncCtx := c.context()
			lastMessageSeq, lastNotificationSeq := wsMessage.LastMessageSeq, wsMessage.LastNotificationSeq
			c.dispatchSyncTask("websocket_sync", func() {
				if err := c.handleSync(syncCtx, lastMessageSeq, lastNotificationSeq); err != nil && c.ZeroLogger != nil {
					c.Error(fmt.Sprintf(constants.WS_SYNC_HANDLE_FAIL, err))
				}
			})
		}
	}
}

// dispatchAsyncTask 在每连接已读回执等异步任务有界并发槽内执行任务，槽位已满时丢弃当前帧防止堆积协程与数据库压力
func (c *Client) dispatchAsyncTask(name string, task func()) {
	c.asyncSlotsOnce.Do(func() {
		c.asyncSlots = make(chan struct{}, constants.WebSocketAsyncTaskLimit)
	})
	c.runInSlots(c.asyncSlots, name, task)
}

// dispatchSyncTask 在每连接独立的补发同步槽内执行任务，避免补发长时间占用已读回执的并发槽位
func (c *Client) dispatchSyncTask(name string, task func()) {
	c.syncSlotsOnce.Do(func() {
		c.syncSlots = make(chan struct{}, constants.WebSocketSyncTaskLimit)
	})
	c.runInSlots(c.syncSlots, name, task)
}

// runInSlots 占用一个槽位并通过 SafeGo 执行任务，panic 时同样保证槽位释放
func (c *Client) runInSlots(slots chan struct{}, name string, task func()) {
	select {
	case slots <- struct{}{}:
	default:
		if c.ZeroLogger != nil {
			c.Warningf(constants.WS_ASYNC_TASK_BUSY_WARNING, name)
		}
		return
	}
	utils.SafeGo(c.ZeroLogger, name, func() {
		defer func() { <-slots }()
		task()
	})
}

func (c *Client) handleSync(parent context.Context, lastChatSeq, lastNotificationSeq uint64) error {
	c.syncMu.Lock()
	defer c.syncMu.Unlock()
	if c.SyncMessages == nil {
		return fmt.Errorf("%s", constants.CHAT_SYNC_SERVICE_UNAVAILABLE_ERROR)
	}
	ctx, cancel := context.WithTimeout(parent, constants.WebSocketSendTimeout)
	defer cancel()
	frames, err := c.SyncMessages(ctx, c.UserID, lastChatSeq, lastNotificationSeq)
	if err != nil {
		return err
	}
	for _, frame := range frames {
		if err := c.sendFrame(ctx, frame); err != nil {
			return err
		}
	}
	return nil
}

func (c *Client) handleSendRequest(message *types.ChatWsMessage) {
	if message == nil || message.ReceiverId <= 0 || strings.TrimSpace(message.Content) == "" ||
		message.ClientMsgId == "" || len(message.ClientMsgId) > constants.ClientMessageIDMaxLength ||
		len([]rune(strings.TrimSpace(message.Content))) > constants.WebSocketMessageMaxRunes {
		c.sendNack(message, constants.HttpBadRequest, constants.WS_SEND_REQUEST_INVALID_ERROR)
		return
	}
	select {
	case c.SendRequests <- message:
	default:
		c.sendNack(message, constants.HttpTooManyRequests, constants.WS_SEND_QUEUE_FULL_ERROR)
	}
}

// SendWorker 串行处理单连接的聊天发送请求，避免阻塞 WebSocket 读取循环
func (c *Client) SendWorker() {
	for {
		select {
		case <-c.Done:
			return
		case request := <-c.SendRequests:
			if request == nil || c.SendMessage == nil {
				c.sendNack(request, constants.HttpInternalServerError, constants.CHAT_SEND_SERVICE_UNAVAILABLE_ERROR)
				continue
			}
			ctx, cancel := context.WithTimeout(c.context(), constants.WebSocketSendTimeout)
			messageID, receiverSeq, timestamp, err := c.SendMessage(ctx, c.UserID, request.ReceiverId, strings.TrimSpace(request.Content), request.ClientMsgId)
			cancel()
			if err != nil {
				code := int64(constants.HttpInternalServerError)
				if businessErr, ok := exceptions.IsBusinessError(err); ok {
					code = int64(businessErr.BusinessCode())
				}
				c.sendNack(request, code, err.Error())
				continue
			}
			ack := types.ChatWsMessage{
				Type: constants.ChatSendAckFrameType, ClientMsgId: request.ClientMsgId,
				MessageId: messageID, ReceiverSeq: receiverSeq, Timestamp: timestamp,
			}
			_ = c.sendFrame(c.context(), ack)
		}
	}
}

func (c *Client) sendNack(request *types.ChatWsMessage, code int64, message string) {
	frame := types.ChatWsMessage{Type: constants.ChatSendNackFrameType, Code: code, Msg: message}
	if request != nil {
		frame.ClientMsgId = request.ClientMsgId
	}
	_ = c.sendFrame(c.context(), frame)
}

func (c *Client) sendFrame(ctx context.Context, frame types.ChatWsMessage) error {
	payload, err := json.Marshal(frame)
	if err != nil {
		return err
	}
	if !c.SafeSend(payload) {
		if c.hub != nil {
			c.hub.LeaveQueueIfMatch(ctx, c.UserID, c.ConnectionID, c)
		}
		return fmt.Errorf("%s", constants.WS_SEND_QUEUE_FULL_ERROR)
	}
	return nil
}

// handleReadReceipt 处理已读回执消息，调用 MarkRead 标记已读并向客户端回执确认
func (c *Client) handleReadReceipt(message *types.ChatWsMessage) error {
	if message == nil || message.SenderId <= 0 || message.MessageId == 0 {
		return fmt.Errorf("%s", constants.WS_READ_RECEIPT_INVALID)
	}
	if c.MarkRead == nil {
		return fmt.Errorf("%s", constants.WS_READ_RECEIPT_INVALID)
	}

	ctx, cancel := context.WithTimeout(c.context(), constants.WebSocketReadReceiptTimeout)
	defer cancel()
	if err := c.MarkRead(ctx, c.UserID, message.SenderId, message.MessageId); err != nil {
		return err
	}
	return nil
}

// WritePump 将发送队列中的消息写出并按周期发送 Ping 保活，写出失败或队列关闭时退出
func (c *Client) WritePump() {
	defer c.Shutdown(c.context())
	pingTicker := time.NewTicker(constants.WebSocketPingInterval)
	defer pingTicker.Stop()

	for {
		select {
		case message, ok := <-c.Send:
			if !ok {
				return
			}
			_ = c.Conn.SetWriteDeadline(time.Now().Add(constants.WebSocketWriteWait))
			if err := c.Conn.WriteMessage(websocket.TextMessage, message); err != nil {
				c.setCloseReason(constants.CloseReasonServerWriteError)
				if c.ZeroLogger != nil {
					c.Error(fmt.Sprintf(constants.WS_WRITE_MESSAGE_FAIL, err))
				}
				return
			}
		case <-pingTicker.C:
			if err := c.Conn.WriteControl(websocket.PingMessage, nil, time.Now().Add(constants.WebSocketWriteWait)); err != nil {
				c.setCloseReason(constants.CloseReasonServerWriteError)
				if c.ZeroLogger != nil {
					c.Error(fmt.Sprintf(constants.WS_WRITE_MESSAGE_FAIL, err))
				}
				return
			}
		}
	}
}
