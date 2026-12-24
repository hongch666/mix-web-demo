package rpcclient

import (
	"context"
	"errors"
	"fmt"
	"net"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	"app/common/constants"
	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/reflect/protoreflect"
)

const (
	defaultGRPCTimeout = 3 * time.Second
)

// ErrGRPCDisabled 表示 gRPC 客户端开关未启用，调用方应直接走 HTTP 路径
var ErrGRPCDisabled = errors.New("gRPC client disabled")

// Discovery 抽象 Nacos 实例查询能力，便于单测注入替身而不连接真实 Nacos
type Discovery interface {
	SelectInstances(param vo.SelectInstancesParam) ([]model.Instance, error)
}

// TokenGenerator 按用户 ID 与调用方服务名签发内部服务令牌
type TokenGenerator func(userID int64, serviceName string) (string, error)

// Config gRPC 客户端底座配置，使用基础类型与窄接口避免依赖 internal 包
type Config struct {
	Enabled           bool          // 是否启用 gRPC 优先调用
	FallbackHTTP      bool          // 只读幂等接口在瞬时失败或寻址失败时是否回退 HTTP
	Timeout           time.Duration // 单次 gRPC 调用超时时间，<=0 时使用默认 3 秒
	AccessLog         bool          // 是否打印每次成功调用的访问日志
	ServiceName       string        // 调用方自身服务名，用于内部令牌签发
	TargetServiceName string        // 默认目标下游服务名，CallUnary 显式传入目标时以入参为准
	Discovery         Discovery     // Nacos 服务发现查询接口
	Logger            *utils.ZeroLogger
	TokenGenerator    TokenGenerator    // 内部令牌签发函数，为 nil 时不注入 internal-token
	DialOptions       []grpc.DialOption // 追加的自定义 Dial 选项，测试可注入 bufconn 拨号器
}

// CallOptions 单次调用的业务属性与 HTTP 兜底信息
type CallOptions struct {
	Idempotent bool   // 是否只读幂等接口，非幂等接口严禁自动回退 HTTP
	HTTPMethod string // 兜底 HTTP 方法，仅用于日志摘要
	HTTPPath   string // 兜底 HTTP 路径，仅用于日志摘要
}

// fallbackDesc 返回 HTTP 方法加路径的可读描述
func (o CallOptions) fallbackDesc() string {
	return strings.TrimSpace(o.HTTPMethod + " " + o.HTTPPath)
}

// TargetNotFoundError 表示 Nacos 中没有可用的 gRPC 实例或实例发现失败，属于寻址失败
type TargetNotFoundError struct {
	ServiceName string
	Target      string
	Reason      string
}

// Error 实现 error 接口
func (e *TargetNotFoundError) Error() string {
	return fmt.Sprintf("gRPC target not found for %s: %s", e.ServiceName, e.Reason)
}

// CallError 包装一次已发出但未成功的 gRPC 调用错误，保留目标地址供日志与回退定位
type CallError struct {
	Target string
	Err    error
}

// Error 实现 error 接口
func (e *CallError) Error() string {
	return e.Err.Error()
}

// Unwrap 返回底层错误以支持 errors.Is / errors.As
func (e *CallError) Unwrap() error {
	return e.Err
}

// GRPCStatus 透传底层 gRPC 状态，保证 status.Code 对包装错误仍返回原始状态码
func (e *CallError) GRPCStatus() *status.Status {
	st, _ := status.FromError(e.Err)
	return st
}

// Client 通用 gRPC 客户端底座，负责寻址、长连接缓存、超时、OTel 与令牌拦截器注入
type Client struct {
	mu    sync.Mutex
	cfg   Config
	conns map[string]*grpc.ClientConn
	rr    atomic.Uint64
}

// NewClient 创建 gRPC 客户端底座，初始连接按需懒创建
func NewClient(cfg Config) *Client {
	c := &Client{
		cfg:   cfg,
		conns: make(map[string]*grpc.ClientConn),
	}
	if cfg.Logger != nil {
		cfg.Logger.Infof(constants.GRPCClientAssembleLog, c.logTargetService(cfg), cfg.Enabled, cfg.FallbackHTTP, cfg.AccessLog, c.timeoutMs(cfg))
	}
	return c
}

