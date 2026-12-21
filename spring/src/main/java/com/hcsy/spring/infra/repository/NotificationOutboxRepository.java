package com.hcsy.spring.infra.repository;

import java.time.LocalDateTime;

import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.NotificationOutbox;

import reactor.core.publisher.Flux;

/** 通知 Outbox 的持久化与到期批次查询 */
public interface NotificationOutboxRepository extends ReactiveCrudRepository<NotificationOutbox, Long> {

    /** 按到期时间和主键稳定排序，取最早到期的 100 条记录 */
    Flux<NotificationOutbox> findTop100ByStatusAndNextAttemptAtLessThanEqualOrderByNextAttemptAtAscIdAsc(
        NotificationOutbox.Status status, LocalDateTime cutoff);
}
