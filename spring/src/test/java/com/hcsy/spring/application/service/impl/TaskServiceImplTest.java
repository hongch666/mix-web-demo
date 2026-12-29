package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.contains;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.timeout;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Duration;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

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
        stubLockExecution(lock);
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());

        TaskServiceImpl taskService = new TaskServiceImpl(
            new TokenCleanupTask(service, mock(SimpleLogger.class), lock, mock(MetricsRecorder.class), rabbitMQUtil),
            mock(NotificationOutboxTask.class),
            mock(SimpleLogger.class), mock(SyncOutboxTask.class));
        try {
            StepVerifier.create(taskService.triggerTokenCleanup())
                .verifyComplete();

            verify(service, timeout(1000)).cleanupExpiredTokens();
            verify(lock, timeout(1000)).acquireLock(anyString(), anyLong(), any(Duration.class));
            verify(lock, timeout(1000)).unlock(anyString(), eq("lock"));
        } finally {
            taskService.shutdown();
        }
    }

    @Test
    @DisplayName("手动触发抢锁 429 繁忙错误透传给调用方不再吞掉")
    void triggerTokenCleanupPropagatesBusy429ToCaller() {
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
        try {
            StepVerifier.create(taskService.triggerTokenCleanup())
                .expectErrorSatisfies(TaskServiceImplTest::assertBusy)
                .verify();

            verify(logger, timeout(1000)).error(contains(Messages.LOCK_BUSY), any(Throwable.class));
            ArgumentCaptor<Duration> waitCaptor = ArgumentCaptor.forClass(Duration.class);
            verify(lock).acquireLock(anyString(), anyLong(), waitCaptor.capture());
            assertThat(waitCaptor.getValue().toMillis()).isPositive();
            verify(service, never()).cleanupExpiredTokens();
        } finally {
            taskService.shutdown();
        }
    }

    @Test
    @DisplayName("手动触发在后台订阅文章通知outbox投递链并立即返回")
    void triggerNotificationOutboxRunsInBackground() {
        NotificationOutboxTask outboxTask = mock(NotificationOutboxTask.class);
        when(outboxTask.publishPendingManually(any())).thenAnswer(invocation -> {
            invocation.getArgument(0, Runnable.class).run();
            return Mono.empty();
        });
        TaskServiceImpl taskService = new TaskServiceImpl(
            mock(TokenCleanupTask.class),
            outboxTask,
            mock(SimpleLogger.class), mock(SyncOutboxTask.class));
        try {
            StepVerifier.create(taskService.triggerNotificationOutbox())
                .verifyComplete();

            verify(outboxTask, timeout(1000)).publishPendingManually(any());
        } finally {
            taskService.shutdown();
        }
    }

    @Test
    @DisplayName("同步投递手动方法后台异常在锁获取后只记日志不影响 HTTP 成功返回")
    void triggerSyncOutboxLogsPostStartErrorWithoutFailingTrigger() {
        SyncOutboxTask syncTask = mock(SyncOutboxTask.class);
        when(syncTask.publishPendingManually(any())).thenAnswer(invocation -> {
            invocation.getArgument(0, Runnable.class).run();
            return Mono.error(new IllegalStateException("publish later failed"));
        });
        SimpleLogger logger = mock(SimpleLogger.class);
        TaskServiceImpl taskService = new TaskServiceImpl(
            mock(TokenCleanupTask.class), mock(NotificationOutboxTask.class), logger, syncTask);
        try {
            StepVerifier.create(taskService.triggerSyncOutbox()).verifyComplete();
            verify(logger, timeout(1000)).error(contains("publish later failed"), any(Throwable.class));
        } finally {
            taskService.shutdown();
        }
    }

    @Test
    @DisplayName("首次手动任务执行中再次触发立即收到 429 且停机 dispose 触发解锁")
    void secondTriggerGets429AndShutdownDisposesTaskReleasingLock() throws Exception {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        stubLockExecution(lock);
        CountDownLatch running = new CountDownLatch(1);
        when(service.cleanupExpiredTokens()).thenAnswer(invocation -> {
            running.countDown();
            return Mono.never();
        });
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        TaskServiceImpl taskService = new TaskServiceImpl(
            new TokenCleanupTask(service, mock(SimpleLogger.class), lock, mock(MetricsRecorder.class), rabbitMQUtil),
            mock(NotificationOutboxTask.class), mock(SimpleLogger.class), mock(SyncOutboxTask.class));

        StepVerifier.create(taskService.triggerTokenCleanup()).verifyComplete();
        assertThat(running.await(2, TimeUnit.SECONDS)).isTrue();

        StepVerifier.create(taskService.triggerTokenCleanup())
            .expectErrorSatisfies(TaskServiceImplTest::assertBusy)
            .verify();

        taskService.shutdown();
        verify(lock, timeout(1000)).unlock(anyString(), eq("lock"));
    }

    @Test
    @DisplayName("停机后新的手动触发请求返回 429 不再启动任务")
    void triggerAfterShutdownRejectedWithBusy() {
        TokenCleanupTask tokenTask = mock(TokenCleanupTask.class);
        TaskServiceImpl taskService = new TaskServiceImpl(tokenTask,
            mock(NotificationOutboxTask.class), mock(SimpleLogger.class), mock(SyncOutboxTask.class));

        taskService.shutdown();

        StepVerifier.create(taskService.triggerTokenCleanup())
            .expectErrorSatisfies(TaskServiceImplTest::assertBusy)
            .verify();
    }

    private static void stubLockExecution(RedisDistributedLock lock) {
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class))).thenReturn(Mono.just("lock"));
        when(lock.withHeartbeat(anyString(), anyString(), anyLong(), any()))
            .thenAnswer(invocation -> invocation.getArgument(3));
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
    }

    private static void assertBusy(Throwable error) {
        assertThat(error).isInstanceOf(BusinessException.class);
        BusinessException business = (BusinessException) error;
        assertThat(business.getHttpStatus()).isEqualTo(HttpCode.TOO_MANY_REQUESTS);
        assertThat(business.getErrorMessage()).isEqualTo(Messages.LOCK_BUSY);
    }
}
