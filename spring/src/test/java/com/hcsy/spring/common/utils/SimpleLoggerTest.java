package com.hcsy.spring.common.utils;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.stream.Stream;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.slf4j.LoggerFactory;

import com.hcsy.spring.config.properties.LoggingFileProperties;
import com.hcsy.spring.config.properties.LoggingProperties;

import ch.qos.logback.classic.Logger;
import ch.qos.logback.classic.spi.ILoggingEvent;
import ch.qos.logback.core.read.ListAppender;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanContext;
import io.opentelemetry.api.trace.TraceFlags;
import io.opentelemetry.api.trace.TraceState;
import io.opentelemetry.context.Scope;

class SimpleLoggerTest {

    @TempDir
    Path logDirectory;

    // 验证该场景的预期行为

    @Test
    void shouldWriteCurrentTraceIdToFile() throws Exception {
        SimpleLogger logger = new SimpleLogger(
            new LoggingProperties(true),
            new LoggingFileProperties(logDirectory.toString()));
        logger.init();
        String traceId = "0123456789abcdef0123456789abcdef";
        SpanContext spanContext = SpanContext.create(
            traceId,
            "0123456789abcdef",
            TraceFlags.getSampled(),
            TraceState.getDefault());

        try (Scope ignored = Span.wrap(spanContext).makeCurrent()) {
            logger.info("链路日志");
        }

        try (Stream<Path> logFiles = Files.list(logDirectory)) {
            Path logFile = logFiles.findFirst().orElseThrow();
            assertThat(Files.readString(logFile)).contains("trace_id=" + traceId);
        }
    }

    @Test
    void shouldOmitTimestampWhenDisabled() throws Exception {
        SimpleLogger logger = new SimpleLogger(
            new LoggingProperties(false),
            new LoggingFileProperties(logDirectory.toString()));
        logger.init();

        logger.info("无时间戳日志");

        try (Stream<Path> logFiles = Files.list(logDirectory)) {
            Path logFile = logFiles.findFirst().orElseThrow();
            assertThat(Files.readString(logFile)).startsWith("INFO - trace_id=- - 无时间戳日志");
        }
    }

    @Test
    void shouldIncludeRootCauseInConsoleAndFileForFormattedErrors() throws Exception {
        SimpleLogger logger = new SimpleLogger(
            new LoggingProperties(false),
            new LoggingFileProperties(logDirectory.toString()));
        Logger backend = (Logger) LoggerFactory.getLogger(SimpleLogger.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        backend.addAppender(appender);
        try {
            RuntimeException error = new RuntimeException("执行失败", new IllegalStateException("底层原因"));
            logger.error("处理 %s 失败", "请求", error);
            ILoggingEvent event = appender.list.get(0);
            assertThat(event.getFormattedMessage()).isEqualTo("处理 请求 失败");
            assertThat(event.getThrowableProxy().getCause().getMessage()).isEqualTo("底层原因");
            try (Stream<Path> logFiles = Files.list(logDirectory)) {
                String content = Files.readString(logFiles.findFirst().orElseThrow());
                assertThat(content).contains("处理 请求 失败", "Caused by:", "底层原因");
            }
        } finally {
            backend.detachAppender(appender);
            appender.stop();
        }
    }

    @Test
    void shouldIncludeThrowableForTwoArgumentError() throws Exception {
        SimpleLogger logger = new SimpleLogger(
            new LoggingProperties(false),
            new LoggingFileProperties(logDirectory.toString()));
        logger.error("请求异常", new IllegalStateException("底层异常"));
        try (Stream<Path> logFiles = Files.list(logDirectory)) {
            assertThat(Files.readString(logFiles.findFirst().orElseThrow())).contains("请求异常", "底层异常");
        }
    }
}
