package rpcserver

import (
	"context"
	"net"
	"strconv"
	"strings"
	"testing"

	"app/common/constants"
	"app/common/utils"
	"app/internal/config"
	"app/internal/rpc/gozero/sqltoolspb"
	"app/internal/svc"

	"github.com/stretchr/testify/assert"
	"github.com/stretchr/testify/require"
	"go.opentelemetry.io/otel"
	oteltrace "go.opentelemetry.io/otel/trace"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/metadata"
	"google.golang.org/grpc/test/bufconn"
)

type grpcTestSqlToolsModel struct{}

// GetTableSchemas 返回固定表结构，供 gRPC 端到端测试不依赖真实数据库
func (grpcTestSqlToolsModel) GetTableSchemas(_ context.Context, tableNames []string) (map[string][]constants.SqlToolsColumnInfo, error) {
	result := make(map[string][]constants.SqlToolsColumnInfo, len(tableNames))
	for _, tableName := range tableNames {
		result[tableName] = []constants.SqlToolsColumnInfo{
			{Name: "id", Type: "bigint", Key: "PRI", Comment: "主键"},
		}
	}
	return result, nil
}

// CountRows 返回固定表行数，供 gRPC 端到端测试不依赖真实数据库
func (grpcTestSqlToolsModel) CountRows(_ context.Context, tableNames []string) (map[string]int64, error) {
	result := make(map[string]int64, len(tableNames))
	for _, tableName := range tableNames {
		result[tableName] = 3
	}
	return result, nil
}

func newTestServerConfig(port int, accessLog bool) config.Config {
	return config.Config{
		Grpc: config.GrpcConfig{Server: config.GrpcServerConfig{Enabled: true, Port: port, AccessLog: accessLog}},
		InternalToken: config.InternalTokenConfig{
			Secret:     "unit-test-secret-unit-test-secret",
			Expiration: 60000,
		},
		Nacos: config.NacosConfig{ServiceName: "gozero"},
	}
}

func TestServerLifecycleStartAndGracefulClose(t *testing.T) {
	probe, err := net.Listen("tcp", "127.0.0.1:0")
	assert.NoError(t, err)
	freePort := probe.Addr().(*net.TCPAddr).Port
	_ = probe.Close()

	logger, logDir := testLoggerWithDir(t)
	svcCtx := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background(), Config: newTestServerConfig(freePort, true)},
		LoggerContext:  &svc.LoggerContext{Logger: logger},
	}
	srv := NewServer(svcCtx, svcCtx.Config, logger)
	assert.NoError(t, srv.Start())
	assert.Equal(t, freePort, srv.Port())

	// 同一端口重复绑定应失败，供启动降级路径断言
	srv2 := NewServer(svcCtx, svcCtx.Config, logger)
	assert.Error(t, srv2.Start())
	srv2.Close()

	logs := readLogFile(t, logDir)
	assert.Contains(t, logs, "[gRPC] server started service=gozero listen=0.0.0.0:")

	srv.Close()
	srv.Close()

	lis, err := net.Listen("tcp", net.JoinHostPort("0.0.0.0", strconv.Itoa(freePort)))
	assert.NoError(t, err)
	_ = lis.Close()
}

