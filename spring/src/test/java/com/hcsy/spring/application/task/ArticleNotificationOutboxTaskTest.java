package com.hcsy.spring.application.task;

import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.application.service.ArticleNotificationOutboxService;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class ArticleNotificationOutboxTaskTest {

    /**
     * 手动触发应等待分布式锁获取成功后投递 outbox，并在完成后释放锁
     */
    @Test
    @DisplayName("手动投递等待分布式锁成功并释放")
    void manualPublishAcquiresWaitingLockAndReleases() {
        ArticleNotificationOutboxService outboxService = mock(ArticleNotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.acquireLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(outboxService.publishPending()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        ArticleNotificationOutboxTask task = new ArticleNotificationOutboxTask(
            outboxService, lock, mock(SimpleLogger.class));

        StepVerifier.create(task.publishPendingManually())
            .verifyComplete();

        verify(lock).acquireLock(anyString(), anyLong());
        verify(outboxService).publishPending();
        verify(lock).unlock(anyString(), eq("lock"));
    }

    /**
     * 投递失败时应释放已持有的分布式锁并向上传递错误
     */
    @Test
    @DisplayName("手动投递失败时仍释放分布式锁")
    void manualPublishReleasesLockWhenPublishFails() {
        ArticleNotificationOutboxService outboxService = mock(ArticleNotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.acquireLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(outboxService.publishPending()).thenReturn(Mono.error(new IllegalStateException("publish failed")));
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        ArticleNotificationOutboxTask task = new ArticleNotificationOutboxTask(
            outboxService, lock, mock(SimpleLogger.class));

        StepVerifier.create(task.publishPendingManually())
            .expectErrorMatches(error -> error.getMessage().equals("publish failed"))
            .verify();

        verify(lock).unlock(anyString(), eq("lock"));
    }
}
