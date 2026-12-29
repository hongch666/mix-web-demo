package svc

import (
	"context"
	"database/sql"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"app/common/constants"
	"app/common/mq"
	commontestkit "app/common/testkit"
	"app/common/utils"
	"app/internal/config"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	goredis "github.com/redis/go-redis/v9"
	"github.com/stretchr/testify/assert"
	"github.com/zeromicro/go-zero/core/stores/sqlx"
	"github.com/zeromicro/go-zero/rest"
)

// execRecordConn 记录启动期建表 SQL，未使用的方法由嵌入的接口兜底
type execRecordConn struct {
	sqlx.SqlConn
	queries []string
}

// ExecCtx 记录执行的 DDL 语句并返回成功结果
func (c *execRecordConn) ExecCtx(_ context.Context, query string, _ ...any) (sql.Result, error) {
	c.queries = append(c.queries, query)
	return nil, nil
}

// TestInitRealtimeTablesCreatesAllRealtimeSchemas 启动初始化应依次创建聊天、游标、通知与连接审计表
func TestInitRealtimeTablesCreatesAllRealtimeSchemas(t *testing.T) {
	conn := &execRecordConn{}
	logger := newTestLogger(t)

	initChatMessagesTable(logger, conn)
	initRealtimeTables(logger, conn)

	if len(conn.queries) != 4 {
		t.Fatalf("应执行 4 条建表语句，实际执行 %d 条", len(conn.queries))
	}
	expectedTables := []string{
		"CREATE TABLE IF NOT EXISTS chat_messages",
		"CREATE TABLE IF NOT EXISTS realtime_user_cursors",
		"CREATE TABLE IF NOT EXISTS user_notifications",
		"CREATE TABLE IF NOT EXISTS realtime_connections",
	}
	for index, table := range expectedTables {
		if !strings.Contains(conn.queries[index], table) {
			t.Fatalf("第 %d 条建表语句缺少 %s: %s", index, table, conn.queries[index])
		}
	}
}

// fakeNacosRegistrar 记录注册调用次数与参数，按预设错误序列返回结果
type fakeNacosRegistrar struct {
	errs     []error
	attempts int
	last     vo.RegisterInstanceParam
}

// RegisterInstance 按调用次序返回预设错误，序列用尽后返回成功
func (f *fakeNacosRegistrar) RegisterInstance(param vo.RegisterInstanceParam) (bool, error) {
	f.attempts++
	f.last = param
	if f.attempts <= len(f.errs) {
		return false, f.errs[f.attempts-1]
	}
	return true, nil
}

// newTestLogger 创建写入临时目录的日志实例，测试结束关闭句柄
func newTestLogger(t *testing.T) *utils.ZeroLogger {
	t.Helper()

	logger, err := utils.NewZeroLogger(t.TempDir())
	if err != nil {
		t.Fatalf("创建测试日志实例失败: %v", err)
	}
	t.Cleanup(func() {
		if err := logger.Close(); err != nil {
			t.Logf("关闭测试日志实例失败: %v", err)
		}
	})

	return logger
}

// stubDetectLocalIP 固定本机 IP 探测结果，避免测试依赖真实网卡
func stubDetectLocalIP(t *testing.T, ip string) {
	t.Helper()

	original := detectLocalIP
	detectLocalIP = func() (string, error) { return ip, nil }
	t.Cleanup(func() { detectLocalIP = original })
}

// stubNacosRetrySleep 记录重试等待次数并跳过真实等待
func stubNacosRetrySleep(t *testing.T) *int {
	t.Helper()

	sleeps := 0
	original := sleepBeforeNacosRetry
	sleepBeforeNacosRetry = func(context.Context, time.Duration) bool { sleeps++; return true }
	t.Cleanup(func() { sleepBeforeNacosRetry = original })

	return &sleeps
}

// stubNacosBackgroundRunner 把后台补注册改为同步执行，避免测试与 goroutine 并发读写
func stubNacosBackgroundRunner(t *testing.T) {
	t.Helper()

	original := nacosBackgroundRunner
	nacosBackgroundRunner = func(_ *utils.ZeroLogger, _ string, task func()) { task() }
	t.Cleanup(func() { nacosBackgroundRunner = original })
}

// newRegisterTestConfig 构造注册逻辑所需的最小配置
func newRegisterTestConfig() config.Config {
	return config.Config{
		RestConf: rest.RestConf{Host: "0.0.0.0", Port: 8082},
		Nacos: config.NacosConfig{
			IpAddr:      "127.0.0.1",
			Port:        8848,
			ServiceName: "gozero",
			GroupName:   "DEFAULT_GROUP",
			ClusterName: "DEFAULT",
		},
	}
}

