package com.hcsy.spring.bootstrap;

import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.utils.SimpleLogger;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 数据库初始化器，应用就绪后按依赖顺序执行缺失业务表的建表脚本
 */
@Component
@RequiredArgsConstructor
public class DatabaseInitializer {

    private final DatabaseClient databaseClient;
    private final SimpleLogger logger;

    /**
     * 应用就绪后触发缺失业务表的异步初始化
     */
    @EventListener(ApplicationReadyEvent.class)
    public void initialize() {
        initializeDatabase()
            .subscribe(
                ignored -> {
                },
                error -> logger.error(Messages.CREATE_TABLE, error),
                () -> logger.info(Messages.INIT_DATABASE_SUCCESS));
    }

    /**
     * 编排缺失业务表的建表顺序，包私有以便单元测试直接订阅验证顺序与异常传播
     */
    Mono<Void> initializeDatabase() {
        Mono<Void> baseTables = Mono.when(
            execute(Scripts.CREATE_CATEGORY_TABLE),
            execute(Scripts.CREATE_USER_TABLE),
            execute(Scripts.CREATE_ARTICLES_TABLE),
            execute(Scripts.CREATE_COMMENTS_TABLE),
            execute(Scripts.CREATE_LIKES_TABLE),
            execute(Scripts.CREATE_COLLECTS_TABLE),
            execute(Scripts.CREATE_FOCUS_TABLE),
            execute(Scripts.CREATE_SYNC_EVENT_OUTBOX_TABLE),
            execute(Scripts.CREATE_NOTIFICATION_OUTBOX_TABLE));

        return baseTables
            .then(execute(Scripts.CREATE_AUTHORIZATION_TABLE))
            .then(execute(Scripts.CREATE_SUBCATEGORY_TABLE))
            .then(execute(Scripts.CREATE_CATEGORY_REFERENCE_TABLE));
    }

    /**
     * 执行单条建表 SQL
     */
    private Mono<Void> execute(String sql) {
        return databaseClient.sql(sql)
            .fetch()
            .rowsUpdated()
            .then();
    }
}
