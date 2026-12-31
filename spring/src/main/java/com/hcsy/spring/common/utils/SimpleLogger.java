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
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.TelemetryConstants;
import com.hcsy.spring.config.properties.LoggingFileProperties;
import com.hcsy.spring.config.properties.LoggingProperties;

import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.SpanContext;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;

/**
 * 简单日志记录器
 * 同时输出到 SLF4J 与按日期滚动的日志文件，文件写入由单守护线程异步串行完成
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class SimpleLogger {

    private static final DateTimeFormatter DATE_FORMATTER = DateTimeFormatter.ofPattern("yyyy-MM-dd");
    private static final DateTimeFormatter TIMESTAMP_FORMATTER = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");
    private static final int LOG_QUEUE_CAPACITY = 16384;
    private static final long SHUTDOWN_WAIT_MILLIS = 5000L;
    private static final String WRITER_THREAD_NAME = "simple-log-writer";

    private final LoggingProperties loggingProperties;
    private final LoggingFileProperties loggingFileProperties;
    private final BlockingQueue<LogEntryTask> queue = new ArrayBlockingQueue<>(LOG_QUEUE_CAPACITY);
    private final AtomicBoolean writerStarted = new AtomicBoolean(false);
    private final AtomicBoolean stopped = new AtomicBoolean(false);
    private final Object enqueueLock = new Object();
    private volatile Thread writerThread;

    /**
     * 初始化日志目录并启动后台单写者线程
     */
    @PostConstruct
    public void init() {
        File logDir = new File(loggingFileProperties.path());
        if (!logDir.exists()) {
            logDir.mkdirs();
        }
        log.info(Messages.LOG_INIT, loggingFileProperties.path());
        startWriter();
    }

    /**
     * 关闭前排空队列中已提交的日志并停止后台写线程，避免启动时与关闭时丢失日志
     */
    @PreDestroy
    public void shutdown() {
        CountDownLatch drained = new CountDownLatch(1);
        synchronized (enqueueLock) {
            if (stopped.getAndSet(true)) {
                return;
            }
            startWriter();
            try {
                if (!queue.offer(new LogEntryTask(null, null, drained),
                    SHUTDOWN_WAIT_MILLIS, TimeUnit.MILLISECONDS)) {
                    log.error(Messages.LOG_QUEUE_FULL);
                    return;
                }
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                return;
            }
        }
        try {
            drained.await(SHUTDOWN_WAIT_MILLIS, TimeUnit.MILLISECONDS);
            Thread thread = writerThread;
            if (thread != null) {
                thread.join(SHUTDOWN_WAIT_MILLIS);
            }
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
        }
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
     * 等待队列中已经提交的日志全部落盘，供测试与关闭流程同步
     */
    void awaitFlush() throws InterruptedException {
        startWriter();
        CountDownLatch drained = new CountDownLatch(1);
        queue.put(new LogEntryTask(null, "", drained));
        drained.await(SHUTDOWN_WAIT_MILLIS, TimeUnit.MILLISECONDS);
    }

    /**
     * 按需启动唯一的守护写线程，保证多次构造与未调用 init 的场景也能异步落盘
     */
    private void startWriter() {
        if (writerStarted.compareAndSet(false, true)) {
            Thread thread = new Thread(this::writeLoop, WRITER_THREAD_NAME);
            thread.setDaemon(true);
            writerThread = thread;
            thread.start();
        }
    }

    /**
     * 在调用线程捕获当前 trace_id 与时间戳并生成日志行，随后交给异步队列，不阻塞 eventLoop
     */
    private void writeLog(String message, String level) {
        String timestamp = LocalDateTime.now().format(TIMESTAMP_FORMATTER);
        SpanContext spanContext = Span.current().getSpanContext();
        String traceId = spanContext.isValid()
            ? spanContext.getTraceId()
            : TelemetryConstants.EMPTY_TRACE_ID;
        String logEntry = loggingProperties.includeTimestamp()
            ? String.format(TelemetryConstants.LOG_ENTRY_FORMAT, timestamp, level, traceId, message)
            : String.format(TelemetryConstants.LOG_ENTRY_FORMAT_NO_TIMESTAMP, level, traceId, message);
        String fileName = String.format("app_%s.log", LocalDateTime.now().format(DATE_FORMATTER));
        enqueue(new LogEntryTask(fileName, logEntry, null));
    }

    /**
     * 非阻塞提交日志任务，队列满时只通过 SLF4J 告警，不阻塞调用方
     */
    private void enqueue(LogEntryTask task) {
        synchronized (enqueueLock) {
            if (stopped.get()) {
                log.error(Messages.LOG_WRITE, Messages.LOG_WRITER_CLOSED);
                return;
            }
            startWriter();
            if (!queue.offer(task)) {
                log.error(Messages.LOG_QUEUE_FULL);
            }
        }
    }

    /**
     * 单写者消费循环，串行追加日志直到收到关闭信号，单条异常只记录告警并继续消费且必定释放排空信号
     */
    private void writeLoop() {
        while (true) {
            LogEntryTask task;
            try {
                task = queue.take();
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                return;
            }
            try {
                if (task.entry() == null) {
                    return;
                }
                if (!task.entry().isEmpty()) {
                    appendToFile(task.fileName(), task.entry());
                }
            } catch (Throwable error) {
                if (error instanceof InterruptedException) {
                    Thread.currentThread().interrupt();
                }
                log.error(Messages.LOG_WRITE, error.getMessage(), error);
            } finally {
                if (task.completion() != null) {
                    task.completion().countDown();
                }
            }
        }
    }

    /**
     * 以 UTF-8 追加单条日志到按日期命名的文件，目录缺失时按需创建
     */
    private void appendToFile(String fileName, String entry) {
        try {
            File logDir = new File(loggingFileProperties.path());
            if (!logDir.exists() && !logDir.mkdirs() && !logDir.exists()) {
                log.error(Messages.LOG_WRITE, Messages.LOG_DIRECTORY_CREATE_FAILED_PREFIX + logDir);
                return;
            }
            File logFile = new File(logDir, fileName);
            try (OutputStreamWriter writer = new OutputStreamWriter(
                new FileOutputStream(logFile, true), StandardCharsets.UTF_8)) {
                writer.write(entry);
                writer.flush();
            }
        } catch (IOException error) {
            log.error(Messages.LOG_WRITE, error.getMessage(), error);
        }
    }

    /**
     * 异步日志队列中的单个任务，completion 用于关闭或测试时等待落盘完成
     */
    private record LogEntryTask(String fileName, String entry, CountDownLatch completion) {
    }
}
