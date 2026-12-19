package com.hcsy.spring.entity.event;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.json.JsonMapper;

class ArticlePublishedNotificationEventTest {

    /**
     * 校验全局下划线命名策略下，文章发布通知事件仍按 GoZero 消费者约定的驼峰字段序列化
     */
    @Test
    @DisplayName("文章发布通知事件序列化保持驼峰字段")
    void serializesCamelCasePayloadForGoZeroConsumer() throws Exception {
        ObjectMapper mapper = JsonMapper.builder()
            .propertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
            .build();
        ArticlePublishedNotificationEvent event = new ArticlePublishedNotificationEvent(
            "article-published:event-1", 11L, 5L, "作者", "标题", "2026-12-19T10:00:00");

        String json = mapper.writeValueAsString(event);

        assertThat(json).contains(
            "\"eventId\":\"article-published:event-1\"",
            "\"articleId\":11",
            "\"authorId\":5",
            "\"authorName\":\"作者\"",
            "\"publishedAt\":\"2026-12-19T10:00:00\"");
        assertThat(json).doesNotContain("event_id", "article_id", "author_id");
    }
}
