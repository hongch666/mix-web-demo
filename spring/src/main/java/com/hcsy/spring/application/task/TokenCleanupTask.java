package com.hcsy.spring.application.task;

import java.time.Duration;
import java.time.Instant;
import java.util.concurrent.Semaphore;

import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.constants.RedisKeys;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.TaskRunRecordMessage;
import com.hcsy.spring.observability.MetricsRecorder;

import io.opentelemetry.api.GlobalOpenTelemetry;
import io.opentelemetry.api.trace.Span;
import io.opentelemetry.api.trace.Tracer;
import io.opentelemetry.context.Scope;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 过期Token定时清理任务，每分钟通过 Redis 分布式锁防止多实例重复执行，并记录任务成功失败状态与耗时指标
 * 手动触发路径与定时任务共用同一把 Redis 锁与进程内信号量，并通过心跳续期与取消安全释放锁
 */
@Component
@RequiredArgsConstructor
public class TokenCleanupTask {

    private final TokenService tokenService;
    private final SimpleLogger logger;
    private final RedisDistributedLock distributedLock;
    private final MetricsRecorder metricsRecorder;
    private final RabbitMQUtil rabbitMQUtil;
    private final Semaphore taskPermit = new Semaphore(1);

    /**
     * 每分钟定时清理过期登录Token，进程内或 Redis 锁未获取到时跳过执行
     */
    @Scheduled(cron = "0 * * * * *")
    public Mono<Void> cleanupExpiredTokens() {
        return Mono.defer(() -> {
            String lockKey = RedisKeys.lockTaskTokenCleanup();
            Tracer tracer = GlobalOpenTelemetry.get().getTracer(Defaults.SPRING_SERVICE_NAME);
            Span span = tracer.spanBuilder("job:" + Defaults.TOKEN_CLEANUP_TASK_NAME).startSpan();
            if (!taskPermit.tryAcquire()) {
                logInfo(span, String.format(Messages.LOCK_ACQUIRE_FAIL, lockKey));
                span.end();
                return Mono.empty();
            }

            Mono<String> resource = distributedLock.tryLock(lockKey, Defaults.LOCK_TASK_TOKEN_CLEANUP_EXPIRE)
                .doOnNext(ignored -> logInfo(span, String.format(Messages.LOCK_ACQUIRE_SUCCESS, lockKey)))
                .switchIfEmpty(Mono.fromRunnable(
                    () -> logInfo(span, String.format(Messages.LOCK_ACQUIRE_FAIL, lockKey))));
            return Mono.usingWhen(resource,
                lockValue -> distributedLock.withHeartbeat(lockKey, lockValue,
                    Defaults.LOCK_TASK_TOKEN_CLEANUP_EXPIRE,
                    executeCleanup(span, Defaults.TASK_TRIGGER_SCHEDULED)),
                lockValue -> releaseLock(span, lockKey, lockValue))
                .doFinally(signalType -> {
                    taskPermit.release();
                    span.end();
                });
        });
    }

    /**
     * 手动触发清理过期登录Token，本地已占用立即返回 429，分布式锁在有限等待内获取失败同样返回 429
     */
    public Mono<Void> cleanupExpiredTokensManually() {
        return cleanupExpiredTokensManually(() -> {
        });
    }

    /**
     * 手动触发清理并在分布式锁获取成功后回调通知，供上层 HTTP 快速返回并跟踪后台执行
     */
    public Mono<Void> cleanupExpiredTokensManually(Runnable onLockAcquired) {
        return Mono.defer(() -> {
            String lockKey = RedisKeys.lockTaskTokenCleanup();
            Tracer tracer = GlobalOpenTelemetry.get().getTracer(Defaults.SPRING_SERVICE_NAME);
            Span span = tracer.spanBuilder("job:" + Defaults.TOKEN_CLEANUP_TASK_NAME).startSpan();
            if (!taskPermit.tryAcquire()) {
                logInfo(span, String.format(Messages.LOCK_ACQUIRE_FAIL, lockKey));
                span.end();
                return Mono.error(busyException());
            }

            Mono<String> resource = distributedLock.acquireLock(lockKey,
                Defaults.LOCK_TASK_TOKEN_CLEANUP_EXPIRE,
                Duration.ofMillis(Defaults.LOCK_ACQUIRE_MAX_WAIT_MS))
                .doOnNext(ignored -> logInfo(span, String.format(Messages.LOCK_ACQUIRE_SUCCESS, lockKey)));
            return Mono.usingWhen(resource,
                lockValue -> {
                    onLockAcquired.run();
                    return distributedLock.withHeartbeat(lockKey, lockValue,
                        Defaults.LOCK_TASK_TOKEN_CLEANUP_EXPIRE,
                        executeCleanup(span, Defaults.TASK_TRIGGER_MANUAL));
                },
                lockValue -> releaseLock(span, lockKey, lockValue))
                .doFinally(signalType -> {
                    taskPermit.release();
                    span.end();
                });
        });
    }

