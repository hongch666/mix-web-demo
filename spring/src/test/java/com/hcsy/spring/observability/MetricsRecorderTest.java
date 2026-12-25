package com.hcsy.spring.observability;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.concurrent.TimeUnit;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.common.constants.MetricNames;

import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import io.micrometer.prometheusmetrics.PrometheusConfig;
import io.micrometer.prometheusmetrics.PrometheusMeterRegistry;

class MetricsRecorderTest {

    private final SimpleMeterRegistry meterRegistry = new SimpleMeterRegistry();

    private final MetricsRecorder metricsRecorder = new MetricsRecorder(meterRegistry);

    // 验证该场景的预期行为
    @Test
    @DisplayName("记录下游调用次数与耗时并绑定标签")
    void recordsClientCallCounterAndTimer() {
        metricsRecorder.recordClientCall("spring", "GET", "success", 1500L);

        assertEquals(1.0, meterRegistry.get(MetricNames.CLIENT_REQUESTS)
            .tags("target_service", "spring", "method", "GET", "outcome", "success").counter().count());
        assertEquals(1L, meterRegistry.get(MetricNames.CLIENT_DURATION)
            .tags("target_service", "spring", "method", "GET").timer().count());
        assertEquals(1500.0, meterRegistry.get(MetricNames.CLIENT_DURATION)
            .tags("target_service", "spring", "method", "GET").timer().totalTime(TimeUnit.NANOSECONDS));
    }

    // 验证该场景的预期行为
    @Test
    @DisplayName("自定义计数指标按标签分别累加")
    void incrementsNamedCounterWithTags() {
        metricsRecorder.increment(MetricNames.USER_LOGIN, "result", "success");
        metricsRecorder.increment(MetricNames.USER_LOGIN, "result", "success");
        metricsRecorder.increment(MetricNames.USER_LOGIN, "result", "failure");

        assertEquals(2.0, meterRegistry.get(MetricNames.USER_LOGIN).tags("result", "success").counter().count());
        assertEquals(1.0, meterRegistry.get(MetricNames.USER_LOGIN).tags("result", "failure").counter().count());
    }

    // 验证该场景的预期行为
    @Test
    @DisplayName("记录定时任务次数与耗时并绑定标签")
    void recordsTaskCounterAndTimer() {
        metricsRecorder.recordTask("token-cleanup", "failure", 2000L);

        assertEquals(1.0, meterRegistry.get(MetricNames.TASK_RUNS)
            .tags("task", "token-cleanup", "result", "failure").counter().count());
        assertEquals(1L,
            meterRegistry.get(MetricNames.TASK_DURATION).tags("task", "token-cleanup").timer().count());
        assertEquals(2000.0, meterRegistry.get(MetricNames.TASK_DURATION).tags("task", "token-cleanup").timer()
            .totalTime(TimeUnit.NANOSECONDS));
    }

    @Test
    @DisplayName("Prometheus 导出 gRPC 五个专属指标与联动指标名后缀精确")
    void exportsExactGrpcPrometheusMetricNamesAndLabels() {
        PrometheusMeterRegistry prometheus = new PrometheusMeterRegistry(PrometheusConfig.DEFAULT);
        MetricsRecorder recorder = new MetricsRecorder(prometheus);
        String rpcMethod = "/fastapi.search.SearchInternalService/EnhanceVector";

        recorder.recordGrpcClientCall("fastapi", rpcMethod, "ok", "success", 1_000_000L);
        recorder.recordGrpcClientCall("fastapi", rpcMethod, "unavailable", "failure", 2_000_000L);
        recorder.recordGrpcFallback("fastapi", rpcMethod);
        recorder.recordGrpcServerCall(rpcMethod, "ok", 3_000_000L);
        recorder.recordGrpcServerCall(rpcMethod, "invalid_argument", 4_000_000L);

        String scrape = prometheus.scrape();
        assertTrue(scrape.contains("mix_grpc_client_requests_total"));
        assertTrue(scrape.contains("mix_grpc_client_request_duration_seconds_bucket"));
        assertTrue(scrape.contains("mix_grpc_fallback_total"));
        assertTrue(scrape.contains("mix_grpc_server_requests_total"));
        assertTrue(scrape.contains("mix_grpc_server_request_duration_seconds_bucket"));
        assertFalse(scrape.contains("_total_total"));
        assertFalse(scrape.contains("_seconds_seconds"));
        assertTrue(scrape.contains("method=\"gRPC\""));
        assertTrue(scrape.contains("target_service=\"fastapi\""));
        assertTrue(scrape.contains("rpc_method=\"" + rpcMethod + "\""));
        assertTrue(scrape.contains("grpc_code=\"unavailable\""));
        assertTrue(scrape.contains("grpc_code=\"invalid_argument\""));
        assertTrue(scrape.contains("outcome=\"failure\""));
        assertTrue(scrape.contains("outcome=\"success\""));
        assertTrue(scrape.contains("le=\"0.005\""));
        assertTrue(scrape.contains("le=\"10.0\""));

        assertEquals(2.0, prometheus.get(MetricNames.GRPC_CLIENT_REQUESTS)
            .tags("target_service", "fastapi", "rpc_method", rpcMethod).counters()
            .stream().mapToDouble(counter -> counter.count()).sum());
    }
}
