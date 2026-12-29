package com.hcsy.spring.common.utils;

import static org.assertj.core.api.Assertions.assertThat;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.stream.Stream;

import org.junit.jupiter.api.AfterEach;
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

    private final List<SimpleLogger> createdLoggers = new ArrayList<>();

    @AfterEach
    void tearDown() {
        createdLoggers.forEach(SimpleLogger::shutdown);
        createdLoggers.clear();
    }

    private SimpleLogger newLogger(boolean includeTimestamp) throws Exception {
        SimpleLogger logger = new SimpleLogger(
            new LoggingProperties(includeTimestamp),
            new LoggingFileProperties(logDirectory.toString()));
        createdLoggers.add(logger);
        logger.init();
        return logger;
    }

    private Path onlyLogFile() throws Exception {
        try (Stream<Path> logFiles = Files.list(logDirectory)) {
            return logFiles.findFirst().orElseThrow();
        }
    }

    @Test
    void shouldWriteCurrentTraceIdToFile() throws Exception {
        SimpleLogger logger = newLogger(true);
        String traceId = "0123456789abcdef0123456789abcdef";
        SpanContext spanContext = SpanContext.create(
            traceId,
            "0123456789abcdef",
            TraceFlags.getSampled(),
            TraceState.getDefault());

        try (Scope ignored = Span.wrap(spanContext).makeCurrent()) {
            logger.info("链路日志");
        }
        logger.awaitFlush();

        assertThat(Files.readString(onlyLogFile())).contains("trace_id=" + traceId);
        assertThat(Thread.getAllStackTraces().keySet())
            .anyMatch(thread -> "simple-log-writer".equals(thread.getName()) && thread.isDaemon());
    }

    @Test
    void shouldOmitTimestampWhenDisabled() throws Exception {
        SimpleLogger logger = newLogger(false);

        logger.info("无时间戳日志");
        logger.awaitFlush();

        assertThat(Files.readString(onlyLogFile())).startsWith("INFO - trace_id=- - 无时间戳日志");
    }

    @Test
    void shouldIncludeRootCauseInConsoleAndFileForFormattedErrors() throws Exception {
        SimpleLogger logger = newLogger(false);
        Logger backend = (Logger) LoggerFactory.getLogger(SimpleLogger.class);
        ListAppender<ILoggingEvent> appender = new ListAppender<>();
        appender.start();
        backend.addAppender(appender);
        try {
            RuntimeException error = new RuntimeException("执行失败", new IllegalStateException("底层原因"));
            logger.error("处理 %s 失败", "请求", error);
            logger.awaitFlush();
            ILoggingEvent event = appender.list.get(0);
            assertThat(event.getFormattedMessage()).isEqualTo("处理 请求 失败");
            assertThat(event.getThrowableProxy().getCause().getMessage()).isEqualTo("底层原因");
            assertThat(Files.readString(onlyLogFile())).contains("处理 请求 失败", "Caused by:", "底层原因");
        } finally {
            backend.detachAppender(appender);
            appender.stop();
        }
    }

    @Test
    void shouldIncludeThrowableForTwoArgumentError() throws Exception {
        SimpleLogger logger = newLogger(false);

        logger.error("请求异常", new IllegalStateException("底层异常"));
        logger.awaitFlush();

        assertThat(Files.readString(onlyLogFile())).contains("请求异常", "底层异常");
    }

    @Test
    void shouldWriteConcurrentLogsWithoutInterleavingOrLoss() throws Exception {
        SimpleLogger logger = newLogger(false);
        int threadCount = 8;
        int entriesPerThread = 25;
        ExecutorService pool = Executors.newFixedThreadPool(threadCount);
        CountDownLatch start = new CountDownLatch(1);
        List<Future<?>> futures = new ArrayList<>();
        try {
            for (int index = 0; index < threadCount; index++) {
                int threadIndex = index;
                futures.add(pool.submit(() -> {
                    try {
                        start.await();
                        for (int entry = 0; entry < entriesPerThread; entry++) {
                            logger.info("并发日志-" + threadIndex + "-" + entry);
                        }
                    } catch (InterruptedException error) {
                        Thread.currentThread().interrupt();
                    }
                }));
            }
            start.countDown();
            for (Future<?> future : futures) {
                future.get(5, TimeUnit.SECONDS);
            }
            logger.awaitFlush();

            String content = Files.readString(onlyLogFile());
            assertThat(content.lines()).hasSize(threadCount * entriesPerThread);
            for (int threadIndex = 0; threadIndex < threadCount; threadIndex++) {
                for (int entry = 0; entry < entriesPerThread; entry++) {
                    assertThat(content).contains("并发日志-" + threadIndex + "-" + entry);
                }
            }
        } finally {
            pool.shutdownNow();
        }
    }

    @Test
    void shouldDrainPendingLogsOnShutdown() throws Exception {
        SimpleLogger logger = newLogger(false);
        int total = 100;
        for (int index = 0; index < total; index++) {
            logger.info("关闭排空-" + index);
        }

        logger.shutdown();

        String content = Files.readString(onlyLogFile());
        assertThat(content.lines()).hasSize(total);
        assertThat(content).contains("关闭排空-0", "关闭排空-99");
    }
}
