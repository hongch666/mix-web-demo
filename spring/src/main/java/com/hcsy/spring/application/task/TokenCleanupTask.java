package com.hcsy.spring.application.task;

import java.util.concurrent.Semaphore;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RedisKeys;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.observability.MetricsRecorder;

import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.Tracer;
import io.opentelemetry.context.Scope;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;

/**
 * 过期Token定时清理任务，每分钟通过 Redis 分布式锁防止多实例重复执行，并记录任务成功失败状态与耗时指标
 * 手动触发路径由 TaskService 订阅本任务的清理流程完成后台执行，不走分布式锁而是进程内排队等待
 */
@Component
@RequiredArgsConstructor
public class TokenCleanupTask {

    private final TokenService tokenService;
    private final SimpleLogger logger;
    private final RedisDistributedLock distributedLock;
    private final MetricsRecorder metricsRecorder;
    private final Semaphore serialSemaphore = new Semaphore(1);

    /**
     * 每分钟定时清理过期登录Token，通过Redis分布式锁防止多实例重复执行，并记录任务成功失败状态与耗时指标
     */
    @Scheduled(cron = "0 * * * * *")
    public Mono<Void> cleanupExpiredTokens() {
        String lockKey = RedisKeys.lockTaskTokenCleanup();
        // 定时任务没有请求入口，手动开启一段根 span，让本次执行的日志关联到同一个 trace_id
        Tracer tracer = GlobalOpenTelemetry.get().getTracer(Defaults.SPRING_SERVICE_NAME);
        Span span = tracer.spanBuilder("job:" + Defaults.TOKEN_CLEANUP_TASK_NAME).startSpan();

        return distributedLock.tryLock(lockKey, Defaults.LOCK_TASK_TOKEN_CLEANUP_EXPIRE)
            .switchIfEmpty(Mono.fromRunnable(
                () -> logInfo(span, String.format(Messages.LOCK_ACQUIRE_FAIL, lockKey))))
            .doOnNext(ignored -> logInfo(span, String.format(Messages.LOCK_ACQUIRE_SUCCESS, lockKey)))
            .flatMap(lockValue -> runSerial(executeCleanup(span))
                .then(distributedLock.unlock(lockKey, lockValue))
                .doOnNext(released -> {
                    if (released) {
                        logInfo(span, String.format(Messages.LOCK_RELEASE_SUCCESS, lockKey));
                    } else {
                        logWarning(span, String.format(Messages.LOCK_RELEASE_FAIL, lockKey));
                    }
                })
                .then())
            .doFinally(signalType -> span.end());
    }

    /**
     * 手动触发清理过期登录Token，不使用Redis分布式锁，在进程内排队等待前一个清理任务完成
     */
    public Mono<Void> cleanupExpiredTokensManually() {
        Tracer tracer = GlobalOpenTelemetry.get().getTracer(Defaults.SPRING_SERVICE_NAME);
        Span span = tracer.spanBuilder("job:" + Defaults.TOKEN_CLEANUP_TASK_NAME).startSpan();
        return runSerial(executeCleanup(span)).doFinally(signalType -> span.end());
    }

    /**
     * 按进程内信号量串行执行清理任务，前一个未完成时等待且不阻塞事件循环线程
     */
    private Mono<Void> runSerial(Mono<Void> task) {
        Mono<Semaphore> acquire = Mono.fromCallable(() -> {
            serialSemaphore.acquire();
            return serialSemaphore;
        }).subscribeOn(Schedulers.boundedElastic());
        return Mono.usingWhen(
            acquire,
            ignored -> task,
            ignored -> Mono.fromRunnable(serialSemaphore::release),
            (ignored, error) -> Mono.fromRunnable(serialSemaphore::release),
            ignored -> Mono.fromRunnable(serialSemaphore::release));
    }

    /**
     * 执行一次清理并记录成功失败状态、耗时指标与异常日志
     */
    private Mono<Void> executeCleanup(Span span) {
        return Mono.defer(() -> {
            long startedAt = System.nanoTime();
            logInfo(span, Messages.TASK_START);
            return tokenService.cleanupExpiredTokens()
                .doOnSuccess(ignored -> {
                    logInfo(span, Messages.TASK_END);
                    metricsRecorder.recordTask(
                        Defaults.TOKEN_CLEANUP_TASK_NAME, Defaults.METRIC_STATUS_SUCCESS,
                        System.nanoTime() - startedAt);
                })
                .doOnError(error -> {
                    metricsRecorder.recordTask(
                        Defaults.TOKEN_CLEANUP_TASK_NAME, Defaults.METRIC_STATUS_FAILURE,
                        System.nanoTime() - startedAt);
                    span.recordException(error);
                    logError(span, Messages.TASK_EXCEPTION + error.getMessage(), error);
                })
                .onErrorResume(error -> Mono.empty())
                .then();
        });
    }

    // 响应式链路会切换线程，span 无法通过 makeCurrent 自动贯穿整个链条，因此在每个日志点把任务 span 显式置为当前，让 SimpleLogger 取到本次执行的 trace_id
    private void logInfo(Span span, String message) {
        try (Scope ignored = span.makeCurrent()) {
            logger.info(message);
        }
    }

    private void logWarning(Span span, String message) {
        try (Scope ignored = span.makeCurrent()) {
            logger.warning(message);
        }
    }

    private void logError(Span span, String message, Throwable error) {
        try (Scope ignored = span.makeCurrent()) {
            logger.error(message, error);
        }
    }
}
