package com.hcsy.spring.observability;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

import io.micrometer.prometheusmetrics.PrometheusConfig;
import io.micrometer.prometheusmetrics.PrometheusMeterRegistry;

/**
 * 验证进程 RSS 指标的 Prometheus 暴露与状态文件解析
 */
class ProcessMemoryMetricsTest {

    @Test
    void should_export_process_resident_memory_bytes_gauge() {
        PrometheusMeterRegistry registry = new PrometheusMeterRegistry(PrometheusConfig.DEFAULT);

        new ProcessMemoryMetrics(registry);

        assertThat(registry.scrape()).contains("process_resident_memory_bytes");
    }

    @Test
    void should_parse_vm_rss_kilobytes_to_bytes() {
        String statusContent = "Name:\tjava\nVmRSS:\t   123456 kB\nThreads:\t20\n";

        assertThat(ProcessMemoryMetrics.parseVmRssBytes(statusContent)).hasValue(123456L * 1024.0);
    }

    @Test
    void should_return_empty_when_vm_rss_missing() {
        String statusContent = "Name:\tjava\nThreads:\t20\n";

        assertThat(ProcessMemoryMetrics.parseVmRssBytes(statusContent)).isEmpty();
    }
}
