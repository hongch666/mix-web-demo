package com.hcsy.spring.application.service.impl;

import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Collectors;

import org.springframework.stereotype.Service;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.SyncOutboxService;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.constants.SyncTarget;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.properties.SyncOutboxProperties;
import com.hcsy.spring.entity.event.ChangeEvent;
import com.hcsy.spring.entity.event.SyncEventMessage;
import com.hcsy.spring.entity.po.SyncEventOutbox;
import com.hcsy.spring.infra.repository.SyncEventOutboxRepository;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/** 持久化 AOP 采集的同步事件，并按目标确认投递 */
@Service
@RequiredArgsConstructor
public class SyncOutboxServiceImpl implements SyncOutboxService {

    private static final int MAX_ATTEMPTS = 10;
    private static final int MAX_DELAY_SECONDS = 300;
    private static final int CLEANUP_LIMIT = 1000;
    private static final int MAX_ERROR_LENGTH = 512;
    private static final Map<String, String> QUEUES = Map.of(
        SyncTarget.ES, RabbitQueues.ES_SYNC, SyncTarget.VECTOR, RabbitQueues.VECTOR_SYNC,
        SyncTarget.NEO4J, RabbitQueues.NEO4J_SYNC, SyncTarget.WAREHOUSE, RabbitQueues.WAREHOUSE_SYNC);

    private final SyncEventOutboxRepository repository;
    private final RabbitMQUtil rabbitMQ;
    private final ObjectMapper mapper;
    private final TransactionalOperator transaction;
    private final SyncOutboxProperties properties;
    private final SimpleLogger logger;

    /** 持久化切面采集的原始事件，每次调用内各目标共同提交 */
    @Override
    public Mono<Void> enqueue(ChangeEvent event, List<String> targets) {
        if (event == null || targets.isEmpty()) {
            return Mono.empty();
        }
        return transaction.transactional(Mono.defer(() -> {
            List<String> distinctTargets = targets.stream().distinct().toList();
            if (!QUEUES.keySet().containsAll(distinctTargets)) {
                return Mono.error(new IllegalArgumentException(Messages.SYNC_TARGET_UNKNOWN));
            }
            return insert(event, distinctTargets, SyncAction.VIEW.value().equals(event.getAction())
                && event.getIds() != null && event.getIds().size() == 1);
        }));
    }

    /** 投递一批已到期事件并清理超过保留期的记录 */
    @Override
    public Mono<Void> publishPending() {
        return Mono.defer(() -> repository
            .findTop100ByStatusAndNextAttemptAtLessThanEqualOrderByNextAttemptAtAscIdAsc(
                SyncEventOutbox.Status.pending, LocalDateTime.now())
            .collect(Collectors.groupingBy(SyncEventOutbox::getTarget))
            .flatMapMany(groups -> Flux.fromIterable(groups.entrySet()))
            .flatMap(group -> publishGroup(group.getKey(), group.getValue()))
            .then(Mono.defer(this::cleanup)));
    }

    /** 在当前事务写入各目标行，浏览事件仅合并待投递记录 */
    private Mono<Void> insert(ChangeEvent event, List<String> targets, boolean view) {
        return Mono.defer(() -> {
            List<SyncEventOutbox> rows = new ArrayList<>(targets.size());
            long window = Instant.now().getEpochSecond() / properties.viewWindowSeconds();
            try {
                for (String target : targets) {
                    SyncEventMessage message = SyncEventMessage.from(event, target);
                    SyncEventOutbox row = new SyncEventOutbox();
                    row.setEventId(message.eventId());
                    row.setResource(message.resource());
                    row.setChangeType(message.changeType());
                    row.setTarget(target);
                    row.setPayload(mapper.writeValueAsString(message));
                    if (view) {
                        row.setDedupeKey("view:" + target + ":" + event.getIds().get(0) + ":" + window);
                    }
                    rows.add(row);
                }
            } catch (JsonProcessingException error) {
                return Mono.error(error);
            }
            return Flux.fromIterable(rows)
                .concatMap(row -> repository.upsert(row.getEventId(), row.getTarget(), row.getResource(),
                    row.getChangeType(), row.getPayload(), row.getDedupeKey()))
                .reduce(0, Integer::sum)
                .doOnNext(count -> logger.info(Messages.SYNC_OUTBOX_ROWS_CHANGED, count)).then();
        });
    }

