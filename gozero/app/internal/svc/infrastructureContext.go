package svc

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"app/common/constants"
	"app/common/mq"
	"app/common/utils"
	"app/internal/config"

	_ "github.com/go-sql-driver/mysql"
	"github.com/nacos-group/nacos-sdk-go/v2/clients"
	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"github.com/nacos-group/nacos-sdk-go/v2/common/constant"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"github.com/olivere/elastic/v7"
	"github.com/redis/go-redis/v9"
	"github.com/zeromicro/go-zero/core/logx"
	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

var detectLocalIP = getLocalIPv4Address

// nacosGRPCRetryInitialBackoff gRPC 元数据补写后台重试初始退避
const nacosGRPCRetryInitialBackoff = 200 * time.Millisecond

// nacosGRPCRetryMaxBackoff gRPC 元数据补写后台重试最大退避
const nacosGRPCRetryMaxBackoff = 5 * time.Second

// sleepBeforeNacosRetry 注册重试前的可取消等待函数，返回 false 表示上下文已取消，测试可替换为不等待实现
var sleepBeforeNacosRetry = func(ctx context.Context, d time.Duration) bool {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-timer.C:
		return true
	case <-ctx.Done():
		return false
	}
}

// nacosBackgroundRunner 后台补注册的启动函数，测试可替换为同步执行以避免并发
var nacosBackgroundRunner = func(logger *utils.ZeroLogger, taskName string, task func()) {
	utils.SafeGo(logger, taskName, task)
}

// 初始化基础设施上下文
func newInfrastructureContext(c config.Config, logger *utils.ZeroLogger) *InfrastructureContext {
	mysqlConn := initSqlx(c, logger)
	initChatMessagesTable(logger, mysqlConn)
	initRealtimeTables(logger, mysqlConn)

	esClient := initES(c, logger)
	ensureESIndexes(logger, esClient)

	regState := &nacosRegistrationState{}
	return &InfrastructureContext{
		MySQLConn:         mysqlConn,
		RawMySQL:          initRawMysql(c, logger),
		ESClient:          esClient,
		RabbitMQPublisher: initRabbitMQ(c, logger),
		RedisClient:       initRedis(c, logger),
		NamingClient:      initNacosWithState(c, logger, regState),
		nacosReg:          regState,
	}
}

// initRawMysql 初始化标准库 MySQL 连接（供 SQL 工具等动态列查询手动扫描结果）
func initRawMysql(c config.Config, logger *utils.ZeroLogger) *sql.DB {
	dsn := buildMysqlDsn(c)
	if dsn == "" {
		logger.Warning(constants.RAW_MYSQL_CONFIG_MISSING_DEGRADE)
		return nil
	}
	rawDB, err := sql.Open(constants.SQL_TOOLS_MYSQL_DRIVER, dsn)
	if err != nil {
		logger.Error(constants.SQL_TOOLS_QUERY_FAILED + ": " + err.Error())
		return nil
	}
	rawDB.SetMaxOpenConns(10)
	rawDB.SetMaxIdleConns(5)
	return rawDB
}

// SetNotificationConsumer 装配通知消费者，基础设施已关闭时直接关闭新消费者避免泄漏
func (ic *InfrastructureContext) SetNotificationConsumer(consumer *mq.Consumer) {
	if ic == nil || consumer == nil {
		return
	}
	ic.consumerMu.Lock()
	if ic.infrastructureClosed {
		ic.consumerMu.Unlock()
		consumer.Close()
		return
	}
	ic.NotificationConsumer = consumer
	ic.consumerMu.Unlock()
}

// SetESSyncConsumer 装配 ES 同步消费者，基础设施已关闭时直接关闭新消费者避免泄漏
func (ic *InfrastructureContext) SetESSyncConsumer(consumer *mq.Consumer) {
	if ic == nil || consumer == nil {
		return
	}
	ic.consumerMu.Lock()
	if ic.infrastructureClosed {
		ic.consumerMu.Unlock()
		consumer.Close()
		return
	}
	ic.ESSyncConsumer = consumer
	ic.consumerMu.Unlock()
}