// Configure 更新运行期开关、超时与回退配置，保留连接缓存与已注入的基础设施依赖
func (c *Client) Configure(cfg Config) {
	if c == nil {
		return
	}
	c.mu.Lock()
	prev := c.cfg
	if cfg.Discovery == nil {
		cfg.Discovery = prev.Discovery
	}
	if cfg.Logger == nil {
		cfg.Logger = prev.Logger
	}
	if cfg.TokenGenerator == nil {
		cfg.TokenGenerator = prev.TokenGenerator
	}
	if cfg.ServiceName == "" {
		cfg.ServiceName = prev.ServiceName
	}
	if cfg.TargetServiceName == "" {
		cfg.TargetServiceName = prev.TargetServiceName
	}
	if cfg.DialOptions == nil {
		cfg.DialOptions = prev.DialOptions
	}
	c.cfg = cfg
	c.mu.Unlock()

	if cfg.Logger != nil {
		cfg.Logger.Infof(constants.GRPCClientAssembleLog, c.logTargetService(cfg), cfg.Enabled, cfg.FallbackHTTP, cfg.AccessLog, c.timeoutMs(cfg))
	}
}

// Snapshot 返回当前配置副本，供业务客户端读取开关状态
func (c *Client) Snapshot() Config {
	if c == nil {
		return Config{}
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.cfg
}

// logTargetService 返回日志展示用的目标下游服务名
func (c *Client) logTargetService(cfg Config) string {
	if cfg.TargetServiceName != "" {
		return cfg.TargetServiceName
	}
	return cfg.ServiceName
}

// timeoutMs 返回毫秒表示的超时值，非正值回退默认 3 秒
func (c *Client) timeoutMs(cfg Config) int64 {
	timeout := cfg.Timeout
	if timeout <= 0 {
		timeout = defaultGRPCTimeout
	}
	return timeout.Milliseconds()
}

// CallUnary 在启用状态下寻址并执行一次带超时、令牌与链路追踪的 unary RPC
func (c *Client) CallUnary(ctx context.Context, serviceName, fullMethod string, req proto.Message, resp proto.Message, opts CallOptions) error {
	cfg := c.Snapshot()
	if !cfg.Enabled {
		return ErrGRPCDisabled
	}
	if serviceName == "" {
		serviceName = cfg.TargetServiceName
	}

	start := time.Now()
	target, err := c.pickGRPCTarget(serviceName)
	if err != nil {
		willFallback := c.willFallback(ctx, cfg, opts, err)
		if lg := contextLogger(cfg.Logger, ctx); lg != nil {
			action := constants.GRPCActionReturnError
			if willFallback {
				action = constants.GRPCActionFallbackHTTP
			}
			lg.Warningf(constants.GRPCClientDiscoveryFailLog, fullMethod, serviceName, err.Error(), action)
		}
		return err
	}

	timeout := cfg.Timeout
	if timeout <= 0 {
		timeout = defaultGRPCTimeout
	}
	callCtx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()

	conn, err := c.getConn(target)
	if err != nil {
		if lg := contextLogger(cfg.Logger, ctx); lg != nil {
			lg.Warningf(constants.GRPCClientChannelWarnLog, target, "create", err)
		}
		err = status.Error(codes.Unavailable, "create gRPC channel failed")
	} else {
		err = conn.Invoke(callCtx, fullMethod, req, resp)
	}

	duration := time.Since(start).Milliseconds()
	if err == nil {
		if cfg.AccessLog {
			if lg := contextLogger(cfg.Logger, callCtx); lg != nil {
				lg.Infof(constants.GRPCClientSuccessLog, fullMethod, target, duration, ResponseItemCount(resp))
			}
		}
		return nil
	}

	code := status.Code(err)
	willFallback := c.willFallback(ctx, cfg, opts, err)
	if lg := contextLogger(cfg.Logger, callCtx); lg != nil {
		if code == codes.Unavailable || code == codes.DeadlineExceeded {
			lg.Warningf(constants.GRPCClientFailLog, fullMethod, target, code.String(), duration, willFallback, status.Convert(err).Message())
		} else {
			lg.Errorf(constants.GRPCClientFailLog, fullMethod, target, code.String(), duration, willFallback, status.Convert(err).Message())
		}
	}
	return &CallError{Target: target, Err: err}
}

// willFallback 判断本次失败是否允许回退 HTTP：仅只读幂等且开关开启、调用方未取消、属于寻址失败或瞬时错误
func (c *Client) willFallback(ctx context.Context, cfg Config, opts CallOptions, err error) bool {
	return cfg.FallbackHTTP && opts.Idempotent && ctx.Err() == nil && IsFallbackableError(err)
}

// CallWithFallback 按开关优先执行 gRPC 调用，仅在合规条件下回退到沿用原 ctx 的 HTTP 分支
func CallWithFallback[T any](ctx context.Context, client *Client, rpcPath string, opts CallOptions, grpcFn, httpFn func(context.Context) (T, error)) (T, error) {
	var zero T
	if client == nil {
		return httpFn(ctx)
	}
	cfg := client.Snapshot()
	if !cfg.Enabled {
		return httpFn(ctx)
	}

	start := time.Now()
	result, err := grpcFn(ctx)
	if err == nil {
		return result, nil
	}
	if errors.Is(err, ErrGRPCDisabled) {
		return httpFn(ctx)
	}
	if !client.willFallback(ctx, cfg, opts, err) {
		return zero, err
	}

	logger := contextLogger(cfg.Logger, ctx)
	fallbackPath := opts.fallbackDesc()
	if logger != nil {
		logger.Warningf(constants.GRPCClientFallbackLog, rpcPath, TargetFromError(err), status.Code(err).String(), grpcFailureSummary(err), fallbackPath)
	}

	httpResult, httpErr := httpFn(ctx)
	totalMs := time.Since(start).Milliseconds()
	if httpErr != nil {
		if logger != nil {
			logger.Errorf(constants.GRPCClientFallbackFailLog, rpcPath, fallbackPath, totalMs, httpErr)
		}
		return zero, httpErr
	}
	if logger != nil {
		logger.Infof(constants.GRPCClientFallbackDoneLog, rpcPath, fallbackPath, totalMs)
	}
	return httpResult, nil
}

// IsFallbackableError 判断错误是否为寻址失败或 gRPC UNAVAILABLE / DEADLINE_EXCEEDED 瞬时失败
func IsFallbackableError(err error) bool {
	if err == nil {
		return false
	}
	var targetErr *TargetNotFoundError
	if errors.As(err, &targetErr) {
		return true
	}
	code := status.Code(err)
	return code == codes.Unavailable || code == codes.DeadlineExceeded
}

// TargetFromError 从包装错误中提取目标地址，寻址失败时返回 none
func TargetFromError(err error) string {
	var targetErr *TargetNotFoundError
	if errors.As(err, &targetErr) {
		return "none"
	}
	var callErr *CallError
	if errors.As(err, &callErr) && callErr.Target != "" {
		return callErr.Target
	}
	return "none"
}

// grpcFailureSummary 提取不含凭据的错误摘要，优先取 gRPC status message
func grpcFailureSummary(err error) string {
	var targetErr *TargetNotFoundError
	if errors.As(err, &targetErr) {
		return targetErr.Reason
	}
	if st, ok := status.FromError(err); ok {
		return st.Message()
	}
	return err.Error()
}

// contextLogger 返回携带请求上下文的日志器，logger 为空时返回 nil
func contextLogger(logger *utils.ZeroLogger, ctx context.Context) *utils.ZeroLogger {
	if logger == nil {
		return nil
	}
	return logger.WithContext(ctx)
}

// pickGRPCTarget 从 Nacos 筛选带合法 grpc_port 的健康实例，去重后原子轮询挑选目标地址
func (c *Client) pickGRPCTarget(serviceName string) (string, error) {
	cfg := c.Snapshot()
	if cfg.Discovery == nil {
		return "", &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: "Nacos naming client is nil"}
	}
	instances, err := cfg.Discovery.SelectInstances(vo.SelectInstancesParam{
		ServiceName: serviceName,
		GroupName:   constants.NacosDefaultGroupName,
		HealthyOnly: true,
	})
	if err != nil {
		return "", &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: fmt.Sprintf("select instances error: %v", err)}
	}

	targets := make([]string, 0, len(instances))
	seen := make(map[string]struct{}, len(instances))
	for _, inst := range instances {
		if !inst.Enable || !inst.Healthy || inst.Metadata == nil {
			continue
		}
		portText := inst.Metadata[constants.GRPCInstanceMetadataPortKey]
		port, convErr := strconv.Atoi(portText)
		if convErr != nil || port <= 0 || port > 65535 {
			continue
		}
		addr := net.JoinHostPort(inst.Ip, strconv.Itoa(port))
		if _, exists := seen[addr]; exists {
			continue
		}
		seen[addr] = struct{}{}
		targets = append(targets, addr)
	}
	if len(targets) == 0 {
		return "", &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: "no healthy instance with valid grpc_port"}
	}

	idx := int(c.rr.Add(1)-1) % len(targets)
	return targets[idx], nil
}