// TestResolveNacosWritableDirKeepsConfiguredPath 配置目录可写时直接使用配置路径
func TestResolveNacosWritableDirKeepsConfiguredPath(t *testing.T) {
	configured := filepath.Join(t.TempDir(), "nacos", constants.NacosLogDirName)

	got := resolveNacosWritableDir(constants.NacosLogDirName, configured, newTestLogger(t))

	if got != configured {
		t.Fatalf("应返回配置路径 %s，实际 %s", configured, got)
	}
	if info, err := os.Stat(got); err != nil || !info.IsDir() {
		t.Fatalf("配置路径应已被创建为目录: err=%v", err)
	}
}

// TestResolveNacosWritableDirFallsBackWhenConfiguredPathUnusable 配置目录无法创建时回退到系统临时目录
func TestResolveNacosWritableDirFallsBackWhenConfiguredPathUnusable(t *testing.T) {
	blocker := filepath.Join(t.TempDir(), "blocker")
	if err := os.WriteFile(blocker, []byte("x"), 0o600); err != nil {
		t.Fatalf("准备阻塞文件失败: %v", err)
	}
	configured := filepath.Join(blocker, constants.NacosCacheDirName)
	expected := filepath.Join(os.TempDir(), constants.NacosTempDirName, constants.NacosCacheDirName)

	got := resolveNacosWritableDir(constants.NacosCacheDirName, configured, newTestLogger(t))

	if got != expected {
		t.Fatalf("应回退到 %s，实际 %s", expected, got)
	}
	if info, err := os.Stat(got); err != nil || !info.IsDir() {
		t.Fatalf("回退目录应已被创建: err=%v", err)
	}
}

// TestResolveNacosWritableDirUsesFallbackWhenPathEmpty 未配置目录时直接使用系统临时目录
func TestResolveNacosWritableDirUsesFallbackWhenPathEmpty(t *testing.T) {
	expected := filepath.Join(os.TempDir(), constants.NacosTempDirName, constants.NacosLogDirName)

	got := resolveNacosWritableDir(constants.NacosLogDirName, "", newTestLogger(t))

	if got != expected {
		t.Fatalf("应返回 %s，实际 %s", expected, got)
	}
}

// TestRegisterNacosInstanceRetriesThenDegrades 注册持续失败时先启动阶段重试再后台补注册，全程不 panic
func TestRegisterNacosInstanceRetriesThenDegrades(t *testing.T) {
	stubDetectLocalIP(t, "172.18.0.18")
	stubNacosBackgroundRunner(t)
	sleeps := stubNacosRetrySleep(t)
	totalAttempts := constants.NacosRegisterRetries + constants.NacosRegisterBackgroundRetries
	registrar := &fakeNacosRegistrar{errs: make([]error, totalAttempts)}
	for i := range registrar.errs {
		registrar.errs[i] = errors.New("client not connected")
	}

	registerNacosInstance(registrar, newRegisterTestConfig(), newTestLogger(t))

	if registrar.attempts != totalAttempts {
		t.Fatalf("应尝试 %d 次，实际 %d 次", totalAttempts, registrar.attempts)
	}
	if *sleeps != totalAttempts-2 {
		t.Fatalf("应等待 %d 次，实际 %d 次", totalAttempts-2, *sleeps)
	}
	if registrar.last.Ip != "172.18.0.18" || registrar.last.Port != 8082 || registrar.last.ServiceName != "gozero" {
		t.Fatalf("注册参数不符合配置: %+v", registrar.last)
	}
}

// TestRegisterNacosInstanceSucceedsInBackground 启动阶段失败后由后台补注册成功
func TestRegisterNacosInstanceSucceedsInBackground(t *testing.T) {
	stubDetectLocalIP(t, "172.18.0.18")
	stubNacosBackgroundRunner(t)
	stubNacosRetrySleep(t)
	registrar := &fakeNacosRegistrar{errs: make([]error, constants.NacosRegisterRetries+2)}
	for i := range registrar.errs {
		registrar.errs[i] = errors.New("client not connected")
	}

	registerNacosInstance(registrar, newRegisterTestConfig(), newTestLogger(t))

	expected := constants.NacosRegisterRetries + 3
	if registrar.attempts != expected {
		t.Fatalf("后台补注册成功后应停止，期望 %d 次，实际 %d 次", expected, registrar.attempts)
	}
}

