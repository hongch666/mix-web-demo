package com.hcsy.spring.infra.repository;

import java.time.LocalDateTime;

import org.springframework.data.r2dbc.repository.Modifying;
import org.springframework.data.r2dbc.repository.Query;
import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.SyncEventOutbox;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/** 同步事件 Outbox 的持久化与到期批次查询 */
public interface SyncEventOutboxRepository extends ReactiveCrudRepository<SyncEventOutbox, Long> {

    /** 按到期时间和主键稳定排序，取最早到期的 100 条记录 */
    Flux<SyncEventOutbox> findTop100ByStatusAndNextAttemptAtLessThanEqualOrderByNextAttemptAtAscIdAsc(
        SyncEventOutbox.Status status, LocalDateTime cutoff);

    /** 仅更新扫描时读取的待处理版本 */
    @Modifying
    @Query("""
        UPDATE sync_event_outbox SET attempts = :attempts, status = :status,
            next_attempt_at = :next, last_error = :error
        WHERE id = :id AND status = 'pending' AND attempts = :previous AND event_id = :eventId
        """)
    Mono<Integer> recordRetry(Long id, String eventId, int previous, int attempts, String status,
        LocalDateTime next, String error);

    /** 按确认时间索引分批清理已发送记录 */
    @Modifying
    @Query("DELETE FROM sync_event_outbox WHERE status = 'sent' AND sent_at < :cutoff ORDER BY sent_at LIMIT :limit")
    Mono<Integer> deleteSentBefore(LocalDateTime cutoff, int limit);

    /** 按创建时间索引分批清理失败记录 */
    @Modifying
    @Query("DELETE FROM sync_event_outbox WHERE status = 'failed' AND created_at < :cutoff ORDER BY created_at LIMIT :limit")
    Mono<Integer> deleteFailedBefore(LocalDateTime cutoff, int limit);

    /** 幂等保存一个目标，待投递浏览事件可合并，保留已开始的退避 */
    @Modifying
    @Query("""
        INSERT INTO sync_event_outbox (event_id, target, resource, change_type, payload, dedupe_key)
        VALUES (:eventId, :target, :resource, :changeType, :payload, :dedupeKey)
        ON DUPLICATE KEY UPDATE
            payload = IF(dedupe_key IS NOT NULL AND status = 'pending', VALUES(payload), payload),
            event_id = IF(dedupe_key IS NOT NULL AND status = 'pending', VALUES(event_id), event_id),
            next_attempt_at = IF(dedupe_key IS NOT NULL AND status = 'pending' AND attempts = 0,
                CURRENT_TIMESTAMP(3), next_attempt_at)
        """)
    Mono<Integer> upsert(String eventId, String target, String resource, String changeType,
        String payload, String dedupeKey);

    /** 确认仍与扫描版本一致的待投递记录 */
    @Modifying
    @Query("""
        UPDATE sync_event_outbox SET status = 'sent', sent_at = CURRENT_TIMESTAMP(3), last_error = ''
        WHERE id = :id AND status = 'pending' AND attempts = :attempts AND event_id = :eventId
        """)
    Mono<Integer> markSent(Long id, int attempts, String eventId);
}