// Close 关闭基础设施连接
func (ic *InfrastructureContext) Close() {
	if ic == nil {
		return
	}
	ic.consumerMu.Lock()
	ic.infrastructureClosed = true
	notificationConsumer := ic.NotificationConsumer
	esSyncConsumer := ic.ESSyncConsumer
	ic.NotificationConsumer = nil
	ic.ESSyncConsumer = nil
	ic.consumerMu.Unlock()
	if notificationConsumer != nil {
		notificationConsumer.Close()
	}
	if esSyncConsumer != nil {
		esSyncConsumer.Close()
	}

	// ES 客户端有 sniff/healthcheck 后台协程，必须显式停止
	if ic.ESClient != nil {
		ic.ESClient.Stop()
	}

	// 先取消 Nacos 后台补注册与 grpc_port 补写重试，再关闭命名客户端，避免后台协程在关闭后继续写注册中心
	if ic.nacosReg != nil {
		ic.nacosReg.stop()
	}

	// Nacos 命名客户端持有 gRPC 连接与实例心跳，需显式释放
	if ic.NamingClient != nil {
		ic.NamingClient.CloseClient()
	}

	if ic.RawMySQL != nil {
		if err := ic.RawMySQL.Close(); err != nil {
			logx.Errorf(constants.MYSQL_CLOSE_FAIL, err)
		}
	}

	if ic.RedisClient != nil {
		if err := ic.RedisClient.Close(); err != nil {
			logx.Errorf(constants.REDIS_CLOSE_FAIL, err)
		}
	}

	if ic.RabbitMQPublisher != nil {
		ic.RabbitMQPublisher.Close()
	}
}

// 初始化MySQL连接
func initSqlx(c config.Config, logger *utils.ZeroLogger) sqlx.SqlConn {
	dsn := buildMysqlDsn(c)
	if dsn == "" {
		logger.Warning(constants.MYSQL_CONFIG_MISSING_DEGRADE)
		return nil
	}

	sqlConf := c.Database.Mysql
	// 配置 SQL 日志：关闭普通日志时仅保留慢查询日志
	if !sqlConf.LogEnabled {
		sqlx.DisableStmtLog()
	}
	sqlx.SetSlowThreshold(sqlConf.GetSlowThreshold())

	return sqlx.NewMysql(dsn)
}

// 初始化需要的表结构
func initChatMessagesTable(logger *utils.ZeroLogger, conn sqlx.SqlConn) {
	if conn == nil {
		return
	}

	ctx, cancel := context.WithTimeout(context.Background(), constants.DDLOperationTimeout)
	defer cancel()

	if _, err := conn.ExecCtx(ctx, constants.CREATE_CHAT_MESSAGES_TABLE_SQL); err != nil {
		logger.Errorf(constants.ENSURE_CHAT_MESSAGES_TABLE_FAIL, err)
		return
	}

	logger.Info(constants.ENSURE_CHAT_MESSAGES_TABLE_SUCCESS)
}

func initRealtimeTables(logger *utils.ZeroLogger, conn sqlx.SqlConn) {
	if conn == nil {
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), constants.DDLOperationTimeout)
	defer cancel()
	tables := []struct {
		name string
		ddl  string
	}{
		{name: "realtime_user_cursors", ddl: constants.CREATE_REALTIME_USER_CURSORS_TABLE_SQL},
		{name: "user_notifications", ddl: constants.CREATE_USER_NOTIFICATIONS_TABLE_SQL},
		{name: "realtime_connections", ddl: constants.CREATE_REALTIME_CONNECTIONS_TABLE_SQL},
	}
	allSucceeded := true
	for _, table := range tables {
		if _, err := conn.ExecCtx(ctx, table.ddl); err != nil {
			allSucceeded = false
			if logger != nil {
				logger.Errorf(constants.ENSURE_REALTIME_TABLES_FAIL, table.name, err)
			}
			continue
		}
	}
	if allSucceeded && logger != nil {
		logger.Info(constants.ENSURE_REALTIME_TABLES_SUCCESS)
	}
}

