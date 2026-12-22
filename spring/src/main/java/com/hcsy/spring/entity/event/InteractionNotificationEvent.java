package com.hcsy.spring.entity.event;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;

/** 业务事务内保存的用户互动通知快照 */
@JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
@JsonInclude(JsonInclude.Include.NON_NULL)
public record InteractionNotificationEvent(
    Long senderId, String senderName, Long receiverId, Long relationId,
    Long articleId, String title, Long commentId, String content, String occurredAt) {

    /** 支持通知的用户互动类型 */
    public enum Type {
        USER_FOLLOWED("user_followed"), USER_UNFOLLOWED("user_unfollowed"), ARTICLE_LIKED(
            "article_liked"), ARTICLE_UNLIKED("article_unliked"), ARTICLE_COLLECTED(
                "article_collected"), ARTICLE_UNCOLLECTED(
                    "article_uncollected"), ARTICLE_COMMENTED("article_commented");

        private final String value;

        /** 初始化互动通知类型的标识 */
        Type(String value) {
            this.value = value;
        }

        /** 返回事件类型字符串 */
        public String value() {
            return value;
        }

        /** 支持通知的用户互动类型? */
        public String eventId(Long recordId) {
            return value.replace('_', '-') + ":" + recordId;
        }
    }
}
