package constants

// ===== 脚本类 — SQL DDL/查询、ES 搜索脚本、ES 索引 Mapping、Lua 脚本 =====

const (
	// chat_messages 建表 SQL
	CREATE_CHAT_MESSAGES_TABLE_SQL = `
		CREATE TABLE IF NOT EXISTS chat_messages (
			id bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '消息ID，主键',
			sender_id bigint NOT NULL COMMENT '发送者ID',
			receiver_id bigint NOT NULL COMMENT '接收者ID',
			content text NOT NULL COMMENT '消息内容',
			client_msg_id varchar(64) NULL COMMENT '客户端消息幂等键',
			receiver_seq bigint unsigned NOT NULL DEFAULT 0 COMMENT '接收者聊天补发序号',
			is_read tinyint NOT NULL DEFAULT 0 COMMENT '是否已读，0未读，1已读',
			created_at datetime(3) DEFAULT CURRENT_TIMESTAMP(3) COMMENT '创建时间',
			conversation_low bigint GENERATED ALWAYS AS (LEAST(sender_id, receiver_id)) VIRTUAL COMMENT '会话对端较小ID',
			conversation_high bigint GENERATED ALWAYS AS (GREATEST(sender_id, receiver_id)) VIRTUAL COMMENT '会话对端较大ID',
			PRIMARY KEY (id),
			KEY idx_conversation_created (conversation_low, conversation_high, created_at, id),
			KEY idx_receiver_unread (receiver_id, is_read, sender_id),
			KEY idx_receiver_sender_read (receiver_id, sender_id, is_read),
			UNIQUE KEY uk_sender_client_msg (sender_id, client_msg_id),
			KEY idx_receiver_seq (receiver_id, receiver_seq)
		) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='聊天消息表';
	`

	// realtime_user_cursors 建表 SQL
	CREATE_REALTIME_USER_CURSORS_TABLE_SQL = `
		CREATE TABLE IF NOT EXISTS realtime_user_cursors (
			id bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '主键',
			user_id bigint NOT NULL COMMENT '用户 ID',
			stream_type varchar(16) NOT NULL COMMENT '数据流类型：chat / notification',
			last_seq bigint unsigned NOT NULL DEFAULT 0 COMMENT '最后分配的用户级序号',
			PRIMARY KEY (id),
			UNIQUE KEY uk_user_stream (user_id, stream_type)
		) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='实时数据流用户游标';
	`

	// user_notifications 建表 SQL
	CREATE_USER_NOTIFICATIONS_TABLE_SQL = `
		CREATE TABLE IF NOT EXISTS user_notifications (
			id bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '通知 ID',
			event_id varchar(64) NOT NULL COMMENT '事件幂等键',
			user_id bigint NOT NULL COMMENT '接收用户 ID',
			user_seq bigint unsigned NOT NULL COMMENT '用户通知序号',
			type varchar(32) NOT NULL COMMENT '通知类型',
			payload json NOT NULL COMMENT '通知载荷快照',
			is_read tinyint NOT NULL DEFAULT 0 COMMENT '是否已读',
			created_at datetime(3) NOT NULL DEFAULT CURRENT_TIMESTAMP(3) COMMENT '创建时间',
			PRIMARY KEY (id),
			UNIQUE KEY uk_event_user (event_id, user_id),
			UNIQUE KEY uk_user_seq (user_id, user_seq),
			KEY idx_user_unread_seq (user_id, is_read, user_seq),
			KEY idx_user_seq (user_id, user_seq)
		) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='用户通知表';
	`

	// realtime_connections 建表 SQL
	CREATE_REALTIME_CONNECTIONS_TABLE_SQL = `
		CREATE TABLE IF NOT EXISTS realtime_connections (
			id bigint unsigned NOT NULL AUTO_INCREMENT COMMENT '连接记录 ID',
			connection_id varchar(64) NOT NULL COMMENT '连接标识',
			connection_type varchar(8) NOT NULL COMMENT '连接类型：ws / sse',
			user_id bigint NOT NULL COMMENT '连接用户 ID',
			instance_id varchar(128) NOT NULL DEFAULT '' COMMENT '服务实例标识',
			remote_addr varchar(64) NOT NULL DEFAULT '' COMMENT '客户端地址',
			user_agent varchar(255) NOT NULL DEFAULT '' COMMENT '客户端 User-Agent',
			status varchar(8) NOT NULL COMMENT '连接状态：open / closed',
			connected_at datetime(3) NOT NULL COMMENT '连接建立时间',
			disconnected_at datetime(3) NULL DEFAULT NULL COMMENT '连接断开时间',
			duration_ms bigint unsigned NULL DEFAULT NULL COMMENT '连接时长',
			close_reason varchar(32) NOT NULL DEFAULT '' COMMENT '关闭原因',
			PRIMARY KEY (id),
			UNIQUE KEY uk_connection_id (connection_id),
			KEY idx_user_connected (user_id, connected_at),
			KEY idx_status_connected (status, connected_at),
			KEY idx_instance_status (instance_id, status)
		) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='实时连接审计表';
	`

	// ES_ARTICLES_INDEX_NAME 文章检索使用的 ES 索引名
	ES_ARTICLES_INDEX_NAME = "articles"

	// 分布式锁解锁 Lua 脚本：只有当锁的值与传入标识一致时才删除，保证只有锁持有者才能解锁
	UNLOCK_LUA_SCRIPT = `
if redis.call("get", KEYS[1]) == ARGV[1] then
	return redis.call("del", KEYS[1])
else
	return 0
end
`

	// 分布式锁续期 Lua 脚本：只有锁值匹配才原子刷新过期时间，避免误续他人锁
	RENEW_LOCK_LUA_SCRIPT = `
if redis.call("get", KEYS[1]) == ARGV[1] then
	return redis.call("expire", KEYS[1], ARGV[2])
else
	return 0
end
`

	// ES 索引 Mapping 定义
	// settings 必须与 mapping 同时下发：索引建成后分片数与副本数无法修改
	// id 用 long 对应 Go 侧 int64，username 用 lowercase normalizer 让前缀匹配与大小写解耦
	ES_INDEX_MAPPING = `{
		"settings": {
			"number_of_shards": 1,
			"number_of_replicas": 0,
			"analysis": {
				"normalizer": {
					"lowercase_normalizer": {
						"type": "custom",
						"filter": ["lowercase"]
					}
				}
			}
		},
		"mappings": {
			"properties": {
				"id": { "type": "long" },
				"title": { "type": "text", "analyzer": "ik_smart", "search_analyzer": "ik_smart" },
				"content": { "type": "text", "analyzer": "ik_smart", "search_analyzer": "ik_smart" },
				"user_id": { "type": "long" },
				"username": { "type": "keyword", "normalizer": "lowercase_normalizer" },
				"category_name": { "type": "keyword" },
				"sub_category_name": { "type": "keyword" },
				"tags": {
					"type": "text",
					"analyzer": "ik_smart",
					"search_analyzer": "ik_smart",
					"fields": {
						"keyword": { "type": "keyword", "ignore_above": 256 }
					}
				},
				"status": { "type": "integer" },
				"views": { "type": "integer" },
				"like_count": { "type": "integer" },
				"collect_count": { "type": "integer" },
				"author_follow_count": { "type": "integer" },
				"create_at": { "type": "date", "format": "yyyy-MM-dd HH:mm:ss" },
				"update_at": { "type": "date", "format": "yyyy-MM-dd HH:mm:ss" },
				"ai_score": { "type": "float" },
				"user_score": { "type": "float" },
				"ai_comment_count": { "type": "integer" },
				"user_comment_count": { "type": "integer" }
			}
		}
	}`
)