// TestRegisterNacosInstanceStopsAfterSuccess 注册成功后立即返回，不再重试
func TestRegisterNacosInstanceStopsAfterSuccess(t *testing.T) {
	stubDetectLocalIP(t, "172.18.0.18")
	sleeps := stubNacosRetrySleep(t)
	registrar := &fakeNacosRegistrar{errs: []error{errors.New("client not connected")}}

	registerNacosInstance(registrar, newRegisterTestConfig(), newTestLogger(t))

	if registrar.attempts != 2 {
		t.Fatalf("应在第 2 次成功后停止，实际调用 %d 次", registrar.attempts)
	}
	if *sleeps != 1 {
		t.Fatalf("两次尝试之间应等待 1 次，实际 %d 次", *sleeps)
	}
}

// TestRegisterNacosInstanceSkipsWithoutServiceName 缺少服务名时不发起注册
func TestRegisterNacosInstanceSkipsWithoutServiceName(t *testing.T) {
	stubDetectLocalIP(t, "172.18.0.18")
	stubNacosRetrySleep(t)
	cfg := newRegisterTestConfig()
	cfg.Nacos.ServiceName = ""
	registrar := &fakeNacosRegistrar{}

	registerNacosInstance(registrar, cfg, newTestLogger(t))

	if registrar.attempts != 0 {
		t.Fatalf("缺少服务名时不应注册，实际调用 %d 次", registrar.attempts)
	}
}

// failingExecConn 始终返回预设错误的建表连接替身
type failingExecConn struct {
	sqlx.SqlConn
	err error
}

// ExecCtx 返回预设错误，用于覆盖建表失败分支
func (c *failingExecConn) ExecCtx(context.Context, string, ...any) (sql.Result, error) {
	return nil, c.err
}

// fakeNamingClient 记录关闭调用的 Nacos 客户端替身
type fakeNamingClient struct {
	naming_client.INamingClient
	closed bool
}

// CloseClient 记录客户端已被关闭
func (f *fakeNamingClient) CloseClient() {
	f.closed = true
}

// TestNewInfrastructureContextDegradesWithoutConfig 校验全部基础设施配置缺失时安全降级且不连接外部服务
func TestNewInfrastructureContextDegradesWithoutConfig(t *testing.T) {
	logger := newTestLogger(t)

	infra := newInfrastructureContext(config.Config{}, logger)
	if infra == nil {
		t.Fatal("基础设施上下文不应为空")
	}
	if infra.MySQLConn != nil || infra.RawMySQL != nil || infra.ESClient != nil ||
		infra.RabbitMQPublisher != nil || infra.RedisClient != nil || infra.NamingClient != nil {
		t.Fatalf("缺少配置时所有基础设施应为空: %+v", infra)
	}
	infra.Close()
}

// TestInfrastructureContextCloseReleasesAllResources 校验关闭时释放全部已装配资源
func TestInfrastructureContextCloseReleasesAllResources(t *testing.T) {
	esClient := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
	})
	rawDB, err := sql.Open("mysql", "user:pass@tcp(127.0.0.1:1)/db")
	if err != nil {
		t.Fatalf("创建标准库连接失败: %v", err)
	}
	redisClient := goredis.NewClient(&goredis.Options{Addr: "127.0.0.1:1"})
	namingClient := &fakeNamingClient{}
	consumer := &mq.Consumer{}
	esConsumer := &mq.Consumer{}

	infra := &InfrastructureContext{
		RawMySQL:             rawDB,
		ESClient:             esClient,
		RabbitMQPublisher:    &mq.Publisher{},
		RedisClient:          redisClient,
		NamingClient:         namingClient,
		NotificationConsumer: consumer,
		ESSyncConsumer:       esConsumer,
	}
	infra.Close()

	if !namingClient.closed {
		t.Fatal("关闭时应关闭 Nacos 命名客户端")
	}
	if infra.NotificationConsumer != nil || infra.ESSyncConsumer != nil {
		t.Fatal("关闭后应清空消费者引用")
	}
	infra.Close()
}

// TestInfrastructureContextConsumerSetters 覆盖消费者装配与已关闭状态下的拒绝分支
func TestInfrastructureContextConsumerSetters(t *testing.T) {
	var nilInfra *InfrastructureContext
	nilInfra.SetNotificationConsumer(&mq.Consumer{})
	nilInfra.SetESSyncConsumer(&mq.Consumer{})

	infra := &InfrastructureContext{}
	infra.SetNotificationConsumer(nil)
	infra.SetESSyncConsumer(nil)

	notificationConsumer := &mq.Consumer{}
	esConsumer := &mq.Consumer{}
	infra.SetNotificationConsumer(notificationConsumer)
	infra.SetESSyncConsumer(esConsumer)
	if infra.NotificationConsumer != notificationConsumer || infra.ESSyncConsumer != esConsumer {
		t.Fatal("未关闭时应保存消费者引用")
	}

	infra.Close()
	afterCloseNotification := &mq.Consumer{}
	afterCloseES := &mq.Consumer{}
	infra.SetNotificationConsumer(afterCloseNotification)
	infra.SetESSyncConsumer(afterCloseES)
	if infra.NotificationConsumer != nil || infra.ESSyncConsumer != nil {
		t.Fatal("关闭后不应再保存新消费者")
	}
}