// ensureESIndexes 在启动期确保文章索引存在
// 索引名与 mapping 均来自常量，与数仓同步任务里的创建逻辑保持一致，重复创建前先判存在
func ensureESIndexes(logger *utils.ZeroLogger, client *elastic.Client) {
	if client == nil {
		return
	}

	ctx, cancel := context.WithTimeout(context.Background(), constants.DDLOperationTimeout)
	defer cancel()

	exists, err := client.IndexExists(constants.ES_ARTICLES_INDEX_NAME).Do(ctx)
	if err != nil {
		logger.Errorf(constants.ENSURE_ES_INDEX_FAIL, err)
		return
	}
	if exists {
		return
	}

	if _, createErr := client.CreateIndex(constants.ES_ARTICLES_INDEX_NAME).
		BodyString(constants.ES_INDEX_MAPPING).Do(ctx); createErr != nil {
		logger.Errorf(constants.ENSURE_ES_INDEX_FAIL, createErr)
		return
	}

	logger.Info(constants.ENSURE_ES_INDEX_SUCCESS)
}

// 构建 MySQL DSN
func buildMysqlDsn(c config.Config) string {
	mysqlConf := c.Database.Mysql
	if mysqlConf.Host == "" || mysqlConf.Port == 0 || mysqlConf.Username == "" || mysqlConf.Dbname == "" {
		return ""
	}

	charset := mysqlConf.Charset
	if charset == "" {
		charset = "utf8mb4"
	}
	loc := mysqlConf.Loc
	if loc == "" {
		loc = "Local"
	}

	return fmt.Sprintf("%s:%s@tcp(%s:%d)/%s?charset=%s&parseTime=True&loc=%s",
		mysqlConf.Username,
		mysqlConf.Password,
		mysqlConf.Host,
		mysqlConf.Port,
		mysqlConf.Dbname,
		charset,
		loc,
	)
}

// 初始化 ElasticSearch 客户端
func initES(c config.Config, logger *utils.ZeroLogger) *elastic.Client {
	esConf := c.Database.ES
	if esConf.Host == "" || esConf.Port == 0 {
		logger.Warning(constants.ES_CONFIG_MISSING_DEGRADE)
		return nil
	}

	esURL := fmt.Sprintf("http://%s:%d", esConf.Host, esConf.Port)
	esLogger := &esLoggerAdapter{logger: logger}
	opts := []elastic.ClientOptionFunc{
		elastic.SetURL(esURL),
		elastic.SetSniff(esConf.Sniff),
		// SetMaxRetries 在 olivere/elastic v7 中标记废弃，但当前仍依赖其重试语义，替换为自定义 Retry 实现会影响 ES 寻址行为，这里显式保留并忽略废弃告警
		//nolint:staticcheck // SA1019: 保留 olivere/elastic 内置重试策略
		elastic.SetMaxRetries(constants.ESMaxRetries),
		elastic.SetHealthcheckInterval(constants.ESHealthcheckInterval),
		elastic.SetGzip(true),
		elastic.SetHealthcheckTimeoutStartup(constants.ESHealthcheckTimeoutStartup),
		elastic.SetErrorLog(esLogger),
		elastic.SetInfoLog(esLogger),
	}
	if esConf.Username != "" {
		opts = append(opts, elastic.SetBasicAuth(esConf.Username, esConf.Password))
	}

	client, err := elastic.NewClient(opts...)
	if err != nil {
		logger.Errorf(constants.ES_CLIENT_INIT_FAIL, err)
		panic(err)
	}
	return client
}

// 初始化 RabbitMQ 发布者
func initRabbitMQ(c config.Config, logger *utils.ZeroLogger) *mq.Publisher {
	mqConf := c.MQ
	if mqConf.Host == "" || mqConf.Port == 0 {
		logger.Warning(constants.RABBITMQ_CONFIG_MISSING_DEGRADE)
		return nil
	}

	url := buildRabbitMQURL(mqConf)

	publisher, err := mq.NewPublisher(url)
	if err != nil {
		logger.Errorf(constants.RABBITMQ_CONNECTION_INIT_FAIL, err)
		panic(err)
	}

	logger.Info(constants.RABBITMQ_CONNECT_SUCCESS)
	return publisher
}

