package com.hcsy.spring.application.service;

import reactor.core.publisher.Mono;

/**
 * 定时任务触发业务接口，定义手动触发定时任务并交由后台异步执行的响应式操作
 */
public interface TaskService {
    /**
     * 手动触发一次过期Token清理任务，抢锁成功后后台异步执行并立即返回，锁繁忙时返回 429 错误
     */
    Mono<Void> triggerTokenCleanup();

    /**
     * 手动触发一次通知 outbox 投递任务，抢锁成功后后台异步执行并立即返回，锁繁忙时返回 429 错误
     */
    Mono<Void> triggerNotificationOutbox();

    /** 后台触发同步事件投递任务 */
    Mono<Void> triggerSyncOutbox();
}