// TestBuildMysqlDsnBranches 覆盖 DSN 缺失字段与默认字符集、时区分支
func TestBuildMysqlDsnBranches(t *testing.T) {
	base := config.Config{Database: config.DatabaseConfig{Mysql: config.MysqlConfig{
		Host: "127.0.0.1", Port: 3306, Username: "root", Password: "pwd", Dbname: "demo",
	}}}
	got := buildMysqlDsn(base)
	if got != "root:pwd@tcp(127.0.0.1:3306)/demo?charset=utf8mb4&parseTime=True&loc=Local" {
		t.Fatalf("默认 DSN 不正确: %s", got)
	}

	custom := base
	custom.Database.Mysql.Charset = "utf8"
	custom.Database.Mysql.Loc = "UTC"
	if got := buildMysqlDsn(custom); !strings.Contains(got, "charset=utf8&parseTime=True&loc=UTC") {
		t.Fatalf("自定义 DSN 不正确: %s", got)
	}

	for _, mutate := range []func(*config.MysqlConfig){
		func(m *config.MysqlConfig) { m.Host = "" },
		func(m *config.MysqlConfig) { m.Port = 0 },
		func(m *config.MysqlConfig) { m.Username = "" },
		func(m *config.MysqlConfig) { m.Dbname = "" },
	} {
		broken := base
		mutate(&broken.Database.Mysql)
		if got := buildMysqlDsn(broken); got != "" {
			t.Fatalf("缺失字段时 DSN 应为空: %s", got)
		}
	}
}

// TestInitSqlxAndRawMysqlReturnNonNilConnections 校验配置齐备时构造延迟连接且不触发网络拨号
func TestInitSqlxAndRawMysqlReturnNonNilConnections(t *testing.T) {
	logger := newTestLogger(t)
	cfg := config.Config{Database: config.DatabaseConfig{Mysql: config.MysqlConfig{
		Host: "127.0.0.1", Port: 3306, Username: "root", Password: "pwd", Dbname: "demo",
		LogEnabled: false, SlowThreshold: 100,
	}}}

	conn := initSqlx(cfg, logger)
	if conn == nil {
		t.Fatal("配置齐备时应创建 sqlx 连接")
	}
	raw := initRawMysql(cfg, logger)
	if raw == nil {
		t.Fatal("配置齐备时应创建标准库连接")
	}
	t.Cleanup(func() { _ = raw.Close() })

	cfg.Database.Mysql.LogEnabled = true
	if logConn := initSqlx(cfg, logger); logConn == nil {
		t.Fatal("开启 SQL 日志时也应创建 sqlx 连接")
	}
}

// TestInitTablesHandlesNilAndFailures 覆盖建表连接为空与执行失败分支
func TestInitTablesHandlesNilAndFailures(t *testing.T) {
	logger := newTestLogger(t)
	initChatMessagesTable(logger, nil)
	initRealtimeTables(logger, nil)

	failing := &failingExecConn{err: errors.New("ddl failed")}
	initChatMessagesTable(logger, failing)
	initRealtimeTables(logger, failing)
	initRealtimeTables(nil, failing)
}

