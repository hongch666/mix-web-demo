package com.hcsy.spring.bootstrap;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.r2dbc.core.FetchSpec;

import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.utils.SimpleLogger;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

/**
 * DatabaseInitializer 单元测试
 * Mock DatabaseClient 验证建表编排顺序与异常传播
 * 不连接真实数据库
 */
@ExtendWith(MockitoExtension.class)
class DatabaseInitializerTest {

    private static final String[] ALL_CREATE_SCRIPTS = {
        Scripts.CREATE_CATEGORY_TABLE,
        Scripts.CREATE_USER_TABLE,
        Scripts.CREATE_AUTHORIZATION_TABLE,
        Scripts.CREATE_ARTICLES_TABLE,
        Scripts.CREATE_COMMENTS_TABLE,
        Scripts.CREATE_LIKES_TABLE,
        Scripts.CREATE_COLLECTS_TABLE,
        Scripts.CREATE_FOCUS_TABLE,
        Scripts.CREATE_SYNC_EVENT_OUTBOX_TABLE,
        Scripts.CREATE_NOTIFICATION_OUTBOX_TABLE,
        Scripts.CREATE_SUBCATEGORY_TABLE,
        Scripts.CREATE_CATEGORY_REFERENCE_TABLE
    };

    private static final String[] BASE_TABLE_SCRIPTS = {
        Scripts.CREATE_CATEGORY_TABLE,
        Scripts.CREATE_USER_TABLE,
        Scripts.CREATE_AUTHORIZATION_TABLE,
        Scripts.CREATE_ARTICLES_TABLE,
        Scripts.CREATE_COMMENTS_TABLE,
        Scripts.CREATE_LIKES_TABLE,
        Scripts.CREATE_COLLECTS_TABLE,
        Scripts.CREATE_FOCUS_TABLE,
        Scripts.CREATE_SYNC_EVENT_OUTBOX_TABLE,
        Scripts.CREATE_NOTIFICATION_OUTBOX_TABLE
    };

    private DatabaseClient databaseClient;
    private SimpleLogger logger;
    private DatabaseInitializer initializer;

    private final List<String> executedSql = new ArrayList<>();
    private final Map<String, Mono<Long>> sqlResults = new HashMap<>();

    @BeforeEach
    void setUp() {
        databaseClient = mock(DatabaseClient.class);
        logger = mock(SimpleLogger.class);
        initializer = new DatabaseInitializer(databaseClient, logger);
        when(databaseClient.sql(anyString())).thenAnswer(invocation -> createSpec(invocation.getArgument(0)));
    }

    @Test
    @DisplayName("按基础表 → 授权表 → 子分类表 → 分类引用表顺序编排，仅执行 12 条建表语句")
    void should_execute_only_create_statements_in_declared_order() {
        StepVerifier.create(initializer.initializeDatabase()).verifyComplete();

        assertThat(executedSql).hasSize(12).containsExactlyInAnyOrder(ALL_CREATE_SCRIPTS);
        int subCategoryIndex = executedSql.indexOf(Scripts.CREATE_SUBCATEGORY_TABLE);
        for (String script : BASE_TABLE_SCRIPTS) {
            assertThat(executedSql.indexOf(script)).isLessThan(subCategoryIndex);
        }
        assertThat(executedSql.indexOf(Scripts.CREATE_AUTHORIZATION_TABLE))
            .isGreaterThan(executedSql.indexOf(Scripts.CREATE_USER_TABLE));
        assertThat(executedSql.indexOf(Scripts.CREATE_CATEGORY_REFERENCE_TABLE))
            .isGreaterThan(subCategoryIndex);
    }

    @Test
    @DisplayName("基础表创建失败时中断编排，后续建表语句不执行")
    void should_abort_remaining_statements_when_base_table_creation_fails() {
        sqlResults.put(Scripts.CREATE_ARTICLES_TABLE, Mono.error(new RuntimeException("create failed")));

        StepVerifier.create(initializer.initializeDatabase()).verifyError();

        assertThat(executedSql).doesNotContain(Scripts.CREATE_AUTHORIZATION_TABLE);
        assertThat(executedSql).doesNotContain(Scripts.CREATE_SUBCATEGORY_TABLE);
        assertThat(executedSql).doesNotContain(Scripts.CREATE_CATEGORY_REFERENCE_TABLE);
    }

    private DatabaseClient.GenericExecuteSpec createSpec(String sql) {
        DatabaseClient.GenericExecuteSpec spec = mock(DatabaseClient.GenericExecuteSpec.class);
        FetchSpec<Map<String, Object>> fetch = mock(FetchSpec.class);
        when(spec.fetch()).thenReturn(fetch);
        when(fetch.rowsUpdated()).thenReturn(Mono.defer(() -> {
            executedSql.add(sql);
            return sqlResults.getOrDefault(sql, Mono.just(1L));
        }));
        return spec;
    }
}
