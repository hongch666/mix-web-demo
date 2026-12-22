package com.hcsy.spring.common.utils;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;

import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.TelemetryConstants;
import com.hcsy.spring.config.properties.LoggingFileProperties;
import com.hcsy.spring.config.properties.LoggingProperties;

import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanContext;
import jakarta.annotation.PostConstruct;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

/**
 * 简单日志记录器
 * 同时输出到 SLF4J 与按日期滚动的日志文件
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class SimpleLogger {

    private static final DateTimeFormatter DATE_FORMATTER = DateTimeFormatter.ofPattern("yyyy-MM-dd");
    private static final DateTimeFormatter TIMESTAMP_FORMATTER = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    private final LoggingProperties loggingProperties;
    private final LoggingFileProperties loggingFileProperties;

    /**
     * 初始化日志目录
     */
    @PostConstruct
    public void init() {
        File logDir = new File(loggingFileProperties.path());
        if (!logDir.exists()) {
            logDir.mkdirs();
        }
        log.info(Messages.LOG_INIT, loggingFileProperties.path());
    }

    /**
     * 记录 INFO 级日志并同时写入按日期滚动的日志文件
     */
    public void info(String message) {
        log.info(message);
        writeLog(message, "INFO");
    }

    /**
     * 记录 ERROR 级日志并同时写入按日期滚动的日志文件
     */
    public void error(String message) {
        log.error(message);
        writeLog(message, "ERROR");
    }

    /**
     * 记录 WARNING 级日志并同时写入按日期滚动的日志文件
     */
    public void warning(String message) {
        log.warn(message);
        writeLog(message, "WARNING");
    }

    /**
     * 记录 DEBUG 级日志并同时写入按日期滚动的日志文件
     */
    public void debug(String message) {
        log.debug(message);
        writeLog(message, "DEBUG");
    }

    // 支持格式化字符串
    /** 格式化消息并记录信息日志 */
    public void info(String format, Object... args) {
        info(String.format(format, args));
    }

    /**
     * ERROR 级格式化日志变体
     */
    public void error(String format, Object... args) {
        String message = String.format(format, args);
        if (args.length > 0 && args[args.length - 1] instanceof Throwable throwable) {
            log.error(message, throwable);
            StringWriter stackTrace = new StringWriter();
            throwable.printStackTrace(new PrintWriter(stackTrace));
            writeLog(message + System.lineSeparator() + stackTrace, "ERROR");
            return;
        }
        error(message);
    }

    /**
     * WARNING 级格式化日志变体
     */
    public void warning(String format, Object... args) {
        warning(String.format(format, args));
    }

    /**
     * DEBUG 级格式化日志变体
     */
    public void debug(String format, Object... args) {
        debug(String.format(format, args));
    }

    /**
     * 直接写入日志到文件
     */
    private void writeLog(String message, String level) {
        try {
            // 确保日志目录存在
            File logDir = new File(loggingFileProperties.path());
            if (!logDir.exists()) {
                logDir.mkdirs();
            }

            // 日志文件名 (按日期)
            String today = LocalDateTime.now().format(DATE_FORMATTER);
            String logFileName = String.format("app_%s.log", today);
            File logFile = new File(logDir, logFileName);

            // 格式化日志消息
            String timestamp = LocalDateTime.now().format(TIMESTAMP_FORMATTER);
            SpanContext spanContext = Span.current().getSpanContext();
            String traceId = spanContext.isValid()
                ? spanContext.getTraceId()
                : TelemetryConstants.EMPTY_TRACE_ID;
            String logEntry = loggingProperties.includeTimestamp()
                ? String.format(TelemetryConstants.LOG_ENTRY_FORMAT,
                    timestamp,
                    level,
                    traceId,
                    message)
                : String.format(TelemetryConstants.LOG_ENTRY_FORMAT_NO_TIMESTAMP,
                    level,
                    traceId,
                    message);

            // 写入文件，指定UTF-8编码
            try (OutputStreamWriter writer = new OutputStreamWriter(
                new FileOutputStream(logFile, true), StandardCharsets.UTF_8)) {
                writer.write(logEntry);
                writer.flush();
            }

        } catch (IOException e) {
            log.error(Messages.LOG_WRITE, e.getMessage(), e);
        }
    }
}