func buildRabbitMQURL(mqConf config.MQConfig) string {
	vhost := mqConf.Vhost
	if vhost == "" {
		vhost = "/"
	}
	return fmt.Sprintf("amqp://%s:%s@%s:%d/%s",
		mqConf.Username, mqConf.Password, mqConf.Host, mqConf.Port, trimSlashPrefix(vhost))
}

// nacosRegistrationState 保存首次 Nacos 注册参数与共享元数据状态，保证后台补注册与 gRPC 重注册参数一致并支持统一取消
type nacosRegistrationState struct {
	mu           sync.Mutex
	param        vo.RegisterInstanceParam
	valid        bool
	ctx          context.Context
	cancel       context.CancelFunc
	stopped      bool
	grpcRetrying bool
}

// lifecycleCtx 返回后台注册任务的取消上下文，已停止时返回 false
func (s *nacosRegistrationState) lifecycleCtx() (context.Context, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.stopped {
		return nil, false
	}
	if s.ctx == nil {
		s.ctx, s.cancel = context.WithCancel(context.Background())
	}
	return s.ctx, true
}

// stop 标记停止并取消所有挂起的 Nacos 后台重试与退避等待，幂等安全
func (s *nacosRegistrationState) stop() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.stopped = true
	if s.cancel != nil {
		s.cancel()
	}
}

// 初始化 Nacos 客户端并注册当前实例
func initNacos(c config.Config, logger *utils.ZeroLogger) naming_client.INamingClient {
	return initNacosWithState(c, logger, nil)
}

// initNacosWithState 初始化 Nacos 客户端并把首次注册参数记入共享状态，供后续 gRPC metadata 重注册复用
func initNacosWithState(c config.Config, logger *utils.ZeroLogger, state *nacosRegistrationState) naming_client.INamingClient {
	nacosConf := c.Nacos
	if nacosConf.IpAddr == "" || nacosConf.Port == 0 {
		logger.Warning(constants.NACOS_CONFIG_MISSING_DEGRADE)
		return nil
	}

	serverConfigs := []constant.ServerConfig{{
		IpAddr: nacosConf.IpAddr,
		Port:   uint64(nacosConf.Port),
	}}
	clientConfig := constant.ClientConfig{
		NamespaceId:         nacosConf.Namespace,
		Username:            nacosConf.Username,
		Password:            nacosConf.Password,
		TimeoutMs:           constants.NacosClientTimeoutMs,
		NotLoadCacheAtStart: true,
		LogLevel:            "error",
		CacheDir:            resolveNacosWritableDir(constants.NacosCacheDirName, nacosConf.CacheDir, logger),
		LogDir:              resolveNacosWritableDir(constants.NacosLogDirName, nacosConf.LogDir, logger),
	}

	namingClient, err := clients.NewNamingClient(vo.NacosClientParam{
		ClientConfig:  &clientConfig,
		ServerConfigs: serverConfigs,
	})
	if err != nil {
		logger.Errorf(constants.NACOS_CLIENT_INIT_FAIL, err)
		panic(err)
	}

	registerNacosInstanceWithState(namingClient, c, logger, state)
	return namingClient
}

// nacosInstanceRegistrar 抽象 Nacos 实例注册能力，便于测试注册重试与降级分支
type nacosInstanceRegistrar interface {
	RegisterInstance(param vo.RegisterInstanceParam) (bool, error)
}

// registerNacosInstance 注册当前实例到 Nacos，失败按固定间隔重试，重试耗尽只告警降级，不阻断服务启动
func registerNacosInstance(client nacosInstanceRegistrar, c config.Config, logger *utils.ZeroLogger) {
	registerNacosInstanceWithState(client, c, logger, nil)
}

