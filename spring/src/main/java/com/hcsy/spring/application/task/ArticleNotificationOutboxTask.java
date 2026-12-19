package com.hcsy.spring.application.task;

import java.time.Duration;

import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.stereotype.Component;

import com.hcsy.spring.application.service.ArticleNotificationOutboxService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RedisKeys;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;

import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import reactor.core.Disposable;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * 周期扫描文章发布 outbox，使 RabbitMQ 暂时不可用时的事件仍可恢复投递
 */
@Component
@RequiredArgsConstructor
public class ArticleNotificationOutboxTask {

    private final ArticleNotificationOutboxService outboxService;
    private final RedisDistributedLock distributedLock;
    private final SimpleLogger logger;
    private Disposable subscription;

    /**
     * 应用就绪后启动 outbox 投递循环，使用 Redis 分布式锁避免多实例重复扫描同一批事件
     */
    @EventListener(ApplicationReadyEvent.class)
    public void start() {
        subscription = Flux.interval(Duration.ZERO, Duration.ofMillis(Defaults.ARTICLE_NOTIFY_OUTBOX_POLL_INTERVAL_MS))
            .concatMap(ignored -> tryPublishWithLock()
                .onErrorResume(error -> {
                    logger.error(Messages.ARTICLE_NOTIFY_OUTBOX_SCAN_FAIL + error.getMessage(), error);
                    return Mono.empty();
                }))
            .subscribe();
    }

    /**
     * 应用关闭时停止 outbox 扫描
     */
    @PreDestroy
    public void stop() {
        if (subscription != null) {
            subscription.dispose();
        }
    }

    /**
     * 手动触发一次 outbox 投递，等待分布式锁后执行并在完成后释放锁
     */
    public Mono<Void> publishPendingManually() {
        String lockKey = RedisKeys.lockTaskArticleNotifyOutbox();
        return distributedLock.acquireLock(lockKey, Defaults.LOCK_TASK_ARTICLE_NOTIFY_OUTBOX_EXPIRE)
            .flatMap(lockValue -> publishAndRelease(lockKey, lockValue))
            .then();
    }

    /**
     * 获取分布式锁后扫描并投递 outbox，失败时也确保释放锁
     */
    private Mono<Void> tryPublishWithLock() {
        String lockKey = RedisKeys.lockTaskArticleNotifyOutbox();
        return distributedLock.tryLock(lockKey, Defaults.LOCK_TASK_ARTICLE_NOTIFY_OUTBOX_EXPIRE)
            .flatMap(lockValue -> publishAndRelease(lockKey, lockValue))
            .then();
    }

    /**
     * 调用 outbox 投递并在成功或失败时释放分布式锁
     */
    private Mono<Void> publishAndRelease(String lockKey, String lockValue) {
        return outboxService.publishPending()
            .then(Mono.defer(() -> releaseLock(lockKey, lockValue)))
            .onErrorResume(error -> releaseLock(lockKey, lockValue)
                .then(Mono.<Void>error(error)));
    }

    /**
     * 释放 outbox 任务持有的分布式锁并忽略释放结果
     */
    private Mono<Void> releaseLock(String lockKey, String lockValue) {
        return distributedLock.unlock(lockKey, lockValue).then();
    }
}
