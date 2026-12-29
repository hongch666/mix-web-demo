package com.hcsy.spring.application.task;

import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

import org.assertj.core.api.Assertions;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import com.hcsy.spring.application.service.NotificationOutboxService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.observability.MetricsRecorder;

import reactor.core.Disposable;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class NotificationOutboxTaskTest {

    /**
     * 手动触发应等待分布式锁获取成功后投递 outbox，并在完成后释放锁
     */
    @Test
    @DisplayName("手动投递等待分布式锁成功并释放")
    void manualPublishAcquiresWaitingLockAndReleases() {
        NotificationOutboxService outboxService = mock(NotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        when(lock.acquireLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(outboxService.publishPending()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        RabbitMQUtil mq = mock(RabbitMQUtil.class);
        when(mq.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        NotificationOutboxTask task = new NotificationOutboxTask(
            outboxService, lock, mock(SimpleLogger.class), mock(MetricsRecorder.class), mq);

        StepVerifier.create(task.publishPendingManually())
            .verifyComplete();

        verify(lock).acquireLock(anyString(), anyLong());
        verify(outboxService).publishPending();
        verify(lock).unlock(anyString(), eq("lock"));
        verify(mq).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    /**
     * 投递失败时应释放已持有的分布式锁并向上传递错误
     */
    @Test
    @DisplayName("手动投递失败时仍释放分布式锁")
    void manualPublishReleasesLockWhenPublishFails() {
        NotificationOutboxService outboxService = mock(NotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        when(lock.acquireLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(outboxService.publishPending()).thenReturn(Mono.error(new IllegalStateException("publish failed")));
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        RabbitMQUtil mq = mock(RabbitMQUtil.class);
        when(mq.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        NotificationOutboxTask task = new NotificationOutboxTask(
            outboxService, lock, mock(SimpleLogger.class), mock(MetricsRecorder.class), mq);

        StepVerifier.create(task.publishPendingManually())
            .expectErrorMatches(error -> error.getMessage().equals("publish failed"))
            .verify();

        verify(lock).unlock(anyString(), eq("lock"));
        verify(mq).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    @Test
    @DisplayName("定时投递未获取锁时跳过扫描和任务记录")
    void scheduledPublishSkipsWhenLocked() {
        NotificationOutboxService service = mock(NotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        RabbitMQUtil mq = mock(RabbitMQUtil.class);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.empty());
        NotificationOutboxTask task = new NotificationOutboxTask(service, lock, mock(SimpleLogger.class),
            mock(MetricsRecorder.class), mq);

        StepVerifier.create(task.publishPending()).verifyComplete();

        verify(service, never()).publishPending();
        verify(lock, never()).unlock(anyString(), anyString());
        verify(mq, never()).sendMessage(anyString(), any());
    }

    @Test
    @DisplayName("定时投递每次订阅都重新获取锁并记录执行结果")
    void scheduledPublishRunsOnEachSubscription() {
        NotificationOutboxService service = mock(NotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        RabbitMQUtil mq = mock(RabbitMQUtil.class);
        MetricsRecorder metrics = mock(MetricsRecorder.class);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(lock.unlock(anyString(), anyString())).thenReturn(Mono.just(true));
        when(service.publishPending()).thenReturn(Mono.empty());
        when(mq.sendMessage(anyString(), any())).thenReturn(Mono.empty());
        NotificationOutboxTask task = new NotificationOutboxTask(service, lock, mock(SimpleLogger.class), metrics, mq);

        Mono<Void> scheduled = task.publishPending();
        verify(lock, never()).tryLock(anyString(), anyLong());
        StepVerifier.create(scheduled).verifyComplete();
        StepVerifier.create(scheduled).verifyComplete();

        verify(lock, times(2)).tryLock(anyString(), anyLong());
        verify(lock, times(2)).unlock(anyString(), eq("lock"));
        verify(service, times(2)).publishPending();
        verify(metrics, times(2)).recordTask(eq(Defaults.NOTIFICATION_OUTBOX_TASK_NAME),
            eq(Defaults.METRIC_STATUS_SUCCESS), anyLong());
        verify(mq, times(2)).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    @Test
    @DisplayName("取消投递时释放已经持有的锁")
    void scheduledPublishReleasesLockOnCancellation() {
        NotificationOutboxService service = mock(NotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(lock.unlock(anyString(), anyString())).thenReturn(Mono.just(true));
        when(service.publishPending()).thenReturn(Mono.never());
        NotificationOutboxTask task = new NotificationOutboxTask(service, lock, mock(SimpleLogger.class),
            mock(MetricsRecorder.class), mock(RabbitMQUtil.class));

        var subscription = task.publishPending().subscribe();
        verify(service).publishPending();
        subscription.dispose();

        verify(lock).unlock(anyString(), eq("lock"));
    }

    @Test
    @DisplayName("手动投递本地已占用时返回 429 繁忙异常")
    void manualPublishReturnsBusyWhenLocalPermitOccupied() throws Exception {
        NotificationOutboxService service = mock(NotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        when(lock.acquireLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        CountDownLatch running = new CountDownLatch(1);
        when(service.publishPending()).thenAnswer(invocation -> {
            running.countDown();
            return Mono.never();
        });
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        NotificationOutboxTask task = new NotificationOutboxTask(service, lock, mock(SimpleLogger.class),
            mock(MetricsRecorder.class), mock(RabbitMQUtil.class));

        Disposable first = task.publishPendingManually().subscribe();
        try {
            Assertions.assertThat(running.await(2, TimeUnit.SECONDS)).isTrue();
            StepVerifier.create(task.publishPendingManually())
                .expectErrorMatches(error -> error instanceof BusinessException be
                    && be.getHttpStatus() == 429)
                .verify();
        } finally {
            first.dispose();
        }
        verify(lock, times(1)).acquireLock(anyString(), anyLong());
    }

    @Test
    @DisplayName("解锁异常只记录日志不覆盖投递结果")
    void unlockErrorDoesNotFailManualPublish() {
        NotificationOutboxService service = mock(NotificationOutboxService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        when(lock.acquireLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.publishPending()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock")))
            .thenReturn(Mono.error(new IllegalStateException("unlock down")));
        RabbitMQUtil mq = mock(RabbitMQUtil.class);
        when(mq.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        NotificationOutboxTask task = new NotificationOutboxTask(service, lock, mock(SimpleLogger.class),
            mock(MetricsRecorder.class), mq);

        StepVerifier.create(task.publishPendingManually()).verifyComplete();
    }
}