// registerNacosInstanceWithState 注册实例并维护共享注册状态，后台补注册每次读取最新参数避免覆盖 grpc_port
func registerNacosInstanceWithState(client nacosInstanceRegistrar, c config.Config, logger *utils.ZeroLogger, state *nacosRegistrationState) {
	nacosConf := c.Nacos
	if client == nil || nacosConf.ServiceName == "" || c.Port <= 0 {
		return
	}

	// 网关以容器运行，注册地址必须是容器能回连的地址，固定 127.0.0.1 会让网关连到容器自身，显式配置 SERVER_IP 时以它为准，未指定（空、0.0.0.0）则自动探测本机 IP
	registerIP := resolveNacosRegisterIP(c.Host)
	if registerIP == "" {
		logger.Warning(constants.NACOS_REGISTER_IP_MISSING_DEGRADE)
		return
	}

	param := vo.RegisterInstanceParam{
		Ip:          registerIP,
		Port:        uint64(c.Port),
		ServiceName: nacosConf.ServiceName,
		GroupName:   nacosConf.GroupName,
		ClusterName: nacosConf.ClusterName,
		Weight:      1.0,
		Enable:      true,
		Healthy:     true,
		Ephemeral:   true,
	}
	if state != nil {
		state.mu.Lock()
		state.param = param
		state.valid = true
		state.mu.Unlock()
	}
	currentParam := func() vo.RegisterInstanceParam {
		if state == nil {
			return param
		}
		state.mu.Lock()
		defer state.mu.Unlock()
		return state.param
	}

	registered, lastErr := tryRegisterNacosInstance(context.Background(), client, currentParam, constants.NacosRegisterRetries, logger)
	if registered {
		return
	}

	logger.Errorf(constants.NACOS_REGISTER_FAIL,
		nacosConf.ServiceName, registerIP, c.Port, nacosConf.GroupName, lastErr)
	logger.Warning(constants.NACOS_REGISTER_DEGRADE_WARNING)

	// Nacos 启动慢于本服务时，启动阶段的重试可能全部落空，转入后台继续补注册，避免实例永久不被网关发现
	nacosBackgroundRunner(logger, constants.NacosRegisterTaskName, func() {
		bgCtx := context.Background()
		if state != nil {
			sctx, active := state.lifecycleCtx()
			if !active {
				return
			}
			bgCtx = sctx
		}
		if retried, _ := tryRegisterNacosInstance(bgCtx, client, currentParam, constants.NacosRegisterBackgroundRetries, logger); !retried && bgCtx.Err() == nil && logger != nil {
			logger.Errorf(constants.NACOS_REGISTER_BACKGROUND_GIVE_UP_ERROR, nacosConf.ServiceName, registerIP, c.Port)
		}
	})
}

// MergeNacosGRPCMetadata 在 gRPC 端口绑定成功后把 grpc_port 合并进注册参数并立即重注册；失败返回 false 并启动带退避的后台持续重试直到成功或服务关闭
func (ic *InfrastructureContext) MergeNacosGRPCMetadata(grpcPort int, logger *utils.ZeroLogger) bool {
	if ic == nil || ic.NamingClient == nil || ic.nacosReg == nil || grpcPort <= 0 || grpcPort > 65535 {
		return false
	}

	state := ic.nacosReg
	ctx, active := state.lifecycleCtx()
	if !active {
		return false
	}

	state.mu.Lock()
	if !state.valid {
		state.mu.Unlock()
		return false
	}
	param := state.param
	metadataMap := make(map[string]string, len(param.Metadata)+1)
	for k, v := range param.Metadata {
		metadataMap[k] = v
	}
	metadataMap[constants.GRPCInstanceMetadataPortKey] = strconv.Itoa(grpcPort)
	param.Metadata = metadataMap
	state.param = param
	state.mu.Unlock()

	ok, err := ic.NamingClient.RegisterInstance(param)
	if err == nil && ok {
		if logger != nil {
			logger.Infof(constants.GRPCNacosMetadataSuccessLog, param.ServiceName, grpcPort)
		}
		return true
	}
	if logger != nil {
		logger.Warningf(constants.GRPCNacosMetadataFailLog, param.ServiceName, grpcPort, true, err)
	}

	state.mu.Lock()
	alreadyRetrying := state.grpcRetrying
	state.grpcRetrying = true
	state.mu.Unlock()
	if !alreadyRetrying {
		nacosBackgroundRunner(logger, "nacos-grpc-metadata-retry", func() {
			ic.retryNacosGRPCMetadata(ctx, state, logger)
		})
	}
	return false
}

