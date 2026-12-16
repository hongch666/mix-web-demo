package com.hcsy.spring.observability;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.OptionalDouble;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.MetricNames;

import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;

/**
 * 向 Micrometer 注册进程常驻内存指标，使 Spring 与其它服务使用同一 RSS 口径
 */
@Component
public class ProcessMemoryMetrics {

    private static final Path PROC_STATUS_PATH = Path.of("/proc/self/status");

    private static final Pattern VM_RSS_PATTERN = Pattern.compile("^VmRSS:\\s+(\\d+)\\s+kB\\s*$", Pattern.MULTILINE);

    /**
     * 注册 process_resident_memory_bytes 指标，采集时实时读取当前进程的物理内存占用
     */
    public ProcessMemoryMetrics(MeterRegistry meterRegistry) {
        Gauge.builder(MetricNames.PROCESS_RESIDENT_MEMORY_BYTES, this, ProcessMemoryMetrics::readRssBytes)
            .description("进程常驻内存集字节数，与其它服务 process_resident_memory_bytes 口径一致")
            .baseUnit("bytes")
            .register(meterRegistry);
    }

    /**
     * 从 /proc/self/status 内容中解析 VmRSS 并换算为字节，缺失或格式不符时返回空
     */
    static OptionalDouble parseVmRssBytes(String statusContent) {
        Matcher matcher = VM_RSS_PATTERN.matcher(statusContent);
        if (!matcher.find()) {
            return OptionalDouble.empty();
        }
        return OptionalDouble.of(Long.parseLong(matcher.group(1)) * 1024.0);
    }

    /**
     * 读取当前进程 RSS，非 Linux 环境或读取失败时返回 NaN 而不是误导性的 0
     */
    private double readRssBytes() {
        try {
            String statusContent = Files.readString(PROC_STATUS_PATH, StandardCharsets.UTF_8);
            return parseVmRssBytes(statusContent).orElse(Double.NaN);
        } catch (IOException | SecurityException error) {
            return Double.NaN;
        }
    }
}
