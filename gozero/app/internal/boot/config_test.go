package boot

import (
	"os"
	"strings"
	"testing"

	"app/internal/config"

	"github.com/zeromicro/go-zero/core/conf"
)

// 验证该测试场景的预期行为

func TestExpandEnvWithDefaultsPrefersEnvValue(t *testing.T) {
	t.Setenv("CONFIG_TEST_HOST", "10.0.0.1")

	expanded := expandEnvWithDefaults("Host: ${CONFIG_TEST_HOST:127.0.0.1}\nPort: ${CONFIG_TEST_PORT:8082}\n")

	if !strings.Contains(expanded, "Host: 10.0.0.1") {
		t.Fatalf("环境变量未被优先使用: %s", expanded)
	}
	if !strings.Contains(expanded, "Port: 8082") {
		t.Fatalf("默认值未被应用: %s", expanded)
	}
}

// 验证该测试场景的预期行为

func TestExpandLineEnvQuotesNestedNumericValue(t *testing.T) {
	// 嵌套结构中的非白名单数字字段需要保持字符串类型
	quoted := expandLineEnv("    some_count: ${SOME_COUNT:5}")
	if !strings.Contains(quoted, "\"5\"") {
		t.Fatalf("嵌套数字字段未加引号: %s", quoted)
	}

	// port 属白名单字段，应保持数字类型不加引号
	portLine := expandLineEnv("    port: ${DB_PORT:3306}")
	if strings.Contains(portLine, "\"3306\"") {
		t.Fatalf("port 字段不应被加引号: %s", portLine)
	}
}

// 验证该测试场景的预期行为

func TestNormalizeModeValueMapsProdAlias(t *testing.T) {
	if got := normalizeModeValue("mode", "prod"); got != "pro" {
		t.Fatalf("prod 未转换为 pro: %s", got)
	}
	if got := normalizeModeValue("mode", "dev"); got != "dev" {
		t.Fatalf("dev 不应被修改: %s", got)
	}
	if got := normalizeModeValue("other", "prod"); got != "prod" {
		t.Fatalf("非 mode 字段不应被修改: %s", got)
	}
}

// 验证该测试场景的预期行为

func TestIsNumericAndIsQuoted(t *testing.T) {
	if !isNumeric("8082") || isNumeric("8082a") {
		t.Fatal("isNumeric 判断错误")
	}
	if !isQuoted("\"x\"") || !isQuoted("'x'") || isQuoted("x") {
		t.Fatal("isQuoted 判断错误")
	}
}

// 校验 ES DSL 日志开关能从配置文件经环境变量展开后正确装配，覆盖 YAML 占位符展开与结构体字段映射，避免开关写错字段名导致静默失效

func TestESDSLLogSwitchLoadedFromConfig(t *testing.T) {
	content, err := os.ReadFile("../../etc/application.yaml")
	if err != nil {
		t.Fatalf("读取配置文件失败: %v", err)
	}

	if !strings.Contains(string(content), "${DB_ES_DSL_LOG_ENABLED:false}") {
		t.Fatal("配置文件缺少 ES DSL 日志开关占位符")
	}

	t.Setenv("DB_ES_DSL_LOG_ENABLED", "true")

	var c config.Config
	if err := conf.LoadFromYamlBytes([]byte(expandEnvWithDefaults(string(content))), &c); err != nil {
		t.Fatalf("解析配置失败: %v", err)
	}

	if !c.Database.ES.DSLLogEnabled {
		t.Fatal("环境变量置为 true 时 ES DSL 日志开关未生效")
	}
}

func TestGRPCClientConfigLoadedFromEnv(t *testing.T) {
	content, err := os.ReadFile("../../etc/application.yaml")
	if err != nil {
		t.Fatalf("读取配置文件失败: %v", err)
	}
	t.Setenv("GRPC_CLIENT_ENABLED", "true")
	t.Setenv("GRPC_CLIENT_FALLBACK_HTTP", "false")
	t.Setenv("GRPC_CLIENT_TIMEOUT", "2500")

	var c config.Config
	if err := conf.LoadFromYamlBytes([]byte(expandEnvWithDefaults(string(content))), &c); err != nil {
		t.Fatalf("解析 gRPC 客户端配置失败: %v", err)
	}
	if !c.Grpc.Client.Enabled || c.Grpc.Client.FallbackHTTP || c.Grpc.Client.Timeout != 30000 {
		t.Fatalf("gRPC 客户端开关配置未生效或超时未使用 YAML 固定值 30000: %+v", c.Grpc.Client)
	}
}

func TestGRPCServerAndAccessLogConfigLoadedFromEnv(t *testing.T) {
	content, err := os.ReadFile("../../etc/application.yaml")
	if err != nil {
		t.Fatalf("读取配置文件失败: %v", err)
	}
	t.Setenv("GRPC_SERVER_ENABLED", "true")
	t.Setenv("GRPC_SERVER_PORT", "18099")
	t.Setenv("GRPC_SERVER_ACCESS_LOG", "true")
	t.Setenv("GRPC_CLIENT_ACCESS_LOG", "true")

	var c config.Config
	if err := conf.LoadFromYamlBytes([]byte(expandEnvWithDefaults(string(content))), &c); err != nil {
		t.Fatalf("解析 gRPC 配置失败: %v", err)
	}
	if !c.Grpc.Server.Enabled || c.Grpc.Server.Port != 18099 || !c.Grpc.Server.AccessLog || !c.Grpc.Client.AccessLog {
		t.Fatalf("gRPC 服务端与 accessLog 环境变量未生效: %+v", c)
	}
}

func TestGRPCClientTimeoutFixedInYaml(t *testing.T) {
	content, err := os.ReadFile("../../etc/application.yaml")
	if err != nil {
		t.Fatalf("读取配置文件失败: %v", err)
	}
	if strings.Contains(string(content), "${GRPC_CLIENT_TIMEOUT") {
		t.Fatal("yaml 中 gRPC timeout 应为固定数值 30000，不再使用环境变量占位")
	}

	t.Setenv("GRPC_CLIENT_TIMEOUT", "2500")
	var c config.Config
	if err := conf.LoadFromYamlBytes([]byte(expandEnvWithDefaults(string(content))), &c); err != nil {
		t.Fatalf("解析固定 gRPC 超时失败: %v", err)
	}
	if c.Grpc.Client.Timeout != 30000 {
		t.Fatalf("gRPC 超时应固定读取 yaml 30000ms，实际 %d", c.Grpc.Client.Timeout)
	}
	if c.Grpc.Client.MaxMessageSize != 33554432 || c.Grpc.Server.MaxMessageSize != 33554432 {
		t.Fatalf("yaml 应显式配置服务端与客户端消息上限 33554432，实际 client=%d server=%d", c.Grpc.Client.MaxMessageSize, c.Grpc.Server.MaxMessageSize)
	}
}
