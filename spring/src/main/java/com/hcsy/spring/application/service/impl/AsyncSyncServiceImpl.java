package com.hcsy.spring.application.service.impl;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.AsyncSyncService;
import com.hcsy.spring.application.service.SyncOutboxService;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.SyncTarget;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.event.ChangeEvent;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/** 将现有同步入口接收的变更事件按原目标写入 Outbox */
@Service
@RequiredArgsConstructor
public class AsyncSyncServiceImpl implements AsyncSyncService {
    private final SyncOutboxService outboxService;
    private final SimpleLogger logger;

    /** 按原开关将文章事件写入 ES、向量和数仓目标 */
    @Override
    public Mono<Void> syncArticleAsync(Long userId, String username, boolean syncES, boolean syncVector,
        ChangeEvent event) {
        List<String> targets = new ArrayList<>();
        if (syncES) {
            targets.add(SyncTarget.ES);
        }
        if (syncVector) {
            targets.add(SyncTarget.VECTOR);
        }
        targets.add(SyncTarget.WAREHOUSE);
        return enqueue(event, targets);
    }

    /** 将原数仓同步事件持久化 */
    @Override
    public Mono<Void> syncWarehouseAsync(Long userId, String username, Set<String> resources, ChangeEvent event) {
        return enqueue(event, List.of(SyncTarget.WAREHOUSE));
    }

    /** 将原图谱同步事件持久化，包含取消发布入口 */
    @Override
    public Mono<Void> syncNeo4jAsync(String methodName, String description, ChangeEvent event) {
        return enqueue(event, List.of(SyncTarget.NEO4J));
    }

    /** 沿用异步副作用失败语义并记录事件、资源和目标 */
    private Mono<Void> enqueue(ChangeEvent event, List<String> targets) {
        if (event == null) {
            return Mono.empty();
        }
        return Mono.defer(() -> outboxService.enqueue(event, targets))
            .onErrorResume(error -> {
                logger.error(Messages.SYNC_OUTBOX_ENQUEUE_FAILED, event.getEventId(), event.getResource(),
                    targets, error.getMessage(), error);
                return Mono.empty();
            });
    }
}