func TestEndToEndBufconnTraceAndContextAcrossInterceptors(t *testing.T) {
	exporter := setupOTelTestProvider(t)
	logger, logDir := testLoggerWithDir(t)
	cfg := newTestServerConfig(0, true)
	svcCtx := &svc.ServiceContext{
		RuntimeContext: &svc.RuntimeContext{Context: context.Background(), Config: cfg},
		ModelContext:   &svc.ModelContext{SqlToolsModel: grpcTestSqlToolsModel{}},
		LoggerContext:  &svc.LoggerContext{Logger: logger},
	}
	srv := NewServer(svcCtx, svcCtx.Config, logger)
	assert.NotNil(t, srv.grpcServer)

	lis := bufconn.Listen(1024 * 1024)
	go func() { _ = srv.grpcServer.Serve(lis) }()
	defer srv.Close()
	defer func() { _ = lis.Close() }()

	conn, err := grpc.NewClient("passthrough:///bufnet",
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithContextDialer(func(ctx context.Context, _ string) (net.Conn, error) { return lis.DialContext(ctx) }),
	)
	assert.NoError(t, err)
	defer conn.Close()

	tokenUtil, err := utils.NewInternalTokenUtil(cfg.InternalToken.Secret, cfg.InternalToken.Expiration)
	assert.NoError(t, err)
	jwtToken, err := tokenUtil.GenerateInternalToken(123, "fastapi")
	assert.NoError(t, err)

	// 构造上游 traceparent 并通过 metadataCarrier 注入出站 metadata
	parentTraceID, err := oteltrace.TraceIDFromHex("4bf92f3577b34da6a3ce929d0e0e4736")
	assert.NoError(t, err)
	parentSpanID, err := oteltrace.SpanIDFromHex("00f067aa0ba902b7")
	assert.NoError(t, err)
	parentSpanCtx := oteltrace.NewSpanContext(oteltrace.SpanContextConfig{
		TraceID: parentTraceID, SpanID: parentSpanID, TraceFlags: oteltrace.FlagsSampled, Remote: true,
	})
	parentCtx := oteltrace.ContextWithRemoteSpanContext(context.Background(), parentSpanCtx)
	md := metadata.MD{}
	otel.GetTextMapPropagator().Inject(parentCtx, metadataCarrier(md))
	md.Set("internal-token", "Bearer "+jwtToken)
	md.Set("x-user-id", "123")
	md.Set("x-username", "carol")
	outCtx := metadata.NewOutgoingContext(context.Background(), md)

	cli := sqltoolspb.NewSqlToolsInternalServiceClient(conn)
	chatTable := "chat_messages"
	resp, err := cli.GetTables(outCtx, &sqltoolspb.GetTablesRequest{
		Body: &sqltoolspb.GozeroSqlToolsInternalTablesGetRequest{Table: &chatTable},
	})
	assert.NoError(t, err)
	require.Len(t, resp.Data, 1)
	assert.Equal(t, "chat_messages", resp.Data[0].Table)

	// 校验服务端 L9 日志行中的 trace_id 与上游 trace_id 一致
	logs := readLogFile(t, logDir)
	var matchedLine string
	for _, line := range strings.Split(logs, "\n") {
		if strings.Contains(line, sqltoolspb.SqlToolsInternalService_GetTables_FullMethodName) && strings.Contains(line, "code=OK") {
			matchedLine = line
		}
	}
	assert.NotEmpty(t, matchedLine)
	assert.Contains(t, matchedLine, parentTraceID.String())

	spans := exporter.GetSpans()
	serverSpanSeen := false
	for _, s := range spans {
		if s.SpanKind == oteltrace.SpanKindServer && s.SpanContext.TraceID().String() == parentTraceID.String() {
			serverSpanSeen = true
		}
	}
	assert.True(t, serverSpanSeen)
}

func TestServerLifecycleEdgeBranches(t *testing.T) {
	var nilSrv *Server
	assert.Error(t, nilSrv.Start())
	nilSrv.Close()
	assert.Equal(t, 0, nilSrv.Port())

	logger, _ := testLoggerWithDir(t)
	// 非法令牌密钥使 tokenUtil 为 nil 分支降级，端口与服务名缺省回落默认值，Close 在未 Start 时安全执行
	cfg := newTestServerConfig(0, false)
	cfg.InternalToken.Secret = "short"
	srv := NewServer(&svc.ServiceContext{}, cfg, logger)
	assert.Equal(t, constants.GRPCDefaultServerPort, srv.Port())
	srv.Close()

	// nil grpcServer 的 Server Start 报错，Close 安全返回
	broken := &Server{}
	assert.Error(t, broken.Start())
	broken.Close()
}
