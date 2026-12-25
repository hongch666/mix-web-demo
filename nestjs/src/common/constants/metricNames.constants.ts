/**
 * Prometheus 监控指标名称常量集合，涵盖 HTTP 请求、客户端请求与定时任务等指标
 */
export class MetricNames {
  // ===== 监控指标名称 =====

  /** HTTP 请求量计数器 */
  static readonly HTTP_REQUESTS = "mix_http_requests_total";
  /** HTTP 请求耗时直方图 */
  static readonly HTTP_DURATION = "mix_http_request_duration_seconds";
  /** 服务间调用量计数器 */
  static readonly CLIENT_REQUESTS = "mix_client_requests_total";
  /** 服务间调用耗时直方图 */
  static readonly CLIENT_DURATION = "mix_client_request_duration_seconds";
  /** 定时任务执行次数计数器 */
  static readonly TASK_RUNS = "mix_task_runs_total";
  /** 定时任务执行耗时直方图 */
  static readonly TASK_DURATION = "mix_task_duration_seconds";
  /** 定时任务最后成功时间 */
  static readonly TASK_LAST_SUCCESS = "mix_task_last_success_timestamp_seconds";
  /** 微信扫码各阶段计数 */
  static readonly WECHAT_EVENTS = "mix_wechat_login_events_total";
  /** gRPC 客户端请求量计数器，标签为 target_service、rpc_method、grpc_code */
  static readonly GRPC_CLIENT_REQUESTS = "mix_grpc_client_requests_total";
  /** gRPC 客户端请求耗时直方图，导出时带 _bucket 后缀，标签为 target_service、rpc_method */
  static readonly GRPC_CLIENT_DURATION =
    "mix_grpc_client_request_duration_seconds";
  /** gRPC 回退 HTTP 次数计数器，标签为 target_service、rpc_method */
  static readonly GRPC_FALLBACK = "mix_grpc_fallback_total";
  /** gRPC 服务端请求量计数器，标签为 rpc_method、grpc_code */
  static readonly GRPC_SERVER_REQUESTS = "mix_grpc_server_requests_total";
  /** gRPC 服务端请求耗时直方图，导出时带 _bucket 后缀，标签为 rpc_method */
  static readonly GRPC_SERVER_DURATION =
    "mix_grpc_server_request_duration_seconds";
}
