package com.hcsy.spring.application.task;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.Duration;
import java.util.UUID;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import com.hcsy.spring.application.service.TokenService;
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

class TokenCleanupTaskTest {
    // 验证该场景的预期行为
    @Test
    @DisplayName("获取任务锁后执行清理并释放锁")
    void cleansAndReleasesLock() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(lock.tryLock(anyString(), anyLong())).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        StepVerifier.create(new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil).cleanupExpiredTokens())
            .verifyComplete();
        verify(service).cleanupExpiredTokens();
        verify(lock).unlock(anyString(), eq("lock"));
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    @Test
    @DisplayName("定时任务重复订阅每次生成不同锁标识并分别释放")
    void scheduledCleanupCreatesFreshLockValuePerSubscription() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(lock.tryLock(anyString(), anyLong()))
            .thenAnswer(invocation -> Mono.just(UUID.randomUUID().toString()));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), anyString())).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        Mono<Void> scheduled = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil).cleanupExpiredTokens();

        StepVerifier.create(scheduled).verifyComplete();
        StepVerifier.create(scheduled).verifyComplete();

        ArgumentCaptor<String> lockValues = ArgumentCaptor.forClass(String.class);
        verify(lock, times(2)).unlock(anyString(), lockValues.capture());
        assertThat(lockValues.getAllValues()).hasSize(2).doesNotHaveDuplicates();
        verify(lock, times(2)).tryLock(anyString(), anyLong());
    }

    // 验证手动触发通过带最大等待时长的分布式锁串行执行，并在完成后释放锁
    @Test
    @DisplayName("手动清理在有限等待内获取锁成功后执行并释放锁")
    void manualCleanupAcquiresWaitingLockAndReleases() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class))).thenReturn(Mono.just("lock"));
        when(service.cleanupExpiredTokens()).thenReturn(Mono.empty());
        when(lock.unlock(anyString(), eq("lock"))).thenReturn(Mono.just(true));
        when(rabbitMQUtil.sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any())).thenReturn(Mono.empty());
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil);

        StepVerifier.create(task.cleanupExpiredTokensManually())
            .verifyComplete();

        verify(service).cleanupExpiredTokens();
        verify(lock).acquireLock(anyString(), anyLong(), any(Duration.class));
        verify(lock).unlock(anyString(), eq("lock"));
        verify(rabbitMQUtil).sendMessage(eq(RabbitQueues.TASK_RUN_RECORD), any());
    }

    @Test
    @DisplayName("手动清理等待锁超时时传播繁忙错误且不执行清理")
    void manualCleanupPropagatesBusyErrorOnLockTimeout() {
        TokenService service = mock(TokenService.class);
        RedisDistributedLock lock = mock(RedisDistributedLock.class);
        RabbitMQUtil rabbitMQUtil = mock(RabbitMQUtil.class);
        when(lock.acquireLock(anyString(), anyLong(), any(Duration.class)))
            .thenReturn(Mono.error(BusinessException.builder()
                .httpStatus(HttpCode.TOO_MANY_REQUESTS).errorMessage(Messages.LOCK_BUSY).build()));
        TokenCleanupTask task = new TokenCleanupTask(service, mock(SimpleLogger.class), lock,
            mock(MetricsRecorder.class), rabbitMQUtil);

        StepVerifier.create(task.cleanupExpiredTokensManually())
            .expectErrorSatisfies(error -> {
                assertThat(error).isInstanceOf(BusinessException.class);
                BusinessException business = (BusinessException) error;
                assertThat(business.getHttpStatus()).isEqualTo(HttpCode.TOO_MANY_REQUESTS);
                assertThat(business.getErrorMessage()).isEqualTo(Messages.LOCK_BUSY);
            })
            .verify();

        verify(lock, times(0)).unlock(anyString(), anyString());
        verify(service, times(0)).cleanupExpiredTokens();
    }
}
