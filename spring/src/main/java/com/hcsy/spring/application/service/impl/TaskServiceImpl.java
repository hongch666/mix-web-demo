package com.hcsy.spring.application.service.impl;

import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;

import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.TaskService;
import com.hcsy.spring.application.task.NotificationOutboxTask;
import com.hcsy.spring.application.task.SyncOutboxTask;
import com.hcsy.spring.application.task.TokenCleanupTask;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.SimpleLogger;

import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import reactor.core.Disposable;
import reactor.core.publisher.Mono;
import reactor.core.publisher.Sinks;
import reactor.core.scheduler.Schedulers;

/**
 * 定时任务触发服务实现，负责后台订阅登记、抢锁阶段 429 透传与停机 drain 释放锁
 */
@Service
@RequiredArgsConstructor
public class TaskServiceImpl implements TaskService {

    private final TokenCleanupTask tokenCleanupTask;
    private final NotificationOutboxTask notificationOutboxTask;
    private final SimpleLogger logger;
    private final SyncOutboxTask syncOutboxTask;
    private final Set<InFlightTask> inFlight = ConcurrentHashMap.newKeySet();
    private volatile boolean shuttingDown;

    /**
     * 手动触发一次过期Token清理，抢到锁后后台执行立即返回，抢锁繁忙返回 429
     */
    @Override
    public Mono<Void> triggerTokenCleanup() {
        return triggerInBackground(tokenCleanupTask::cleanupExpiredTokensManually);
    }

    /**
     * 手动触发一次通知 outbox 投递，抢到锁后后台执行立即返回，抢锁繁忙返回 429
     */
    @Override
    public Mono<Void> triggerNotificationOutbox() {
        return triggerInBackground(notificationOutboxTask::publishPendingManually);
    }

    /**
     * 手动触发一次同步事件投递，抢到锁后后台执行立即返回，抢锁繁忙返回 429
     */
    @Override
    public Mono<Void> triggerSyncOutbox() {
        return triggerInBackground(syncOutboxTask::publishPendingManually);
    }

    /**
     * 停机时停止接收新任务，取消所有在途后台订阅以触发锁释放，并在限定时间内等待其退出
     */
    @PreDestroy
    public void shutdown() {
        shuttingDown = true;
        InFlightTask[] tasks = inFlight.toArray(new InFlightTask[0]);
        long deadlineNanos = System.nanoTime()
            + TimeUnit.MILLISECONDS.toNanos(Defaults.TASK_SHUTDOWN_DRAIN_TIMEOUT_MS);
        for (InFlightTask task : tasks) {
            Disposable disposable = task.disposable;
            if (disposable != null) {
                disposable.dispose();
            }
        }
        for (InFlightTask task : tasks) {
            long remainingNanos = deadlineNanos - System.nanoTime();
            if (remainingNanos <= 0L) {
                break;
            }
            try {
                task.done.await(remainingNanos, TimeUnit.NANOSECONDS);
            } catch (InterruptedException error) {
                Thread.currentThread().interrupt();
                break;
            }
        }
        inFlight.clear();
    }

    /**
     * 在后台有界弹性线程订阅手动任务并登记在途引用，锁获取成功后立即完成返回 Mono，抢锁失败透传异常
     */
    private Mono<Void> triggerInBackground(Function<Runnable, Mono<Void>> manualTaskFactory) {
        return Mono.defer(() -> {
            if (shuttingDown) {
                return Mono.error(BusinessException.builder()
                    .httpStatus(HttpCode.TOO_MANY_REQUESTS)
                    .errorMessage(Messages.LOCK_BUSY)
                    .build());
            }
            Sinks.One<Void> started = Sinks.one();
            InFlightTask tracked = new InFlightTask();
            Mono<Void> execution = Mono.defer(() -> manualTaskFactory.apply(() -> started.tryEmitEmpty()))
                .doOnSuccess(ignored -> started.tryEmitEmpty())
                .doOnError(started::tryEmitError)
                .doFinally(signal -> {
                    tracked.done.countDown();
                    inFlight.remove(tracked);
                });
            Disposable disposable = execution
                .subscribeOn(Schedulers.boundedElastic())
                .subscribe(ignored -> {
                }, error -> logger.error(Messages.TASK_EXCEPTION + error.getMessage(), error));
            tracked.disposable = disposable;
            if (!disposable.isDisposed()) {
                inFlight.add(tracked);
                if (disposable.isDisposed()) {
                    inFlight.remove(tracked);
                }
            }
            return started.asMono();
        });
    }

    /**
     * 在途后台任务引用与完成信号，用于停机取消与有限等待
     */
    private static final class InFlightTask {
        private volatile Disposable disposable;
        private final CountDownLatch done = new CountDownLatch(1);
    }
}
