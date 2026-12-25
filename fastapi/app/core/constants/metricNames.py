class MetricNames:
    """集中定义 HTTP、任务、数据库连接池、AI 与 RAG 等 Prometheus 监控指标名称的常量类"""

    # ===== HTTP 指标 =====

    HTTP_REQUESTS = "mix_http_requests_total"
    """HTTP 请求量计数器"""
    HTTP_DURATION = "mix_http_request_duration_seconds"
    """HTTP 请求耗时直方图"""
    HTTP_REQUESTS_IN_FLIGHT = "mix_http_requests_in_flight"
    """当前正在处理的 HTTP 请求数量"""
    # ===== 远程调用指标 =====

    CLIENT_REQUESTS = "mix_client_requests_total"
    """服务间调用量计数器"""
    CLIENT_DURATION = "mix_client_request_duration_seconds"
    """服务间调用耗时直方图"""
    # ===== 任务指标 =====

    TASK_RUNS = "mix_task_runs_total"
    """定时任务执行次数计数器"""
    TASK_DURATION = "mix_task_duration_seconds"
    """定时任务执行耗时直方图"""
    TASK_LAST_SUCCESS = "mix_task_last_success_timestamp_seconds"
    """定时任务最后成功时间"""
    # ===== 运行时指标 =====

    ASYNCIO_TASKS = "mix_asyncio_tasks"
    """FastAPI 事件循环中未完成的 asyncio task 数量"""
    ASYNCIO_EVENT_LOOP_LAG = "mix_asyncio_event_loop_lag_seconds"
    """FastAPI 事件循环调度延迟直方图"""
    # ===== 资源与 AI 指标 =====

    DB_POOL = "mix_db_pool_connections"
    """数据库连接池使用和容量"""
    REDIS_DURATION = "mix_redis_operation_duration_seconds"
    """Redis 操作耗时和结果"""
    SSE_ACTIVE = "mix_chat_sse_active"
    """活跃聊天流数量"""
    SSE_FIRST_CONTENT = "mix_chat_sse_first_content_seconds"
    """首个正文分片耗时"""
    SSE_DURATION = "mix_chat_sse_duration_seconds"
    """聊天流持续时间"""
    SSE_RESULTS = "mix_chat_sse_results_total"
    """聊天流结束结果计数"""

    # ===== gRPC 指标 =====

    GRPC_CLIENT_REQUESTS = "mix_grpc_client_requests_total"
    """gRPC 客户端调用次数计数器，按下游服务、完整 RPC 路径与小写状态码统计"""
    GRPC_CLIENT_DURATION = "mix_grpc_client_request_duration_seconds"
    """gRPC 客户端调用耗时直方图，按下游服务与完整 RPC 路径统计"""
    GRPC_FALLBACK = "mix_grpc_fallback_total"
    """gRPC 客户端触发 HTTP 回退次数计数器，按下游服务与完整 RPC 路径统计"""
    GRPC_SERVER_REQUESTS = "mix_grpc_server_requests_total"
    """gRPC 服务端请求次数计数器，按完整 RPC 路径与小写状态码统计"""
    GRPC_SERVER_DURATION = "mix_grpc_server_request_duration_seconds"
    """gRPC 服务端请求耗时直方图，按完整 RPC 路径统计"""
