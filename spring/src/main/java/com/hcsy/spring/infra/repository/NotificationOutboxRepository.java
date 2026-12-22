package com.hcsy.spring.infra.repository;

import java.time.LocalDateTime;

import org.springframework.data.r2dbc.repository.Modifying;
import org.springframework.data.r2dbc.repository.Query;
import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.NotificationOutbox;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/** 通知 Outbox 的持久化与到期批次查询 */
public interface NotificationOutboxRepository extends ReactiveCrudRepository<NotificationOutbox, Long> {

    /** 按到期时间和主键稳定排序，取最早到期的 100 条记录 */
    Flux<NotificationOutbox> findTop100ByStatusAndNextAttemptAtLessThanEqualOrderByNextAttemptAtAscIdAsc(
        NotificationOutbox.Status status, LocalDateTime cutoff);

    /** 仅将仍待投递的记录标记为已发送 */
    @Modifying
    @Query("""
        UPDATE notification_outbox SET status = 'sent', sent_at = :sentAt, last_error = ''
        WHERE id = :id AND status = 'pending'
        """)
    Mono<Integer> markSent(Long id, LocalDateTime sentAt);

    /** 仅更新尝试次数与扫描时一致的待投递记录 */
    @Modifying
    @Query("""
        UPDATE notification_outbox SET status = :status, attempts = :attempts,
            next_attempt_at = :next, last_error = :error
        WHERE id = :id AND status = 'pending' AND attempts = :previous
        """)
    Mono<Integer> recordRetry(Long id, int previous, int attempts, String status, LocalDateTime next, String error);
}