// TestEnsureESIndexesBranches 覆盖 ES 客户端为空、索引存在、创建成功与失败分支
func TestEnsureESIndexesBranches(t *testing.T) {
	logger := newTestLogger(t)
	ensureESIndexes(logger, nil)

	t.Run("索引已存在", func(t *testing.T) {
		client := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusOK)
				return
			}
			t.Fatalf("索引已存在时不应创建: %s %s", r.Method, r.URL.Path)
		})
		ensureESIndexes(logger, client)
	})

	t.Run("索引缺失时创建", func(t *testing.T) {
		created := false
		client := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusNotFound)
				return
			}
			created = true
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"acknowledged":true}`))
		})
		ensureESIndexes(logger, client)
		if !created {
			t.Fatal("索引缺失时应创建索引")
		}
	})

	t.Run("检查索引失败", func(t *testing.T) {
		client := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(http.StatusInternalServerError)
			_, _ = w.Write([]byte(`{"error":"check failed"}`))
		})
		ensureESIndexes(logger, client)
	})

	t.Run("创建索引失败", func(t *testing.T) {
		client := commontestkit.NewFakeESClient(t, func(w http.ResponseWriter, r *http.Request) {
			if r.Method == http.MethodHead {
				w.WriteHeader(http.StatusNotFound)
				return
			}
			w.WriteHeader(http.StatusInternalServerError)
			_, _ = w.Write([]byte(`{"error":"create failed"}`))
		})
		ensureESIndexes(logger, client)
	})
}

// TestInitESMissingAndSuccessBranches 覆盖 ES 配置缺失降级与客户端创建成功分支
func TestInitESMissingAndSuccessBranches(t *testing.T) {
	logger := newTestLogger(t)
	if client := initES(config.Config{}, logger); client != nil {
		t.Fatal("缺少 ES 配置时应返回 nil")
	}

	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"name":"fake","cluster_name":"fake","cluster_uuid":"fake","version":{"number":"7.10.0"},"tagline":"You Know, for Search"}`))
	}))
	t.Cleanup(server.Close)
	parsed, err := url.Parse(server.URL)
	if err != nil {
		t.Fatalf("解析测试服务地址失败: %v", err)
	}
	host, portText, err := net.SplitHostPort(parsed.Host)
	if err != nil {
		t.Fatalf("解析测试服务端口失败: %v", err)
	}
	port, err := strconv.Atoi(portText)
	if err != nil {
		t.Fatalf("转换测试服务端口失败: %v", err)
	}
	cfg := config.Config{Database: config.DatabaseConfig{ES: config.ESConfig{
		Host: host, Port: port, Username: "elastic", Password: "pwd",
	}}}
	client := initES(cfg, logger)
	if client == nil {
		t.Fatal("配置齐备时应创建 ES 客户端")
	}
	client.Stop()
}

// TestBuildRabbitMQURLAndTrimSlashPrefix 覆盖 vhost 缺省、带斜杠与去除前缀分支
func TestBuildRabbitMQURLAndTrimSlashPrefix(t *testing.T) {
	if got := buildRabbitMQURL(config.MQConfig{Username: "u", Password: "p", Host: "h", Port: 5672}); got != "amqp://u:p@h:5672/" {
		t.Fatalf("默认 vhost 地址不正确: %s", got)
	}
	if got := buildRabbitMQURL(config.MQConfig{Username: "u", Password: "p", Host: "h", Port: 5672, Vhost: "/demo"}); got != "amqp://u:p@h:5672/demo" {
		t.Fatalf("自定义 vhost 地址不正确: %s", got)
	}
	if got := trimSlashPrefix("/demo"); got != "demo" {
		t.Fatalf("应去掉开头斜杠: %s", got)
	}
	if got := trimSlashPrefix("demo"); got != "demo" {
		t.Fatalf("无斜杠时不应改动: %s", got)
	}
	if got := trimSlashPrefix(""); got != "" {
		t.Fatalf("空串应保持为空: %s", got)
	}
}

// TestInitInfrastructureMissingConfigs 覆盖 MQ、Redis 与 Nacos 配置缺失降级分支
func TestInitInfrastructureMissingConfigs(t *testing.T) {
	logger := newTestLogger(t)
	if publisher := initRabbitMQ(config.Config{}, logger); publisher != nil {
		t.Fatal("缺少 MQ 配置时应返回 nil")
	}
	if client := initNacos(config.Config{}, logger); client != nil {
		t.Fatal("缺少 Nacos 配置时应返回 nil")
	}
	if client := initRedis(config.Config{}, logger); client != nil {
		t.Fatal("缺少 Redis 配置时应返回 nil")
	}
	if db := initRawMysql(config.Config{}, logger); db != nil {
		t.Fatal("缺少 MySQL 配置时标准库连接应为 nil")
	}
}

// TestResolveNacosRegisterIPBranches 覆盖显式地址、未指定地址与本机探测失败分支
func TestResolveNacosRegisterIPBranches(t *testing.T) {
	if got := resolveNacosRegisterIP("10.0.0.5"); got != "10.0.0.5" {
		t.Fatalf("显式监听地址应直接返回: %s", got)
	}
	for _, host := range []string{"", "0.0.0.0", "::", "[::]"} {
		if !isUnspecifiedHost(host) {
			t.Fatalf("%q 应判定为未指定地址", host)
		}
	}
	if isUnspecifiedHost("127.0.0.1") {
		t.Fatal("127.0.0.1 不是未指定地址")
	}

	stubDetectLocalIP(t, "172.18.0.18")
	if got := resolveNacosRegisterIP("0.0.0.0"); got != "172.18.0.18" {
		t.Fatalf("未指定地址应探测本机 IP: %s", got)
	}
	if got := resolveNacosRegisterIP(""); got != "172.18.0.18" {
		t.Fatalf("空地址应探测本机 IP: %s", got)
	}

	original := detectLocalIP
	detectLocalIP = func() (string, error) { return "", errors.New("no interface") }
	t.Cleanup(func() { detectLocalIP = original })
	if got := resolveNacosRegisterIP("0.0.0.0"); got != "0.0.0.0" {
		t.Fatalf("探测失败应回退监听地址: %s", got)
	}
}

