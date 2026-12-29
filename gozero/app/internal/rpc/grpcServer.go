package rpc

import (
	"context"
	"errors"
	"net"
	"strconv"
	"sync"
	"time"

	"app/common/constants"
	"app/common/utils"
	"app/internal/config"
	"app/internal/rpc/gozero/sqltoolspb"
	"app/internal/svc"

	"google.golang.org/grpc"
)

const (
	gracefulStopTimeout = 5 * time.Second
	serveExitWaitTime   = 2 * time.Second
	// maxGRPCMessageSize 服务端单条收发消息上限 32 MiB，与客户端默认上限一致
	maxGRPCMessageSize = 32 << 20
)

// Server 封装 GoZero gRPC 服务端的监听、后台 Serve 与优雅停机生命周期
type Server struct {
	grpcServer  *grpc.Server
	logger      *utils.ZeroLogger
	serviceName string
	port        int
	actualPort  int
	lis         net.Listener
	started     bool
	doneCh      chan struct{}
	stopOnce    sync.Once
}

// NewServer 创建 GoZero gRPC 服务端，注册 SQL 工具与任务触发两个内部服务并挂接 OTel、鉴权、日志拦截器
func NewServer(svcCtx *svc.ServiceContext, appCfg config.Config, logger *utils.ZeroLogger) *Server {
	cfg := appCfg.Grpc.Server
	port := cfg.Port
	if port <= 0 {
		port = constants.GRPCDefaultServerPort
	}

	tokenUtil, err := utils.NewInternalTokenUtil(appCfg.InternalToken.Secret, appCfg.InternalToken.Expiration)
	if err != nil {
		tokenUtil = nil
		if logger != nil {
			logger.Warning(constants.INTERNAL_TOKEN_SECRET_NOT_NULL)
		}
	}

	maxMsgSize := appCfg.Grpc.Server.MaxMessageSize
	if maxMsgSize <= 0 {
		maxMsgSize = maxGRPCMessageSize
	}
	grpcServer := grpc.NewServer(
		grpc.MaxRecvMsgSize(maxMsgSize),
		grpc.MaxSendMsgSize(maxMsgSize),
		grpc.ChainUnaryInterceptor(
			otelUnaryServerInterceptor,
			metricsUnaryServerInterceptor,
			newAuthUnaryServerInterceptor(tokenUtil, logger),
			newLoggingUnaryServerInterceptor(logger, cfg.AccessLog),
		),
	)
	sqltoolspb.RegisterSqlToolsInternalServiceServer(grpcServer, newSQLToolsService(svcCtx))

	serviceName := appCfg.Nacos.ServiceName
	if serviceName == "" {
		serviceName = constants.InternalTokenServiceName
	}
	return &Server{
		grpcServer:  grpcServer,
		logger:      logger,
		serviceName: serviceName,
		port:        port,
		doneCh:      make(chan struct{}),
	}
}

// Start 同步绑定 0.0.0.0 监听端口，绑定成功后后台启动 Serve 并输出 L1 日志
func (s *Server) Start() error {
	if s == nil || s.grpcServer == nil {
		return errors.New("gRPC server is nil")
	}
	addr := net.JoinHostPort("0.0.0.0", strconv.Itoa(s.port))
	lis, err := net.Listen("tcp", addr)
	if err != nil {
		return err
	}

	s.lis = lis
	if tcpAddr, ok := lis.Addr().(*net.TCPAddr); ok {
		s.actualPort = tcpAddr.Port
	} else {
		s.actualPort = s.port
	}
	s.started = true

	utils.SafeGo(s.logger, "grpc-server-serve", func() {
		defer close(s.doneCh)
		if serveErr := s.grpcServer.Serve(lis); serveErr != nil && !errors.Is(serveErr, grpc.ErrServerStopped) && !errors.Is(serveErr, net.ErrClosed) {
			if s.logger != nil {
				s.logger.WithContext(context.Background()).Errorf(constants.GRPCServerServeFailLog, lis.Addr().String(), serveErr)
			}
		}
	})

	if s.logger != nil {
		s.logger.Infof(constants.GRPCServerStartedLog, s.serviceName, net.JoinHostPort("0.0.0.0", strconv.Itoa(s.Port())))
	}
	return nil
}

// Port 返回实际监听端口，未启动时返回配置的端口
func (s *Server) Port() int {
	if s == nil {
		return 0
	}
	if s.actualPort > 0 {
		return s.actualPort
	}
	return s.port
}

// Close 先限时 GracefulStop 再强制 Stop，幂等安全
func (s *Server) Close() {
	if s == nil {
		return
	}
	s.stopOnce.Do(func() {
		if s.grpcServer == nil {
			return
		}

		stopped := make(chan struct{})
		utils.SafeGo(s.logger, "grpc-server-graceful-stop", func() {
			defer close(stopped)
			s.grpcServer.GracefulStop()
		})
		select {
		case <-stopped:
		case <-time.After(gracefulStopTimeout):
			s.grpcServer.Stop()
		}

		if s.started {
			select {
			case <-s.doneCh:
			case <-time.After(serveExitWaitTime):
			}
		}
		if s.lis != nil {
			_ = s.lis.Close()
		}
	})
}