// getConn 获取或创建指向目标地址的长连接，并挂上 OTel 与鉴权客户端拦截器
func (c *Client) getConn(target string) (*grpc.ClientConn, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if conn, ok := c.conns[target]; ok && conn != nil {
		return conn, nil
	}
	opts := make([]grpc.DialOption, 0, 2+len(c.cfg.DialOptions))
	opts = append(opts,
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithChainUnaryInterceptor(otelUnaryClientInterceptor, c.authUnaryClientInterceptor),
	)
	opts = append(opts, c.cfg.DialOptions...)
	conn, err := grpc.NewClient(target, opts...)
	if err != nil {
		return nil, err
	}
	if c.conns == nil {
		c.conns = make(map[string]*grpc.ClientConn)
	}
	c.conns[target] = conn
	return conn, nil
}

// ConnCount 返回当前缓存的长连接数量，供生命周期测试断言连接复用与释放
func (c *Client) ConnCount() int {
	if c == nil {
		return 0
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	return len(c.conns)
}

// Close 关闭全部缓存长连接并清空连接表，重复调用安全
func (c *Client) Close() {
	if c == nil {
		return
	}
	c.mu.Lock()
	logger := c.cfg.Logger
	for target, conn := range c.conns {
		if conn == nil {
			delete(c.conns, target)
			continue
		}
		if err := conn.Close(); err != nil && logger != nil {
			logger.Warningf(constants.GRPCClientChannelWarnLog, target, "close", err)
		}
		delete(c.conns, target)
	}
	c.mu.Unlock()
}

// ResponseItemCount 从强类型 protobuf 响应中提取结果条数摘要，优先统计 data 列表或其内部列表长度
func ResponseItemCount(resp proto.Message) int {
	if resp == nil {
		return 0
	}
	msg := resp.ProtoReflect()
	fields := msg.Descriptor().Fields()
	dataFd := fields.ByName("data")
	if dataFd != nil {
		if dataFd.IsList() {
			return msg.Get(dataFd).List().Len()
		}
		if dataFd.Kind() == protoreflect.MessageKind {
			if !msg.Has(dataFd) {
				return 0
			}
			sub := msg.Get(dataFd).Message()
			subFields := sub.Descriptor().Fields()
			for i := 0; i < subFields.Len(); i++ {
				if subFields.Get(i).IsList() {
					return sub.Get(subFields.Get(i)).List().Len()
				}
			}
			return 1
		}
		if dataFd.HasPresence() {
			if msg.Has(dataFd) {
				return 1
			}
			return 0
		}
		return 1
	}
	for i := 0; i < fields.Len(); i++ {
		fd := fields.Get(i)
		if fd.IsList() {
			return msg.Get(fd).List().Len()
		}
	}
	return 0
}
