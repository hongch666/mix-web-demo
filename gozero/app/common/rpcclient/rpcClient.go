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
	"app/common/metrics"
	"app/common/utils"

	"github.com/nacos-group/nacos-sdk-go/v2/model"
	"github.com/nacos-group/nacos-sdk-go/v2/vo"
	"google.golang.org/grpc"
	"google.golang.org/grpc/codes"
	"google.golang.org/grpc/credentials/insecure"
	"google.golang.org/grpc/keepalive"
	"google.golang.org/grpc/status"
	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/reflect/protoreflect"
)

const (
	// defaultGRPCTimeout 在 gRPC 超时与 HTTP remote-call 超时均非正时兜底为 30 秒
	defaultGRPCTimeout = 30 * time.Second
	// targetCacheTTL 实例目标列表本地缓存有效期，降低每次 RPC 都查询 Nacos 的开销
	targetCacheTTL = 5 * time.Second
	// maxGRPCMessageSize gRPC 单条收发消息上限 32 MiB，避免默认 4 MiB 误伤批量查询结果
	maxGRPCMessageSize = 32 << 20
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
	Timeout           time.Duration // 单次 gRPC 调用超时时间，<=0 时沿用 HTTPTimeout，仍非正时兜底 30 秒
	HTTPTimeout       time.Duration // HTTP remote-call 超时时间，gRPC Timeout<=0 时沿用
	AccessLog         bool          // 是否打印每次成功调用的访问日志
	MaxMessageSize    int           // 单条收发消息字节上限，<=0 时取默认 32 MiB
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

// targetListEntry 保存单个下游服务的短 TTL 实例目标列表缓存
type targetListEntry struct {
	targets   []string
	expiresAt time.Time
}

// Client 通用 gRPC 客户端底座，负责寻址、长连接缓存、超时、OTel 与令牌拦截器注入
type Client struct {
	mu      sync.Mutex
	cfg     Config
	conns   map[string]*grpc.ClientConn
	targets map[string]targetListEntry
	now     func() time.Time
	rr      atomic.Uint64
}

// NewClient 创建 gRPC 客户端底座，初始连接按需懒创建
func NewClient(cfg Config) *Client {
	c := &Client{
		cfg:     cfg,
		conns:   make(map[string]*grpc.ClientConn),
		targets: make(map[string]targetListEntry),
		now:     time.Now,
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
	if cfg.HTTPTimeout <= 0 {
		cfg.HTTPTimeout = prev.HTTPTimeout
	}
	if cfg.MaxMessageSize <= 0 {
		cfg.MaxMessageSize = prev.MaxMessageSize
	}
	c.cfg = cfg
	c.mu.Unlock()

	if cfg.Logger != nil {
		cfg.Logger.Infof(constants.GRPCClientAssembleLog, c.logTargetService(cfg), cfg.Enabled, cfg.FallbackHTTP, cfg.AccessLog, c.timeoutMs(cfg))
	}
}

// resolveMaxMessageSize 计算生效的单条消息字节上限，未配置或 <=0 时回退默认 32 MiB（纯函数不持锁）
func resolveMaxMessageSize(size int) int {
	if size > 0 {
		return size
	}
	return maxGRPCMessageSize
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

// resolveTimeout 计算单次 gRPC 超时：优先显式 gRPC Timeout，<=0 时沿用 HTTP remote-call 超时，仍非正兜底 30 秒
func resolveTimeout(cfg Config) time.Duration {
	if cfg.Timeout > 0 {
		return cfg.Timeout
	}
	if cfg.HTTPTimeout > 0 {
		return cfg.HTTPTimeout
	}
	return defaultGRPCTimeout
}

// timeoutMs 返回毫秒表示的超时值，非正值沿用 HTTPTimeout 后兜底 30 秒
func (c *Client) timeoutMs(cfg Config) int64 {
	return resolveTimeout(cfg).Milliseconds()
}

// CallUnary 在启用状态下寻址并执行带超时、令牌与链路追踪的 unary RPC，幂等调用瞬时或通道失败时跨目标各尝试一次
func (c *Client) CallUnary(ctx context.Context, serviceName, fullMethod string, req proto.Message, resp proto.Message, opts CallOptions) error {
	cfg := c.Snapshot()
	if !cfg.Enabled {
		return ErrGRPCDisabled
	}
	if serviceName == "" {
		serviceName = cfg.TargetServiceName
	}
	metricService := serviceName
	if metricService == "" {
		metricService = cfg.ServiceName
	}

	start := time.Now()
	targets, err := c.listGRPCTargets(serviceName)
	if err != nil {
		observeGRPCAttempt(metricService, fullMethod, codes.Unavailable, time.Since(start))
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

	// 以轮询起点轮转候选列表，单次逻辑调用内每个目标最多尝试一次
	startIdx := int(c.rr.Add(1)-1) % len(targets)
	ordered := make([]string, 0, len(targets))
	for i := range targets {
		ordered = append(ordered, targets[(startIdx+i)%len(targets)])
	}
	if !opts.Idempotent {
		ordered = ordered[:1]
	}

	var lastErr error
	for i, target := range ordered {
		attemptCtx, cancel := context.WithTimeout(ctx, resolveTimeout(cfg))
		attemptStart := time.Now()
		conn, connErr := c.getConn(target)
		if connErr != nil {
			if lg := contextLogger(cfg.Logger, ctx); lg != nil {
				lg.Warningf(constants.GRPCClientChannelWarnLog, target, "create", connErr)
			}
			err = status.Error(codes.Unavailable, "create gRPC channel failed")
		} else {
			err = conn.Invoke(attemptCtx, fullMethod, req, resp)
		}
		duration := time.Since(attemptStart)
		cancel()

		observeGRPCAttempt(metricService, fullMethod, status.Code(err), duration)
		if err == nil {
			if cfg.AccessLog {
				if lg := contextLogger(cfg.Logger, ctx); lg != nil {
					lg.Infof(constants.GRPCClientSuccessLog, fullMethod, target, duration.Milliseconds(), ResponseItemCount(resp))
				}
			}
			return nil
		}

		callErr := &CallError{Target: target, Err: err}
		lastErr = callErr
		code := status.Code(err)
		retryNext := i+1 < len(ordered) && canRetryNextTarget(ctx, opts, err)
		willFallback := !retryNext && c.willFallback(ctx, cfg, opts, callErr)
		if lg := contextLogger(cfg.Logger, ctx); lg != nil {
			if code == codes.Unavailable || code == codes.DeadlineExceeded || code == codes.ResourceExhausted {
				lg.Warningf(constants.GRPCClientFailLog, fullMethod, target, code.String(), duration.Milliseconds(), willFallback, status.Convert(err).Message())
			} else {
				lg.Errorf(constants.GRPCClientFailLog, fullMethod, target, code.String(), duration.Milliseconds(), willFallback, status.Convert(err).Message())
			}
			if retryNext {
				lg.Warningf(constants.GRPCClientRetryTargetLog, fullMethod, target, ordered[i+1], code.String())
			}
		}
		if !retryNext {
			break
		}
	}
	return lastErr
}

// canRetryNextTarget 判断失败是否允许在单次调用内切换下一候选目标：仅幂等且父上下文未取消、属于瞬时或通道失败
func canRetryNextTarget(ctx context.Context, opts CallOptions, err error) bool {
	if !opts.Idempotent || ctx.Err() != nil {
		return false
	}
	switch status.Code(err) {
	case codes.Unavailable, codes.DeadlineExceeded, codes.ResourceExhausted:
		return true
	default:
		return false
	}
}

// observeGRPCAttempt 记录单次 gRPC 尝试的指标：method="gRPC" 联动告警指标各写一次，专属指标记录完整路径与小写状态码
func observeGRPCAttempt(targetService, fullMethod string, code codes.Code, duration time.Duration) {
	outcome := constants.RESULT_SUCCESS
	if code != codes.OK {
		outcome = constants.RESULT_FAILURE
	}
	metrics.ClientRequests.WithLabelValues(targetService, metrics.MethodLabelGRPC, outcome).Inc()
	metrics.ClientDuration.WithLabelValues(targetService, metrics.MethodLabelGRPC).Observe(duration.Seconds())
	metrics.GRPCClientRequests.WithLabelValues(targetService, fullMethod, metrics.GRPCCodeLabel(code)).Inc()
	metrics.GRPCClientDuration.WithLabelValues(targetService, fullMethod).Observe(duration.Seconds())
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

	targetService := cfg.TargetServiceName
	if targetService == "" {
		targetService = cfg.ServiceName
	}

	start := time.Now()
	result, err := grpcFn(ctx)
	if err == nil {
		return result, nil
	}
	if errors.Is(err, ErrGRPCDisabled) {
		metrics.GRPCFallback.WithLabelValues(targetService, rpcPath).Inc()
		return httpFn(ctx)
	}
	if !client.willFallback(ctx, cfg, opts, err) {
		return zero, err
	}

	metrics.GRPCFallback.WithLabelValues(targetService, rpcPath).Inc()
	logger := contextLogger(cfg.Logger, ctx)
	fallbackPath := opts.fallbackDesc()
	if logger != nil {
		logger.Warningf(constants.GRPCClientFallbackLog, rpcPath, TargetFromError(err), grpcCodeForLog(err), grpcFailureSummary(err), fallbackPath)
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

// IsFallbackableError 判断错误是否为寻址失败或 gRPC UNAVAILABLE / DEADLINE_EXCEEDED / RESOURCE_EXHAUSTED 可回退失败
func IsFallbackableError(err error) bool {
	if err == nil {
		return false
	}
	var targetErr *TargetNotFoundError
	if errors.As(err, &targetErr) {
		return true
	}
	code := status.Code(err)
	return code == codes.Unavailable || code == codes.DeadlineExceeded || code == codes.ResourceExhausted
}

// grpcCodeForLog 返回日志中的状态码文本，非 status 的寻址失败明确写 target_not_found 而非误导性的 Unknown
func grpcCodeForLog(err error) string {
	var targetErr *TargetNotFoundError
	if errors.As(err, &targetErr) {
		return "target_not_found"
	}
	return status.Code(err).String()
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

// pickGRPCTarget 优先命中 5 秒短 TTL 实例缓存，过期刷新健康实例列表、惰性淘汰旧连接并原子轮询挑选目标地址
func (c *Client) pickGRPCTarget(serviceName string) (string, error) {
	targets, err := c.listGRPCTargets(serviceName)
	if err != nil {
		return "", err
	}
	return c.pickFromTargets(serviceName, targets)
}

// listGRPCTargets 返回完整候选 gRPC 目标列表，优先读 5 秒缓存并在过期时刷新缓存、淘汰已下线实例连接
func (c *Client) listGRPCTargets(serviceName string) ([]string, error) {
	nowFn := c.now
	if nowFn == nil {
		nowFn = time.Now
	}
	now := nowFn()

	c.mu.Lock()
	if entry, ok := c.targets[serviceName]; ok && now.Before(entry.expiresAt) {
		targets := entry.targets
		c.mu.Unlock()
		if len(targets) == 0 {
			return nil, &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: "no healthy instance with valid grpc_port"}
		}
		return targets, nil
	}
	c.mu.Unlock()

	cfg := c.Snapshot()
	if cfg.Discovery == nil {
		return nil, &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: "Nacos naming client is nil"}
	}
	instances, err := cfg.Discovery.SelectInstances(vo.SelectInstancesParam{
		ServiceName: serviceName,
		GroupName:   constants.NacosDefaultGroupName,
		HealthyOnly: true,
	})
	if err != nil {
		return nil, &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: fmt.Sprintf("select instances error: %v", err)}
	}

	targets := filterGRPCTargets(instances)
	c.mu.Lock()
	if c.targets == nil {
		c.targets = make(map[string]targetListEntry)
	}
	oldEntry := c.targets[serviceName]
	c.targets[serviceName] = targetListEntry{targets: targets, expiresAt: nowFn().Add(targetCacheTTL)}
	c.evictRemovedConnsLocked(serviceName, oldEntry.targets, targets)
	c.mu.Unlock()

	if len(targets) == 0 {
		return nil, &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: "no healthy instance with valid grpc_port"}
	}
	return targets, nil
}

// pickFromTargets 对非空目标列表做原子轮询，空列表返回寻址失败
func (c *Client) pickFromTargets(serviceName string, targets []string) (string, error) {
	if len(targets) == 0 {
		return "", &TargetNotFoundError{ServiceName: serviceName, Target: "none", Reason: "no healthy instance with valid grpc_port"}
	}
	idx := int(c.rr.Add(1)-1) % len(targets)
	return targets[idx], nil
}

// filterGRPCTargets 筛选启用且健康、带合法 grpc_port 元数据的实例并去重
func filterGRPCTargets(instances []model.Instance) []string {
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
	return targets
}

// evictRemovedConnsLocked 关闭并删除本次刷新后不再属于任何缓存目标列表的旧长连接，调用方须持有 c.mu
func (c *Client) evictRemovedConnsLocked(serviceName string, oldTargets, newTargets []string) {
	newSet := make(map[string]struct{}, len(newTargets))
	for _, t := range newTargets {
		newSet[t] = struct{}{}
	}
	for _, old := range oldTargets {
		if _, keep := newSet[old]; keep {
			continue
		}
		if c.targetReferencedLocked(serviceName, old) {
			continue
		}
		if conn := c.conns[old]; conn != nil {
			if err := conn.Close(); err != nil && c.cfg.Logger != nil {
				c.cfg.Logger.Warningf(constants.GRPCClientChannelWarnLog, old, "evict", err)
			}
		}
		delete(c.conns, old)
	}
}

// targetReferencedLocked 判断除当前刷新服务外是否还有其它服务的缓存目标引用该地址，调用方须持有 c.mu
func (c *Client) targetReferencedLocked(excludeService, target string) bool {
	for svcName, entry := range c.targets {
		if svcName == excludeService {
			continue
		}
		for _, t := range entry.targets {
			if t == target {
				return true
			}
		}
	}
	return false
}

// getConn 获取或创建指向目标地址的长连接，统一 32 MiB 消息上限与 keepalive 参数并挂接 OTel 与鉴权拦截器
func (c *Client) getConn(target string) (*grpc.ClientConn, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if conn, ok := c.conns[target]; ok && conn != nil {
		return conn, nil
	}
	opts := make([]grpc.DialOption, 0, 4+len(c.cfg.DialOptions))
	maxMsgSize := resolveMaxMessageSize(c.cfg.MaxMessageSize)
	opts = append(opts,
		grpc.WithTransportCredentials(insecure.NewCredentials()),
		grpc.WithChainUnaryInterceptor(otelUnaryClientInterceptor, c.authUnaryClientInterceptor),
		grpc.WithDefaultCallOptions(grpc.MaxCallRecvMsgSize(maxMsgSize), grpc.MaxCallSendMsgSize(maxMsgSize)),
		grpc.WithKeepaliveParams(keepalive.ClientParameters{Time: 30 * time.Second, Timeout: 5 * time.Second, PermitWithoutStream: false}),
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
	c.targets = make(map[string]targetListEntry)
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