// TestRegisterNacosInstanceSkipsWhenRegisterIPMissing 校验无法确定注册 IP 时放弃注册
func TestRegisterNacosInstanceSkipsWhenRegisterIPMissing(t *testing.T) {
	stubDetectLocalIP(t, "")
	original := detectLocalIP
	detectLocalIP = func() (string, error) { return "", errors.New("no interface") }
	t.Cleanup(func() { detectLocalIP = original })

	cfg := newRegisterTestConfig()
	cfg.Host = ""
	registrar := &fakeNacosRegistrar{}
	registerNacosInstance(registrar, cfg, newTestLogger(t))
	if registrar.attempts != 0 {
		t.Fatalf("缺少注册 IP 时不应发起注册，实际 %d 次", registrar.attempts)
	}
}

// TestRegisterNacosInstanceSkipsInvalidInputs 校验空客户端、空服务名与非正端口直接跳过
func TestRegisterNacosInstanceSkipsInvalidInputs(t *testing.T) {
	registerNacosInstance(nil, newRegisterTestConfig(), newTestLogger(t))
	cfg := newRegisterTestConfig()
	cfg.Nacos.ServiceName = ""
	registerNacosInstance(&fakeNacosRegistrar{}, cfg, newTestLogger(t))
	cfg = newRegisterTestConfig()
	cfg.Port = 0
	registerNacosInstance(&fakeNacosRegistrar{}, cfg, newTestLogger(t))
}

// TestEnsureWritableDirRejectsBlockedPath 校验父路径为文件时创建目录失败
func TestEnsureWritableDirRejectsBlockedPath(t *testing.T) {
	blocker := filepath.Join(t.TempDir(), "blocker")
	if err := os.WriteFile(blocker, []byte("x"), 0o600); err != nil {
		t.Fatalf("准备阻塞文件失败: %v", err)
	}
	if err := ensureWritableDir(filepath.Join(blocker, "child")); err == nil {
		t.Fatal("父路径为文件时创建目录应失败")
	}
}

// TestEsLoggerAdapterPrintf 校验日志适配器在缺少日志实例时退化为 logx 且支持正常转发
func TestEsLoggerAdapterPrintf(t *testing.T) {
	var nilAdapter *esLoggerAdapter
	nilAdapter.Printf("nil adapter %s", "ok")
	(&esLoggerAdapter{}).Printf("nil logger %s", "ok")
	(&esLoggerAdapter{logger: newTestLogger(t)}).Printf("with logger %s", "ok")
}

// TestGetLocalIPv4AddressRunsWithoutNetwork 校验本机 IPv4 探测返回有效地址或明确错误
func TestGetLocalIPv4AddressRunsWithoutNetwork(t *testing.T) {
	ip, err := getLocalIPv4Address()
	if err != nil {
		if !strings.Contains(err.Error(), constants.LOCAL_IPV4_ADDRESS_NOT_FOUND_ERROR) {
			t.Fatalf("错误信息不符合预期: %v", err)
		}
		return
	}
	if parsed := net.ParseIP(ip); parsed == nil || parsed.To4() == nil {
		t.Fatalf("探测结果不是 IPv4 地址: %s", ip)
	}
}

// TestCloseWithoutNilSafety 校验 nil 接收方关闭不 panic
func TestCloseWithoutNilSafety(t *testing.T) {
	var infra *InfrastructureContext
	infra.Close()
}

type grpcMetaNamingClient struct {
	naming_client.INamingClient
	mu       sync.Mutex
	params   []vo.RegisterInstanceParam
	errCount int
}

func (f *grpcMetaNamingClient) RegisterInstance(param vo.RegisterInstanceParam) (bool, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.params = append(f.params, param)
	if f.errCount > 0 {
		f.errCount--
		return false, errors.New("register rpc failed")
	}
	return true, nil
}

func (f *grpcMetaNamingClient) lastParam() vo.RegisterInstanceParam {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.params[len(f.params)-1]
}