    /**
     * 释放分布式锁，释放异常只记录日志不覆盖任务结果
     */
    private Mono<Void> releaseLock(Span span, String lockKey, String lockValue) {
        return Mono.defer(() -> distributedLock.unlock(lockKey, lockValue))
            .doOnNext(released -> {
                if (Boolean.TRUE.equals(released)) {
                    logInfo(span, String.format(Messages.LOCK_RELEASE_SUCCESS, lockKey));
                } else {
                    logWarning(span, String.format(Messages.LOCK_RELEASE_FAIL, lockKey));
                }
            })
            .onErrorResume(error -> {
                logError(span, String.format(Messages.LOCK_RELEASE_FAIL, lockKey) + ": " + error.getMessage(), error);
                return Mono.just(false);
            })
            .then();
    }

    /**
     * 构建 429 任务繁忙业务异常
     */
    private BusinessException busyException() {
        return BusinessException.builder()
            .httpStatus(HttpCode.TOO_MANY_REQUESTS)
            .errorMessage(Messages.LOCK_BUSY)
            .build();
    }

    /**
     * 执行一次清理并记录成功失败状态、耗时指标与异常日志，同时投递任务执行记录
     */
    private Mono<Void> executeCleanup(Span span, String triggerType) {
        return Mono.defer(() -> {
            long startedAt = System.nanoTime();
            long startedAtMillis = System.currentTimeMillis();
            logInfo(span, Messages.TASK_START);
            return tokenService.cleanupExpiredTokens()
                .doOnSuccess(ignored -> {
                    logInfo(span, Messages.TASK_END);
                    metricsRecorder.recordTask(
                        Defaults.TOKEN_CLEANUP_TASK_NAME, Defaults.METRIC_STATUS_SUCCESS,
                        System.nanoTime() - startedAt);
                    publishTaskRecord(triggerType, Defaults.METRIC_STATUS_SUCCESS, startedAtMillis, startedAt, null);
                })
                .doOnError(error -> {
                    metricsRecorder.recordTask(
                        Defaults.TOKEN_CLEANUP_TASK_NAME, Defaults.METRIC_STATUS_FAILURE,
                        System.nanoTime() - startedAt);
                    span.recordException(error);
                    logError(span, Messages.TASK_EXCEPTION + error.getMessage(), error);
                    publishTaskRecord(triggerType, Defaults.METRIC_STATUS_FAILURE, startedAtMillis, startedAt,
                        error.getMessage());
                })
                .onErrorResume(error -> Mono.empty())
                .then();
        });
    }

    /**
     * 投递任务执行记录到 MQ，投递失败只记录告警不影响任务主流程
     */
    private void publishTaskRecord(String triggerType, String status, long startedAtMillis, long startedAtNanos,
        String errorMessage) {
        TaskRunRecordMessage message = TaskRunRecordMessage.builder()
            .service(Defaults.SPRING_SERVICE_NAME)
            .taskName(Defaults.TOKEN_CLEANUP_TASK_NAME)
            .triggerType(triggerType)
            .status(status)
            .startedAt(Instant.ofEpochMilli(startedAtMillis).toString())
            .finishedAt(Instant.now().toString())
            .durationMs((System.nanoTime() - startedAtNanos) / 1_000_000)
            .errorMessage(truncateErrorMessage(errorMessage))
            .build();
        rabbitMQUtil.sendMessage(RabbitQueues.TASK_RUN_RECORD, message)
            .subscribe(ignored -> {
            }, error -> logger.warning(Messages.TASK_RECORD_PUBLISH_FAILED + error.getMessage()));
    }

    /**
     * 截断失败原因，避免超长异常信息进入任务执行记录
     */
    private String truncateErrorMessage(String errorMessage) {
        if (errorMessage == null || errorMessage.length() <= Defaults.TASK_RECORD_ERROR_MAX_LENGTH) {
            return errorMessage;
        }
        return errorMessage.substring(0, Defaults.TASK_RECORD_ERROR_MAX_LENGTH);
    }

    // 响应式链路会切换线程，span 无法通过 makeCurrent 自动贯穿整个链条，因此在每个日志点把任务 span 显式置为当前，让 SimpleLogger 取到本次执行的 trace_id
    /** 在任务追踪上下文中记录信息日志 */
    private void logInfo(Span span, String message) {
        try (Scope ignored = span.makeCurrent()) {
            logger.info(message);
        }
    }

    /** 在任务追踪上下文中记录告警日志 */
    private void logWarning(Span span, String message) {
        try (Scope ignored = span.makeCurrent()) {
            logger.warning(message);
        }
    }

    /** 在任务追踪上下文中记录异常日志 */
    private void logError(Span span, String message, Throwable error) {
        try (Scope ignored = span.makeCurrent()) {
            logger.error(message, error);
        }
    }
}
