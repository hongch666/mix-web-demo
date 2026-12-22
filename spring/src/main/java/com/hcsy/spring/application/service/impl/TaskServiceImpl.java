package com.hcsy.spring.application.service.impl;

import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.TaskService;
import com.hcsy.spring.application.task.NotificationOutboxTask;
import com.hcsy.spring.application.task.SyncOutboxTask;
import com.hcsy.spring.application.task.TokenCleanupTask;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.utils.SimpleLogger;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 定时任务触发服务实现，调用任务组件的清理流程并负责后台异步执行与错误兜底日志
 */
@Service
@RequiredArgsConstructor
public class TaskServiceImpl implements TaskService {

    private final TokenCleanupTask tokenCleanupTask;
    private final NotificationOutboxTask notificationOutboxTask;
    private final SimpleLogger logger;
    private final SyncOutboxTask syncOutboxTask;

    /**
     * 手动触发一次过期Token清理任务，订阅手动清理流程使其在后台异步执行，通过 Redis 分布式锁等待前一个任务完成，错误仅记录日志不向上传播
     */
    @Override
    public Mono<Void> triggerTokenCleanup() {
        return Mono.fromRunnable(() -> tokenCleanupTask.cleanupExpiredTokensManually()
            .doOnError(error -> logger.error(Messages.TASK_EXCEPTION + error.getMessage(), error))
            .onErrorResume(error -> Mono.empty())
            .subscribe());
    }

    /**
     * 手动触发一次通知 outbox 投递任务，后台异步执行并立即返回，错误仅记录日志不向上传播
     */
    @Override
    public Mono<Void> triggerNotificationOutbox() {
        return Mono.fromRunnable(() -> notificationOutboxTask.publishPendingManually()
            .doOnError(error -> logger.error(Messages.TASK_EXCEPTION + error.getMessage(), error))
            .onErrorResume(error -> Mono.empty())
            .subscribe());
    }

    /** 后台执行同步事件投递并记录异常 */
    @Override
    public Mono<Void> triggerSyncOutbox() {
        return Mono.fromRunnable(() -> syncOutboxTask.publishPendingManually()
            .doOnError(error -> logger.error(Messages.TASK_EXCEPTION + error.getMessage(), error))
            .onErrorResume(error -> Mono.empty()).subscribe());
    }
}