// retryNacosGRPCMetadata 后台按指数退避持续补写 grpc_port 直至成功或上下文取消，期间每次读取最新注册参数避免覆盖并发更新
func (ic *InfrastructureContext) retryNacosGRPCMetadata(ctx context.Context, state *nacosRegistrationState, logger *utils.ZeroLogger) {
	defer func() {
		state.mu.Lock()
		state.grpcRetrying = false
		state.mu.Unlock()
	}()

	backoff := nacosGRPCRetryInitialBackoff
	for {
		if !sleepBeforeNacosRetry(ctx, backoff) {
			return
		}
		state.mu.Lock()
		if !state.valid {
			state.mu.Unlock()
			return
		}
		param := state.param
		state.mu.Unlock()

		ok, err := ic.NamingClient.RegisterInstance(param)
		if err == nil && ok {
			port, _ := strconv.Atoi(param.Metadata[constants.GRPCInstanceMetadataPortKey])
			if logger != nil {
				logger.Infof(constants.GRPCNacosMetadataSuccessLog, param.ServiceName, port)
			}
			return
		}
		if logger != nil {
			port, _ := strconv.Atoi(param.Metadata[constants.GRPCInstanceMetadataPortKey])
			logger.Warningf(constants.GRPCNacosMetadataFailLog, param.ServiceName, port, ctx.Err() == nil, err)
		}
		backoff *= 2
		if backoff > nacosGRPCRetryMaxBackoff {
			backoff = nacosGRPCRetryMaxBackoff
		}
	}
}

// tryRegisterNacosInstance 按固定间隔尝试注册，成功返回 true，重试耗尽或 ctx 取消返回 false 与最后错误
func tryRegisterNacosInstance(
	ctx context.Context,
	client nacosInstanceRegistrar,
	paramFn func() vo.RegisterInstanceParam,
	attempts int,
	logger *utils.ZeroLogger,
) (bool, error) {
	var lastErr error
	for attempt := 1; attempt <= attempts; attempt++ {
		if err := ctx.Err(); err != nil {
			return false, err
		}
		param := paramFn()
		ok, err := client.RegisterInstance(param)
		if err == nil && ok {
			if logger != nil {
				logger.Infof(constants.NACOS_REGISTERED_MESSAGE, param.Ip, param.Port)
			}
			return true, nil
		}
		if err == nil {
			err = errors.New("nacos register returned false")
		}
		lastErr = err
		if logger != nil {
			logger.Warningf(constants.NACOS_REGISTER_RETRY_WARNING, attempt, attempts, err)
		}
		if attempt < attempts && !sleepBeforeNacosRetry(ctx, constants.NacosRegisterRetryInterval) {
			return false, lastErr
		}
	}

	return false, lastErr
}

// resolveNacosWritableDir 返回可写的 Nacos SDK 目录，配置目录不可写时回退系统临时目录，避免容器内非 root 用户写 SDK 日志失败
func resolveNacosWritableDir(kind string, configuredPath string, logger *utils.ZeroLogger) string {
	fallbackPath := filepath.Join(os.TempDir(), constants.NacosTempDirName, kind)
	candidates := []string{fallbackPath}
	if configuredPath != "" {
		candidates = []string{configuredPath, fallbackPath}
	}

	var lastErr error
	for _, candidate := range candidates {
		if err := ensureWritableDir(candidate); err != nil {
			lastErr = err
			logger.Warningf(constants.NACOS_DIR_UNUSABLE_WARNING, candidate, err)
			continue
		}
		if configuredPath != "" && candidate != configuredPath {
			logger.Warningf(constants.NACOS_DIR_FALLBACK_WARNING, configuredPath, candidate)
		}
		return candidate
	}

	logger.Errorf(constants.NACOS_DIR_UNAVAILABLE_ERROR, kind, lastErr)
	return fallbackPath
}

