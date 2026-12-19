package com.hcsy.spring.application.service.impl;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.AsyncSyncService;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.RabbitQueues;
import com.hcsy.spring.common.constants.SyncTarget;
import com.hcsy.spring.common.utils.RabbitMQUtil;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ChangeEvent;
import com.hcsy.spring.entity.event.SyncEventMessage;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * AsyncSyncService 的实现，将文章与数据变更事件发布到 RabbitMQ 同步队列，由 GoZero 与 FastAPI 异步消费
 */
@Service
@RequiredArgsConstructor
public class AsyncSyncServiceImpl implements AsyncSyncService {

    private final RabbitMQUtil rabbitMQUtil;
    private final SimpleLogger logger;

    /**
     * 实现文章变更事件按需发布到 ES、向量库与数仓同步队列
     */
    @Override
    public Mono<Void> syncArticleAsync(Long userId, String username, boolean syncES, boolean syncVector,
        ChangeEvent event) {
        if (event == null) {
            return Mono.empty();
        }
        List<Mono<Void>> tasks = new ArrayList<>();
        if (syncES) {
            tasks.add(publish(RabbitQueues.ES_SYNC, SyncTarget.ES, event));
        }
        if (syncVector) {
            tasks.add(publish(RabbitQueues.VECTOR_SYNC, SyncTarget.VECTOR, event));
        }
        tasks.add(publish(RabbitQueues.WAREHOUSE_SYNC, SyncTarget.WAREHOUSE, event));
        logger.info(Messages.SYNC_TARGETS, buildSyncTargets(syncES, syncVector));
        return Mono.whenDelayError(tasks);
    }

    /**
     * 实现携带变更事件的数仓同步事件发布
     */
    @Override
    public Mono<Void> syncWarehouseAsync(Long userId, String username, Set<String> resources, ChangeEvent event) {
        if (event == null) {
            return Mono.empty();
        }
        return publish(RabbitQueues.WAREHOUSE_SYNC, SyncTarget.WAREHOUSE, event);
    }

    /**
     * 实现向 Neo4j 同步队列发布图谱变更事件
     */
    @Override
    public Mono<Void> syncNeo4jAsync(String methodName, String description, ChangeEvent event) {
        if (event == null) {
            return Mono.empty();
        }
        logger.info(Messages.NEO4J_SYNC_TASK_START_MESSAGE, methodName, description);
        return publish(RabbitQueues.NEO4J_SYNC, SyncTarget.NEO4J, event);
    }

    /**
     * 发布单条同步事件到指定队列，失败只记录日志不中断其他队列发布
     */
    private Mono<Void> publish(String queue, String target, ChangeEvent event) {
        SyncEventMessage message = SyncEventMessage.from(event, target);
        return Mono.defer(() -> rabbitMQUtil.sendMessage(queue, message))
            .doOnSuccess(ignored -> logger.info(Messages.SYNC_MQ_PUBLISH_SUCCESS, target, queue))
            .onErrorResume(error -> {
                logger.error(Messages.SYNC_MQ_PUBLISH_FAIL, target, queue, error.getMessage(), error);
                return Mono.empty();
            });
    }

    /**
     * 拼装本次实际触发的同步目标，用于日志区分跳过的目标
     */
    private String buildSyncTargets(boolean syncES, boolean syncVector) {
        List<String> targets = new ArrayList<>();
        if (syncES) {
            targets.add(Messages.SYNC_TARGET_ES);
        }
        if (syncVector) {
            targets.add(Messages.SYNC_TARGET_VECTOR);
        }
        targets.add(Messages.SYNC_TARGET_WAREHOUSE);
        return String.join("、", targets);
    }
}
