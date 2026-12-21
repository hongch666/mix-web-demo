package constants

import "time"

// ===== 实时通信协议类型 =====

const (
	// ChatSendFrameType WebSocket 聊天发送上行帧类型
	ChatSendFrameType = "send"
	// ChatSendAckFrameType WebSocket 聊天发送成功回执类型
	ChatSendAckFrameType = "send_ack"
	// ChatSendNackFrameType WebSocket 聊天发送失败回执类型
	ChatSendNackFrameType = "send_nack"
	// ChatSyncFrameType WebSocket 重连补发请求帧类型
	ChatSyncFrameType = "sync"
	// ChatSyncDoneFrameType WebSocket 与 SSE 单页补发完成帧类型
	ChatSyncDoneFrameType = "sync_done"
	// NotificationReadFrameType 通知已读状态同步帧类型
	NotificationReadFrameType = "notification_read"
	// NotificationNoticeFrameType WebSocket 通知帧类型
	NotificationNoticeFrameType = "notice"
	// NotificationUserFollowedType 用户互动通知类型
	NotificationUserFollowedType = "user_followed"
	// NotificationUserUnfollowedType 用户互动通知类型
	NotificationUserUnfollowedType = "user_unfollowed"
	// NotificationArticleLikedType 用户互动通知类型
	NotificationArticleLikedType = "article_liked"
	// NotificationArticleUnlikedType 用户互动通知类型
	NotificationArticleUnlikedType = "article_unliked"
	// NotificationArticleCollectedType 用户互动通知类型
	NotificationArticleCollectedType = "article_collected"
	// NotificationArticleUncollectedType 用户互动通知类型
	NotificationArticleUncollectedType = "article_uncollected"
	// NotificationArticleCommentedType 用户互动通知类型
	NotificationArticleCommentedType = "article_commented"
	// NotificationArticlePublishedType 关注作者发布文章通知类型
	NotificationArticlePublishedType = "article_published"
	// NotificationChatMessageType 聊天来消息通知类型
	NotificationChatMessageType = "chat_message"
	// ChatMessageFrameType 聊天消息下行帧类型
	ChatMessageFrameType = "message"
	// RealtimeConnectedFrameType 实时连接初始状态帧类型
	RealtimeConnectedFrameType = "connected"
	// RealtimeChatMessageEvent 跨实例聊天消息实时事件类型
	RealtimeChatMessageEvent = "chat.message"
	// RealtimeChatReadEvent 跨实例聊天已读实时事件类型
	RealtimeChatReadEvent = "chat.read"
	// RealtimeNotificationReadEvent 跨实例通知已读实时事件类型
	RealtimeNotificationReadEvent = "notification.read"

	// RealtimeStreamChat 实时游标数据流类型：聊天接收序列
	RealtimeStreamChat = "chat"
	// RealtimeStreamNotification 实时游标数据流类型：用户通知序列
	RealtimeStreamNotification = "notification"
)

// ===== 连接审计关闭原因 =====

const (
	// CloseReasonClientDisconnect 客户端主动关闭连接
	CloseReasonClientDisconnect = "client_disconnect"
	// CloseReasonNetworkError 连接网络异常或读取失败
	CloseReasonNetworkError = "network_error"
	// CloseReasonServerWriteError 服务端写连接失败
	CloseReasonServerWriteError = "server_write_error"
	// CloseReasonServerInitializationError 连接初始化失败
	CloseReasonServerInitializationError = "server_initialization_error"
	// CloseReasonServerSyncError 连接补发同步查询失败
	CloseReasonServerSyncError = "server_sync_error"
	// CloseReasonServerLeave 手动离开队列导致连接关闭
	CloseReasonServerLeave = "server_leave"
	// CloseReasonServerShutdown 服务正常关闭连接
	CloseReasonServerShutdown = "server_shutdown"
	// CloseReasonInstanceRestart 实例重启收口上次遗留连接
	CloseReasonInstanceRestart = "instance_restart"
	// CloseReasonAssumedDead 长时间未断开按超时清理连接
	CloseReasonAssumedDead = "assumed_dead"
)

// ===== 实时连接管理默认值 =====

const (
	// RealtimeConnectionCloseWaitTimeout 服务关闭时等待 SSE 连接处理器退出的超时时间
	RealtimeConnectionCloseWaitTimeout = 5 * time.Second
	// RabbitMQConsumerRetryInterval RabbitMQ 通知消费者启动失败后的重试间隔
	RabbitMQConsumerRetryInterval = 5 * time.Second
	// TASK_REALTIME_AUDIT_CLEANUP_NAME 连接审计超时清理任务名称
	TASK_REALTIME_AUDIT_CLEANUP_NAME = "realtime-audit-cleanup"
)