// TestMergeNacosGRPCMetadataKeepsIPPortAndSurvivesBackgroundRetry 校验补写 grpc_port 后 IP 与 HTTP 端口不变且后台补注册不覆盖元数据
func TestMergeNacosGRPCMetadataKeepsIPPortAndSurvivesBackgroundRetry(t *testing.T) {
	stubDetectLocalIP(t, "172.18.0.25")
	stubNacosRetrySleep(t)
	originalRunner := nacosBackgroundRunner
	var backgroundTasks []func()
	nacosBackgroundRunner = func(_ *utils.ZeroLogger, _ string, task func()) {
		backgroundTasks = append(backgroundTasks, task)
	}
	t.Cleanup(func() { nacosBackgroundRunner = originalRunner })

	fakeClient := &grpcMetaNamingClient{errCount: constants.NacosRegisterRetries + 1}
	state := &nacosRegistrationState{}
	cfg := newRegisterTestConfig()
	cfg.Nacos.GroupName = "DEFAULT_GROUP"
	registerNacosInstanceWithState(fakeClient, cfg, newTestLogger(t), state)

	assert.Equal(t, 1, len(backgroundTasks))
	state.mu.Lock()
	_, hasPort := state.param.Metadata[constants.GRPCInstanceMetadataPortKey]
	state.mu.Unlock()
	assert.False(t, hasPort)

	// 首次重注册接口报错返回 false，但共享参数已写入 grpc_port
	ic := &InfrastructureContext{NamingClient: fakeClient, nacosReg: state}
	logger := newTestLogger(t)
	assert.False(t, ic.MergeNacosGRPCMetadata(18082, logger))
	assert.True(t, ic.MergeNacosGRPCMetadata(18082, logger))

	last := fakeClient.lastParam()
	assert.Equal(t, "172.18.0.25", last.Ip)
	assert.Equal(t, uint64(8082), last.Port)
	assert.Equal(t, "18082", last.Metadata[constants.GRPCInstanceMetadataPortKey])

	// 触发挂起的后台补注册，最终发出的参数仍带 grpc_port
	countBefore := len(fakeClient.params)
	backgroundTasks[0]()
	assert.Greater(t, len(fakeClient.params), countBefore)
	assert.Equal(t, "18082", fakeClient.lastParam().Metadata[constants.GRPCInstanceMetadataPortKey])

	// 非法入参保护
	assert.False(t, (*InfrastructureContext)(nil).MergeNacosGRPCMetadata(18082, logger))
	assert.False(t, (&InfrastructureContext{}).MergeNacosGRPCMetadata(18082, logger))
	assert.False(t, ic.MergeNacosGRPCMetadata(0, logger))
	assert.False(t, ic.MergeNacosGRPCMetadata(70000, logger))
	invalidState := &nacosRegistrationState{valid: false}
	assert.False(t, (&InfrastructureContext{NamingClient: fakeClient, nacosReg: invalidState}).MergeNacosGRPCMetadata(18082, logger))
}

// metadataRetryNamingClient 按失败次数控制 RegisterInstance 成败，并通过通道通知成功与调用次数
type metadataRetryNamingClient struct {
	naming_client.INamingClient
	mu        sync.Mutex
	calls     int
	failTimes int
	params    []vo.RegisterInstanceParam
	okCh      chan struct{}
}

func (f *metadataRetryNamingClient) RegisterInstance(param vo.RegisterInstanceParam) (bool, error) {
	f.mu.Lock()
	f.calls++
	callNo := f.calls
	f.params = append(f.params, param)
	fail := f.failTimes < 0 || callNo <= f.failTimes
	f.mu.Unlock()
	if fail {
		return false, errors.New("nacos register transient error")
	}
	select {
	case f.okCh <- struct{}{}:
	default:
	}
	return true, nil
}

func (f *metadataRetryNamingClient) CloseClient() {}

func (f *metadataRetryNamingClient) snapshot() (int, vo.RegisterInstanceParam) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.calls, f.params[len(f.params)-1]
}

// TestMergeNacosGRPCMetadataRetriesAfterInitialFailure 校验首次补写失败后后台退避重试直至成功且保留 IP、HTTP 端口与原元数据
func TestMergeNacosGRPCMetadataRetriesAfterInitialFailure(t *testing.T) {
	logger := newTestLogger(t)
	origSleep := sleepBeforeNacosRetry
	sleepBeforeNacosRetry = func(context.Context, time.Duration) bool { return true }
	t.Cleanup(func() { sleepBeforeNacosRetry = origSleep })

	origRunner := nacosBackgroundRunner
	// 同步执行补写任务，避免 okCh 在 logger.Infof 之前触发导致后台日志与测试临时目录清理竞争
	nacosBackgroundRunner = func(_ *utils.ZeroLogger, _ string, task func()) { task() }
	t.Cleanup(func() { nacosBackgroundRunner = origRunner })

	fakeClient := &metadataRetryNamingClient{failTimes: 2, okCh: make(chan struct{}, 1)}
	state := &nacosRegistrationState{
		valid: true,
		param: vo.RegisterInstanceParam{
			Ip: "10.1.2.3", Port: 8082, ServiceName: "gozero", Metadata: map[string]string{"zone": "test"},
		},
	}
	ic := &InfrastructureContext{NamingClient: fakeClient, nacosReg: state}
	defer ic.Close()

	assert.False(t, ic.MergeNacosGRPCMetadata(18082, logger), "首次同步补写失败应立即返回 false")
	select {
	case <-fakeClient.okCh:
	case <-time.After(2 * time.Second):
		t.Fatal("后台退避重试未在超时内补写成功")
	}

	calls, last := fakeClient.snapshot()
	assert.Equal(t, 3, calls, "首次失败加两次重试后第三次成功")
	assert.Equal(t, "10.1.2.3", last.Ip)
	assert.Equal(t, uint64(8082), last.Port)
	assert.Equal(t, "18082", last.Metadata[constants.GRPCInstanceMetadataPortKey])
	assert.Equal(t, "test", last.Metadata["zone"])
}

