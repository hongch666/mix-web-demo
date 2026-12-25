package com.hcsy.spring.observability;

import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.MetricNames;

import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Tag;
import io.micrometer.core.instrument.Timer;
import lombok.RequiredArgsConstructor;

/**
 * 封装基于 Micrometer 的指标记录能力，覆盖微服务调用、gRPC 调用与后台任务的次数和耗时
 */
@Component
@RequiredArgsConstructor
public class MetricsRecorder {

    /** Prometheus 默认分桶（秒），与 GoZero prometheus.DefBuckets 保持一致 */
    private static final Duration[] DURATION_SLO_BUCKETS = {
        Duration.ofMillis(5),
        Duration.ofMillis(10),
        Duration.ofMillis(25),
        Duration.ofMillis(50),
        Duration.ofMillis(100),
        Duration.ofMillis(250),
        Duration.ofMillis(500),
        Duration.ofSeconds(1),
        Duration.ofMillis(2500),
        Duration.ofSeconds(5),
        Duration.ofSeconds(10)
    };
    private static final String GRPC_METHOD_LABEL = "gRPC";

    private final MeterRegistry meterRegistry;
    private final ConcurrentHashMap<String, AtomicLong> lastSuccess = new ConcurrentHashMap<>();

    /**
     * 记录微服务间调用的请求次数与耗时指标
     */
    public void recordClientCall(String targetService, String method, String outcome, long durationNanos) {
        meterRegistry.counter(
            MetricNames.CLIENT_REQUESTS,
            "target_service", targetService,
            "method", method,
            "outcome", outcome).increment();
        recordTimer(MetricNames.CLIENT_DURATION, durationNanos,
            "target_service", targetService,
            "method", method);
    }

    /**
     * 记录一次 gRPC 客户端尝试的联动指标与专属指标，outcome 使用 success 或 failure
     */
    public void recordGrpcClientCall(String targetService, String rpcMethod, String grpcCode,
        String outcome, long durationNanos) {
        recordClientCall(targetService, GRPC_METHOD_LABEL, outcome, durationNanos);
        meterRegistry.counter(
            MetricNames.GRPC_CLIENT_REQUESTS,
            "target_service", targetService,
            "rpc_method", rpcMethod,
            "grpc_code", grpcCode).increment();
        recordTimer(MetricNames.GRPC_CLIENT_DURATION, durationNanos,
            "target_service", targetService,
            "rpc_method", rpcMethod);
    }

    /**
     * 记录一次 gRPC 到 HTTP 的实际回退触发
     */
    public void recordGrpcFallback(String targetService, String rpcMethod) {
        meterRegistry.counter(
            MetricNames.GRPC_FALLBACK,
            "target_service", targetService,
            "rpc_method", rpcMethod).increment();
    }

    /**
     * 记录一次 gRPC 服务端处理的次数、状态码与耗时指标
     */
    public void recordGrpcServerCall(String rpcMethod, String grpcCode, long durationNanos) {
        meterRegistry.counter(
            MetricNames.GRPC_SERVER_REQUESTS,
            "rpc_method", rpcMethod,
            "grpc_code", grpcCode).increment();
        recordTimer(MetricNames.GRPC_SERVER_DURATION, durationNanos,
            "rpc_method", rpcMethod);
    }

    /**
     * 按标签递增指定名称的计数器指标
     */
    public void increment(String name, String... tags) {
        meterRegistry.counter(name, tags).increment();
    }

    /**
     * 记录后台任务的执行次数与耗时指标
     */
    public void recordTask(String task, String result, long durationNanos) {
        meterRegistry.counter(MetricNames.TASK_RUNS, "task", task, "result", result).increment();
        recordTimer(MetricNames.TASK_DURATION, durationNanos, "task", task);
        if (Defaults.METRIC_STATUS_SUCCESS.equals(result)) {
            lastSuccess.computeIfAbsent(task, name -> meterRegistry.gauge(
                MetricNames.TASK_LAST_SUCCESS, List.of(Tag.of("task", name)),
                new AtomicLong())).set(Instant.now().getEpochSecond());
        }
    }

    /** 使用统一分桶注册并记录耗时直方图 */
    private void recordTimer(String name, long durationNanos, String... tags) {
        Timer.builder(name)
            .tags(tags)
            .serviceLevelObjectives(DURATION_SLO_BUCKETS)
            .register(meterRegistry)
            .record(durationNanos, TimeUnit.NANOSECONDS);
    }
}