    /** 逐条接收确认，连接中断时保留此前已收到的结果 */
    private Mono<Void> publishGroup(String target, List<SyncEventOutbox> rows) {
        Map<Long, String> payloads = rows.stream().collect(
            Collectors.toMap(SyncEventOutbox::getId, SyncEventOutbox::getPayload));
        Map<Long, String> confirmed = new ConcurrentHashMap<>();
        return Mono.defer(() -> rabbitMQ.sendJsonBatch(QUEUES.get(target), payloads)
            .timeout(Duration.ofSeconds(15))
            .doOnNext(result -> confirmed.put(Long.valueOf(result.getOutboundMessage().getProperties().getMessageId()),
                result.isAck() && !result.isReturned() ? "" : Messages.RABBITMQ_MESSAGE_UNCONFIRMED))
            .then()
            .onErrorResume(error -> {
                String message = error.getMessage();
                for (SyncEventOutbox row : rows) {
                    confirmed.putIfAbsent(row.getId(), message == null || message.isBlank()
                        ? Messages.RABBITMQ_MESSAGE_UNCONFIRMED
                        : message);
                }
                return Mono.empty();
            })
            .then(Mono.defer(() -> {
                List<SyncEventOutbox> sent = rows.stream()
                    .filter(row -> "".equals(confirmed.get(row.getId()))).toList();
                return transaction.transactional(markSent(sent).thenMany(Flux.fromIterable(rows)
                    .filter(row -> !"".equals(confirmed.get(row.getId())))
                    .concatMap(row -> recordRetry(row,
                        confirmed.getOrDefault(row.getId(), Messages.RABBITMQ_MESSAGE_UNCONFIRMED))))
                    .then());
            })));
    }

    /** 标记确认成功的原始版本，避免覆盖投递期间合并的新浏览事件 */
    private Mono<Void> markSent(List<SyncEventOutbox> rows) {
        return Flux.fromIterable(rows)
            .concatMap(row -> repository.markSent(row.getId(), row.getAttempts(), row.getEventId()))
            .reduce(0, Integer::sum)
            .doOnNext(count -> logger.info(Messages.SYNC_OUTBOX_ROWS_CHANGED, count)).then();
    }

    /** 按尝试次数退避，达到上限时标记失败 */
    private Mono<Void> recordRetry(SyncEventOutbox row, String error) {
        logger.warning(Messages.SYNC_OUTBOX_RETRY + row.getId() + " " + error);
        int attempts = row.getAttempts() + 1;
        long delay = Math.min(1L << Math.min(attempts, 9), MAX_DELAY_SECONDS);
        return repository.recordRetry(row.getId(), row.getEventId(), row.getAttempts(), attempts,
            attempts >= MAX_ATTEMPTS ? "failed" : "pending", LocalDateTime.now().plusSeconds(delay),
            error.substring(0, Math.min(error.length(), MAX_ERROR_LENGTH))).then();
    }

    /** 分批清理过期的已发送和失败记录 */
    private Mono<Void> cleanup() {
        LocalDateTime now = LocalDateTime.now();
        return repository.deleteSentBefore(now.minusDays(7), CLEANUP_LIMIT)
            .zipWith(repository.deleteFailedBefore(now.minusDays(30), CLEANUP_LIMIT))
            .doOnNext(counts -> logger.info(Messages.SYNC_OUTBOX_CLEANED, counts.getT1(), counts.getT2())).then();
    }
}