// ensureWritableDir 创建目录并写入探针文件确认可写，MkdirAll 成功不代表当前用户对目录有写权限
func ensureWritableDir(dir string) error {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}

	probe, err := os.CreateTemp(dir, ".write-probe-")
	if err != nil {
		return err
	}
	probePath := probe.Name()
	if err := probe.Close(); err != nil {
		return err
	}

	return os.Remove(probePath)
}

// 初始化 Redis 客户端
func initRedis(c config.Config, logger *utils.ZeroLogger) *redis.Client {
	redisConf := c.Database.Redis
	if redisConf.Host == "" || redisConf.Port == 0 {
		logger.Warning(constants.REDIS_CONFIG_MISSING_DEGRADE)
		return nil
	}

	db, _ := strconv.Atoi(redisConf.DB)
	client := redis.NewClient(&redis.Options{
		Addr:     fmt.Sprintf("%s:%d", redisConf.Host, redisConf.Port),
		Username: redisConf.Username,
		Password: redisConf.Password,
		DB:       db,
	})

	ctx, cancel := context.WithTimeout(context.Background(), constants.RedisConnectTimeout)
	defer cancel()
	if err := client.Ping(ctx).Err(); err != nil {
		logger.Errorf(constants.REDIS_INIT_FAIL, err)
		panic(err)
	}

	logger.Infof(constants.REDIS_CONNECT_SUCCESS, redisConf.Host, redisConf.Port, db)
	return client
}

// resolveNacosRegisterIP 确定 Nacos 注册 IP，优先取配置的监听地址，未指定或全零地址时自动探测本机 IP
func resolveNacosRegisterIP(listenHost string) string {
	listenHost = strings.TrimSpace(listenHost)
	if listenHost != "" && !isUnspecifiedHost(listenHost) {
		return listenHost
	}

	if localIP, err := detectLocalIP(); err == nil && localIP != "" {
		return localIP
	}
	return listenHost
}

// isUnspecifiedHost 判断主机地址是否为空串或 0.0.0.0、:: 等未指定地址
func isUnspecifiedHost(host string) bool {
	switch strings.TrimSpace(host) {
	case "", "0.0.0.0", "::", "[::]":
		return true
	default:
		return false
	}
}

// getLocalIPv4Address 遍历网卡获取首个已启用且非回环的 IPv4 地址
func getLocalIPv4Address() (string, error) {
	interfaces, err := net.Interfaces()
	if err != nil {
		return "", err
	}

	for _, iface := range interfaces {
		if iface.Flags&net.FlagUp == 0 || iface.Flags&net.FlagLoopback != 0 {
			continue
		}

		addrs, err := iface.Addrs()
		if err != nil {
			continue
		}

		for _, addr := range addrs {
			var ip net.IP
			switch value := addr.(type) {
			case *net.IPNet:
				ip = value.IP
			case *net.IPAddr:
				ip = value.IP
			}
			if ip == nil {
				continue
			}
			ip = ip.To4()
			if ip == nil || ip.IsLoopback() {
				continue
			}
			return ip.String(), nil
		}
	}

	return "", fmt.Errorf(constants.LOCAL_IPV4_ADDRESS_NOT_FOUND_ERROR)
}

// trimSlashPrefix 去除字符串开头的斜杠，用于拼接 RabbitMQ 连接地址中的 vhost
func trimSlashPrefix(value string) string {
	if len(value) > 0 && value[0] == '/' {
		return value[1:]
	}
	return value
}

// 将 ES 客户端运行期日志适配转发到 ZeroLogger 输出
type esLoggerAdapter struct {
	logger *utils.ZeroLogger
}

// Printf 将 ES 客户端运行期日志路由到 ZeroLogger，未持有时退化为 logx
func (l *esLoggerAdapter) Printf(format string, v ...interface{}) {
	if l != nil && l.logger != nil {
		l.logger.Infof(format, v...)
		return
	}
	logx.Infof(format, v...)
}
