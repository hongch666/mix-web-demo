package com.hcsy.spring.application.service;

import java.util.List;

import com.hcsy.spring.entity.event.ChangeEvent;

import reactor.core.publisher.Mono;

/** 同步事件入队与后台投递 */
public interface SyncOutboxService {
    /** 保存切面采集的事件及其同步目标 */
    Mono<Void> enqueue(ChangeEvent event, List<String> targets);

    /** 投递到期事件 */
    Mono<Void> publishPending();
}
