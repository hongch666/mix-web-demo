package com.hcsy.spring.application.service;

import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;
import com.hcsy.spring.entity.event.InteractionNotificationEvent;

import reactor.core.publisher.Mono;

/** 通知事件入队与后台投递 */
public interface NotificationOutboxService {
    /** 将文章发布通知加入当前业务事务 */
    Mono<Void> enqueue(ArticlePublishedNotificationEvent event);

    /** 将用户互动通知加入当前业务事务 */
    Mono<Void> enqueue(InteractionNotificationEvent.Type type, Long recordId, InteractionNotificationEvent payload);

    /** 投递到期事件 */
    Mono<Void> publishPending();
}