// TestServiceContextCloseStopsNacosMetadataRetry 校验补写持续失败时去重启动单个后台任务且 ServiceContext.Close 立即终止重试
func TestServiceContextCloseStopsNacosMetadataRetry(t *testing.T) {
	logger := newTestLogger(t)
	origSleep := sleepBeforeNacosRetry
	waitEntered := make(chan struct{}, 1)
	sleepBeforeNacosRetry = func(ctx context.Context, _ time.Duration) bool {
		select {
		case waitEntered <- struct{}{}:
		default:
		}
		<-ctx.Done()
		return false
	}
	t.Cleanup(func() { sleepBeforeNacosRetry = origSleep })

	origRunner := nacosBackgroundRunner
	tasksStarted := 0
	taskDone := make(chan struct{}, 4)
	var runnerMu sync.Mutex
	nacosBackgroundRunner = func(_ *utils.ZeroLogger, _ string, task func()) {
		runnerMu.Lock()
		tasksStarted++
		runnerMu.Unlock()
		go func() {
			defer func() { taskDone <- struct{}{} }()
			task()
		}()
	}
	t.Cleanup(func() { nacosBackgroundRunner = origRunner })

	fakeClient := &metadataRetryNamingClient{failTimes: -1, okCh: make(chan struct{}, 1)}
	state := &nacosRegistrationState{
		valid: true,
		param: vo.RegisterInstanceParam{Ip: "10.1.2.3", Port: 8082, ServiceName: "gozero"},
	}
	ic := &InfrastructureContext{NamingClient: fakeClient, nacosReg: state}
	sc := &ServiceContext{InfrastructureContext: ic}

	assert.False(t, ic.MergeNacosGRPCMetadata(18082, logger))
	select {
	case <-waitEntered:
	case <-time.After(2 * time.Second):
		t.Fatal("后台重试应已进入退避等待")
	}

	// 重试进行中再次 Merge 失败不重复启动后台任务，且返回 false 表示尚未就绪
	assert.False(t, ic.MergeNacosGRPCMetadata(18082, logger))
	runnerMu.Lock()
	assert.Equal(t, 1, tasksStarted)
	runnerMu.Unlock()

	sc.Close()
	select {
	case <-taskDone:
	case <-time.After(2 * time.Second):
		t.Fatal("Close 后后台重试协程应及时退出")
	}
	calls, _ := fakeClient.snapshot()
	assert.Equal(t, 2, calls, "取消发生在退避等待阶段时不应再发起新的 RegisterInstance")

	// 停止后再次调用 Merge 直接返回 false 不发起注册
	assert.False(t, ic.MergeNacosGRPCMetadata(18082, logger))
	callsAfter, _ := fakeClient.snapshot()
	assert.Equal(t, 2, callsAfter)
}

func TestTryRegisterNacosInstanceContextCancelledBranches(t *testing.T) {
	fakeClient := &metadataRetryNamingClient{failTimes: -1, okCh: make(chan struct{}, 1)}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	ok, err := tryRegisterNacosInstance(ctx, fakeClient, func() vo.RegisterInstanceParam { return vo.RegisterInstanceParam{} }, 5, nil)
	assert.False(t, ok)
	assert.Error(t, err)
	fakeClient.mu.Lock()
	calls := fakeClient.calls
	fakeClient.mu.Unlock()
	assert.Equal(t, 0, calls, "上下文已取消时不应发起 RegisterInstance")

	// 退避等待被取消的分支
	origSleep := sleepBeforeNacosRetry
	sleepBeforeNacosRetry = func(context.Context, time.Duration) bool { return false }
	t.Cleanup(func() { sleepBeforeNacosRetry = origSleep })
	ok, _ = tryRegisterNacosInstance(context.Background(), fakeClient, func() vo.RegisterInstanceParam { return vo.RegisterInstanceParam{} }, 5, nil)
	assert.False(t, ok)
}
