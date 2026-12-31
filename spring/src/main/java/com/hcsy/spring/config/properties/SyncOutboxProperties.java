package com.hcsy.spring.config.properties;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

import com.hcsy.spring.common.constants.Messages;

/** 同步事件浏览合并配置
 * @param viewWindowSeconds 同一文章浏览事件的合并窗口秒数
 */
@ConfigurationProperties("sync.outbox")
public record SyncOutboxProperties(@DefaultValue("60") int viewWindowSeconds) {
    /** 拒绝无效的浏览合并窗口 */
    public SyncOutboxProperties {
        if (viewWindowSeconds <= 0) {
            throw new IllegalArgumentException(Messages.SYNC_OUTBOX_PERIOD_INVALID);
        }
    }
}
