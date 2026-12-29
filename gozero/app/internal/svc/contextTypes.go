package svc

import (
	"context"
	"database/sql"
	"sync"

	"app/common/cache"
	"app/common/mq"
	"app/common/redis"
	"app/common/utils"
	"app/internal/client/fastapiClient"
	"app/internal/client/nestjsClient"
	"app/internal/client/springClient"
	"app/internal/config"
	"app/internal/hub"
	"app/internal/types"
	"app/model/chatMessages"
	"app/model/search"
	"app/model/sqlTools"
	"app/model/userNotifications"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"github.com/olivere/elastic/v7"
	goredis "github.com/redis/go-redis/v9"
	"github.com/robfig/cron/v3"
	"github.com/zeromicro/go-zero/core/stores/sqlx"
	"github.com/zeromicro/go-zero/rest"
)

// RuntimeContext 保存服务级生命周期和配置
type RuntimeContext struct {
	Context context.Context
	Cancel  context.CancelFunc
	Config  config.Config
	// TaskScheduler 定时任务调度器，随 ServiceContext 生命周期启停
	TaskScheduler *cron.Cron
	// GRPCServer gRPC 服务端实例，随 ServiceContext.Close 统一优雅停止
	GRPCServer resourceCloser
	// ManualTaskExecutor 手动触发任务的有界并发执行器，Close 时在释放基础设施连接前 drain
	ManualTaskExecutor *utils.ManualTaskExecutor
}

// InfrastructureContext 保存数据库、消息队列和服务发现等基础设施依赖
type InfrastructureContext struct {
	MySQLConn sqlx.SqlConn
	// RawMySQL 标准库 MySQL 连接，供动态列 SQL（如 SQL 工具）手动扫描结果
	RawMySQL          *sql.DB
	ESClient          *elastic.Client
	RabbitMQPublisher *mq.Publisher
	RedisClient       *goredis.Client
	NamingClient      naming_client.INamingClient
	// NotificationConsumer 文章通知 MQ 消费者，由后台任务装配并通过互斥锁读写
	NotificationConsumer *mq.Consumer
	// ESSyncConsumer ES 同步 MQ 消费者，由后台任务装配并通过互斥锁读写
	ESSyncConsumer       *mq.Consumer
	consumerMu           sync.Mutex
	infrastructureClosed bool
	nacosReg             *nacosRegistrationState
}

// ModelContext 保存业务模型依赖
type ModelContext struct {
	ChatMessagesModel      chatMessages.ChatMessagesModel
	UserNotificationsModel userNotifications.UserNotificationsModel
	SqlToolsModel          sqlTools.SqlToolsModel
	SearchModel            search.SearchModel
	// SearchResultCache 搜索结果两级缓存，未装配（无 Redis）时为 nil，搜索链路直接回源
	SearchResultCache *cache.MultiLevelCache[*types.SearchArticlesResp]
}

// HubContext 保存实时通信相关依赖
type HubContext struct {
	WSHub              *hub.WSHub
	SSEHub             *hub.SSEHubManager
	RealtimeBus        *redis.PubSub
	RealtimeDispatcher *hub.ChatRealtimeDispatcher
	RealtimeAudit      *hub.AuditWriter
}

// ClientContext 保存内部服务客户端
type ClientContext struct {
	FastapiClient fastapiClient.Client
	NestjsClient  nestjsClient.Client
	SpringClient  springClient.Client
}

// LoggerContext 保存服务级日志依赖
type LoggerContext struct {
	Logger *utils.ZeroLogger
}

// MiddlewareContext 保存服务级中间件依赖
type MiddlewareContext struct {
	UserContextMiddleware     rest.Middleware
	AllowSelfMiddleware       rest.Middleware
	RequireAdminMiddleware    rest.Middleware
	RecoveryMiddleware        rest.Middleware
	InternalServiceMiddleware rest.Middleware
}
