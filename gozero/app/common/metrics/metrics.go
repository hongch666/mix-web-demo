package metrics

import (
	"app/common/constants"

	"github.com/prometheus/client_golang/prometheus"
)

var (
	ClientRequests = prometheus.NewCounterVec(prometheus.CounterOpts{
		Name: NameClientRequests,
		Help: constants.METRIC_HELP_CLIENT_REQUESTS,
	}, []string{LabelTargetService, LabelMethod, LabelOutcome})
	ClientDuration = prometheus.NewHistogramVec(prometheus.HistogramOpts{
		Name:    NameClientDuration,
		Help:    constants.METRIC_HELP_CLIENT_DURATION,
		Buckets: prometheus.DefBuckets,
	}, []string{LabelTargetService, LabelMethod})
	TaskRuns = prometheus.NewCounterVec(prometheus.CounterOpts{
		Name: NameTaskRuns,
		Help: constants.METRIC_HELP_TASK_RUNS,
	}, []string{LabelTask, LabelResult})
	TaskDuration = prometheus.NewHistogramVec(prometheus.HistogramOpts{
		Name:    NameTaskDuration,
		Help:    constants.METRIC_HELP_TASK_DURATION,
		Buckets: prometheus.DefBuckets,
	}, []string{LabelTask})
	TaskLastSuccess = prometheus.NewGaugeVec(prometheus.GaugeOpts{
		Name: NameTaskLastSuccess,
		Help: "定时任务最后成功时间",
	}, []string{LabelTask})
	SearchRequests = prometheus.NewCounterVec(prometheus.CounterOpts{
		Name: NameSearchRequests,
		Help: constants.METRIC_HELP_SEARCH_REQUESTS,
	}, []string{LabelMode, LabelResult})
	SearchDuration = prometheus.NewHistogramVec(prometheus.HistogramOpts{
		Name:    NameSearchDuration,
		Help:    constants.METRIC_HELP_SEARCH_DURATION,
		Buckets: prometheus.DefBuckets,
	}, []string{LabelMode})
	GRPCClientRequests = prometheus.NewCounterVec(prometheus.CounterOpts{
		Name: NameGRPCClientRequests,
		Help: constants.METRIC_HELP_GRPC_CLIENT_REQUESTS,
	}, []string{LabelTargetService, LabelRPCMethod, LabelGRPCCode})
	GRPCClientDuration = prometheus.NewHistogramVec(prometheus.HistogramOpts{
		Name:    NameGRPCClientDuration,
		Help:    constants.METRIC_HELP_GRPC_CLIENT_DURATION,
		Buckets: prometheus.DefBuckets,
	}, []string{LabelTargetService, LabelRPCMethod})
	GRPCFallback = prometheus.NewCounterVec(prometheus.CounterOpts{
		Name: NameGRPCFallback,
		Help: constants.METRIC_HELP_GRPC_FALLBACK,
	}, []string{LabelTargetService, LabelRPCMethod})
	GRPCServerRequests = prometheus.NewCounterVec(prometheus.CounterOpts{
		Name: NameGRPCServerRequests,
		Help: constants.METRIC_HELP_GRPC_SERVER_REQUESTS,
	}, []string{LabelRPCMethod, LabelGRPCCode})
	GRPCServerDuration = prometheus.NewHistogramVec(prometheus.HistogramOpts{
		Name:    NameGRPCServerDuration,
		Help:    constants.METRIC_HELP_GRPC_SERVER_DURATION,
		Buckets: prometheus.DefBuckets,
	}, []string{LabelRPCMethod})
)

// Init 将客户端调用、定时任务、搜索与 gRPC 等全部 Prometheus 指标注册到默认注册表
func Init() {
	prometheus.MustRegister(
		ClientRequests, ClientDuration, TaskRuns, TaskDuration, TaskLastSuccess, SearchRequests, SearchDuration,
		GRPCClientRequests, GRPCClientDuration, GRPCFallback, GRPCServerRequests, GRPCServerDuration,
	)
}
