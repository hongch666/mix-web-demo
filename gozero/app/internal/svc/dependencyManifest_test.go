package svc

import (
	"database/sql"
	"strings"
	"testing"

	"app/common/mq"
	commontestkit "app/common/testkit"

	"github.com/nacos-group/nacos-sdk-go/v2/clients/naming_client"
	goredis "github.com/redis/go-redis/v9"
	"github.com/zeromicro/go-zero/core/stores/sqlx"
)

// manifestNamingClient 依赖清单校验使用的 Nacos 客户端替身
type manifestNamingClient struct {
	naming_client.INamingClient
}

// manifestSqlConn 依赖清单校验使用的 sqlx 连接替身
type manifestSqlConn struct {
	sqlx.SqlConn
}

// validManifestInfrastructure 构造必需依赖齐备的基础设施上下文
func validManifestInfrastructure(t *testing.T) *InfrastructureContext {
	t.Helper()
	rawDB, err := sql.Open("mysql", "user:pass@tcp(127.0.0.1:1)/db")
	if err != nil {
		t.Fatalf("创建标准库连接失败: %v", err)
	}
	t.Cleanup(func() { _ = rawDB.Close() })
	redisClient := goredis.NewClient(&goredis.Options{Addr: "127.0.0.1:1", Protocol: 2})
	t.Cleanup(func() { _ = redisClient.Close() })
	return &InfrastructureContext{
		NamingClient:      &manifestNamingClient{},
		MySQLConn:         &manifestSqlConn{},
		ESClient:          commontestkit.NewFakeESClient(t, nil),
		RabbitMQPublisher: &mq.Publisher{},
		RedisClient:       redisClient,
		RawMySQL:          rawDB,
	}
}

// recoverValidateDependencies 执行依赖清单校验并返回是否发生 panic 及消息
func recoverValidateDependencies(infra *InfrastructureContext) (panicked bool, message string) {
	defer func() {
		if recovered := recover(); recovered != nil {
			panicked = true
			if text, ok := recovered.(string); ok {
				message = text
			} else {
				message = "panic"
			}
		}
	}()
	validateDependencies(infra)
	return panicked, ""
}

// TestValidateDependenciesAcceptsCompleteAndOptionalDegraded 校验完整依赖与仅可选依赖缺失时均可启动
func TestValidateDependenciesAcceptsCompleteAndOptionalDegraded(t *testing.T) {
	full := validManifestInfrastructure(t)
	if panicked, message := recoverValidateDependencies(full); panicked {
		t.Fatalf("依赖齐备不应 panic: %s", message)
	}

	degraded := &InfrastructureContext{
		NamingClient: &manifestNamingClient{},
		MySQLConn:    &manifestSqlConn{},
		ESClient:     commontestkit.NewFakeESClient(t, nil),
	}
	if panicked, message := recoverValidateDependencies(degraded); panicked {
		t.Fatalf("可选依赖缺失不应 panic: %s", message)
	}
}

// TestValidateDependenciesPanicsWhenRequiredMissing 校验必需依赖缺失时 panic 并指出缺失项
func TestValidateDependenciesPanicsWhenRequiredMissing(t *testing.T) {
	cases := []struct {
		name      string
		mutate    func(*InfrastructureContext)
		wantNames []string
	}{
		{name: "服务发现缺失", mutate: func(ic *InfrastructureContext) { ic.NamingClient = nil }, wantNames: []string{"nacos"}},
		{name: "MySQL 缺失", mutate: func(ic *InfrastructureContext) { ic.MySQLConn = nil }, wantNames: []string{"mysql"}},
		{name: "ES 缺失", mutate: func(ic *InfrastructureContext) { ic.ESClient = nil }, wantNames: []string{"elasticsearch"}},
		{
			name: "全部必需依赖缺失",
			mutate: func(ic *InfrastructureContext) {
				ic.NamingClient = nil
				ic.MySQLConn = nil
				ic.ESClient = nil
			},
			wantNames: []string{"nacos,mysql,elasticsearch"},
		},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			infra := validManifestInfrastructure(t)
			c.mutate(infra)
			panicked, message := recoverValidateDependencies(infra)
			if !panicked {
				t.Fatal("必需依赖缺失应 panic")
			}
			for _, name := range c.wantNames {
				if !strings.Contains(message, name) {
					t.Fatalf("panic 消息 %q 缺少缺失项 %q", message, name)
				}
			}
		})
	}
}
