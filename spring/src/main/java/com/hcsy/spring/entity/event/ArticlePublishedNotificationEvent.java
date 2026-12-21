package com.hcsy.spring.entity.event;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

/**
 * 描述文章发布后持久投递给 GoZero 通知消费者的事件
 */
@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
public record ArticlePublishedNotificationEvent(
    String eventId,
    Long articleId,
    Long authorId,
    String authorName,
    String title,
    String publishedAt) {

    /** 文章发布通知类型 */
    public static final String TYPE = "article_published";
}
