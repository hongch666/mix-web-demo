package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.timeout;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Duration;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import com.hcsy.spring.application.service.TokenService;
import com.hcsy.spring.application.task.NotificationOutboxTask;
import com.hcsy.spring.application.task.SyncOutboxTask;
import com.hcsy.spring.application.task.TokenCleanupTask;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.RedisDistributedLock;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.observability.MetricsRecorder;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class TaskServiceImplTest {
    @Test
    @DisplayName("手动触发在后台订阅清理链并立即返回")
    void triggerTokenCleanupRunsCleanupInBackground() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class))).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());

        TaskServiceImpl taskService = new TaskServiceImpl(
            new TokenCleanupTask(service, mock(SimpleLogger.class), lock, mock(MetricsRecorder.class), rabbitMQUtil),
            mock(NotificationOutboxTask.class),
            mock(SimpleLogger.class), mock(SyncOutboxTask.class));

        StepVerifier.create(taskService.triggerTokenCleanup())
            .verifyComplete();

        verify(service, timeout(1000)).cleanupExpiredTokens();
        verify(lock).acquireLock(anyString(), anyLong(), any(Duration.class));
        verify(lock).unlock(anyString(), eq("lock"));
    }

    @Test
    @DisplayName("手动触发锁等待超时只记录繁忙错误且不堆积后台轮询")
    void triggerTokenCleanupLogsBusyErrorWithoutInfinitePolling() {
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class)))
            .thenReturn(Mono.error(BusinessException.builder()
                .httpStatus(HttpCode.TOO_MANY_REQUESTS).errorMessage(Messages.LOCK_BUSY).build()));
        TokenService service = mock(TokenService.class);
        SimpleLogger logger = mock(SimpleLogger.class);
        TaskServiceImpl taskService = new TaskServiceImpl(
            new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
                mock(MetricsRecorder.class), mock(RabbitMQUtil.class)),
            mock(NotificationOutboxTask.class), logger, mock(SyncOutboxTask.class));

        StepVerifier.create(taskService.triggerTokenCleanup()).verifyComplete();

        verify(logger, timeout(1000)).error(contains(Messages.LOCK_BUSY), any(Throwable.class));
        ArgumentCaptor<Duration> waitCaptor = ArgumentCaptor.forClass(Duration.class);
        verify(lock).acquireLock(anyString(), anyLong(), waitCaptor.capture());
        assertThat(waitCaptor.getValue().toMillis()).isPositive();
    }

    @Test
    @DisplayName("手动触发在后台订阅文章通知outbox投递链并立即返回")
    void triggerNotificationOutboxRunsInBackground() {
        NotificationOutboxTask outboxTask = mock(NotificationOutboxTask.class);
        when(outboxTask.publishPendingManually()).thenReturn(Mono.empty());
        TaskServiceImpl taskService = new TaskServiceImpl(
            mock(TokenCleanupTask.class),
            outboxTask,
            mock(SimpleLogger.class), mock(SyncOutboxTask.class));

        StepVerifier.create(taskService.triggerNotificationOutbox())
            .verifyComplete();

        verify(outboxTask, timeout(1000)).publishPendingManually();
    }
}
