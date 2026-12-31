// Code scaffolded by goctl. Safe to edit.

package config

import (
	"strings"
	"time"

	"github.com/zeromicro/go-zero/rest"
)

// 服务总配置，聚合 REST、任务调度、Nacos、存储、消息队列、日志与远程调用配置
type Config struct {
	rest.RestConf
	Prefix        string              `json:"prefix"`
	Task          TaskConfig          `json:"task"`
	Nacos         NacosConfig         `json:"nacos"`
	Database      DatabaseConfig      `json:"database"`
	MQ            MQConfig            `json:"mq"`
	Logs          LogsConfig          `json:"logs"`
	InternalToken InternalTokenConfig `json:"internal-token"`
	RemoteCall    RemoteCallConfig    `json:"remote-call"`
	Grpc          GrpcConfig          `json:"grpc"`
	Graphql       GraphqlConfig       `json:"graphql"`
	Realtime      RealtimeConfig      `json:"realtime"`
}

// GraphqlConfig 控制内部 GraphQL 子图的注册
type GraphqlConfig struct {
	Enabled bool `json:"enabled"`
}

// RealtimeConfig 实时通信相关配置
type RealtimeConfig struct {
	// InstanceID 连接审计实例标识，留空时使用 hostname:port
	InstanceID string `json:"instanceId"`
}

// TaskConfig 定时任务调度配置
type TaskConfig struct {
	// Enabled 为 false 时不注册本地 cron 任务，改由外部调度器（DolphinScheduler）触发 /task/* 接口
	Enabled bool `json:"enabled"`
}

// GrpcConfig gRPC 服务端与客户端分组配置（对应 yaml 的 grpc.server 与 grpc.client 子段）
type GrpcConfig struct {
	Server GrpcServerConfig `json:"server"` // gRPC 服务端配置
	Client GrpcClientConfig `json:"client"` // gRPC 客户端配置
}

// GrpcClientConfig gRPC 客户端开关、超时与失败回退 HTTP 参数
type GrpcClientConfig struct {
	Enabled        bool `json:"enabled"`        // 是否优先使用 gRPC 调用下游内部接口
	FallbackHTTP   bool `json:"fallbackHttp"`   // gRPC 失败时是否回退原 HTTP 接口（仅只读幂等接口开启）
	Timeout        int  `json:"timeout"`        // 单次 gRPC 调用超时毫秒（yaml 固定配置 30000）
	AccessLog      bool `json:"accessLog"`      // 是否打印 gRPC 客户端成功访问日志
	MaxMessageSize int  `json:"maxMessageSize"` // 客户端单次收发消息字节上限（yaml 固定 33554432）
}

// GrpcServerConfig gRPC 服务端开关、监听端口与访问日志开关参数
type GrpcServerConfig struct {
	Enabled        bool `json:"enabled"`        // 是否启动 gRPC 服务端
	Port           int  `json:"port"`           // gRPC 监听端口，默认 18082
	AccessLog      bool `json:"accessLog"`      // 是否打印 gRPC 服务端成功访问日志
	MaxMessageSize int  `json:"maxMessageSize"` // 服务端单次收发消息字节上限（yaml 固定 33554432）
}

// Nacos 注册中心连接参数与命名空间配置
type NacosConfig struct {
	IpAddr      string `json:"ipAddr"`
	Port        int    `json:"port"`
	Namespace   string `json:"namespace"`
	ServiceName string `json:"serviceName"`
	GroupName   string `json:"groupName"`
	ClusterName string `json:"clusterName"`
	Username    string `json:"username"`
	Password    string `json:"password"`
	CacheDir    string `json:"cacheDir"`
	LogDir      string `json:"logDir"`
}

// MySQL 连接参数与 SQL 日志开关、慢查询阈值配置
type MysqlConfig struct {
	Host          string `json:"host"`
	Port          int    `json:"port"`
	Username      string `json:"username"`
	Password      string `json:"password"`
	Dbname        string `json:"dbname"`
	Charset       string `json:"charset"`
	Loc           string `json:"loc"`
	LogEnabled    bool   `json:"sqlLogEnabled"` // SQL 普通日志开关，默认 true
	SlowThreshold int    `json:"slowThreshold"` // 慢查询阈值(毫秒)，默认 500
}

// GetSlowThreshold 获取慢查询阈值，返回 time.Duration，默认 500ms
func (m MysqlConfig) GetSlowThreshold() time.Duration {
	if m.SlowThreshold <= 0 {
		return 500 * time.Millisecond
	}
	return time.Duration(m.SlowThreshold) * time.Millisecond
}

// Elasticsearch 连接参数与查询 DSL 日志开关配置
type ESConfig struct {
	Host     string `json:"host"`
	Port     int    `json:"port"`
	Username string `json:"username"`
	Password string `json:"password"`
	Sniff    bool   `json:"sniff"`
	// DSLLogEnabled 查询 DSL 日志开关，默认关闭；开启后每次搜索输出一份等价请求体
	DSLLogEnabled bool `json:"dslLogEnabled"`
}

// 存储层配置集合，聚合 MySQL、ES 与 Redis
type DatabaseConfig struct {
	Mysql MysqlConfig `json:"mysql"`
	ES    ESConfig    `json:"es"`
	Redis RedisConfig `json:"redis"`
}

// Redis 连接参数配置
type RedisConfig struct {
	Host     string `json:"host"`
	Port     int    `json:"port"`
	Username string `json:"username"`
	Password string `json:"password"`
	DB       string `json:"db"`
}

// RabbitMQ 连接参数配置
type MQConfig struct {
	Username string `json:"username"`
	Password string `json:"password"`
	Host     string `json:"host"`
	Port     int    `json:"port"`
	Vhost    string `json:"vhost"`
}

// 内部服务调用令牌的密钥与过期时间配置
type InternalTokenConfig struct {
	Secret     string `json:"secret"`
	Expiration int64  `json:"expiration"`
}

// 日志文件输出配置
type LogsConfig struct {
	Path string `json:"path"`
	// 是否在日志行写入时间戳，容器部署置 false，时间由 Loki 采集侧提供
	IncludeTimestamp string `json:"include_timestamp"`
}

// TimestampEnabled 判断日志行是否写入时间戳，未配置时默认开启
func (l LogsConfig) TimestampEnabled() bool {
	value := strings.ToLower(strings.TrimSpace(l.IncludeTimestamp))
	return value != "false" && value != "0" && value != "no" && value != "off"
}

// 远程服务调用的超时、重试与退避策略配置，熔断由 httpc 按服务名内置的 breaker 承担
type RemoteCallConfig struct {
	Timeout        int `json:"timeout"`        // 请求超时时间（毫秒）
	MaxRetries     int `json:"maxRetries"`     // 最大重试次数
	InitialBackoff int `json:"initialBackoff"` // 初始退避时间（毫秒）
	MaxBackoff     int `json:"maxBackoff"`     // 最大退避时间（毫秒）
}
