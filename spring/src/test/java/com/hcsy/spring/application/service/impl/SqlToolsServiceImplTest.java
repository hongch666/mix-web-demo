package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.when;

import java.util.HashMap;
import java.util.Map;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.r2dbc.core.FetchSpec;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.SqlTools;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.SimpleLogger;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class SqlToolsServiceImplTest {

    @Mock
    private DatabaseClient databaseClient;
    @Mock
    private DatabaseClient.GenericExecuteSpec executeSpec;
    @Mock
    private FetchSpec<Map<String, Object>> fetchSpec;
    @Mock
    private SimpleLogger logger;

    private SqlToolsServiceImpl sqlToolsService;

    @BeforeEach
    void setUp() {
        sqlToolsService = new SqlToolsServiceImpl(databaseClient, logger);
    }

    @Test
    @DisplayName("空查询语句被拒绝")
    void rejectsBlankQuery() {
        StepVerifier.create(sqlToolsService.executeQuery("   ", null))
            .expectErrorMatches(error -> error instanceof BusinessException businessException
                && Messages.SQL_PROXY_FORBIDDEN_STATEMENT.equals(businessException.getErrorMessage()))
            .verify();
    }

    @Test
    @DisplayName("多条语句被拒绝")
    void rejectsMultipleStatements() {
        StepVerifier.create(sqlToolsService.executeQuery("SELECT id FROM comments LIMIT 1; DROP TABLE user", null))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST,
                Messages.SQL_PROXY_MULTIPLE_STATEMENTS))
            .verify();
    }

    @Test
    @DisplayName("非只读前缀的语句被拒绝")
    void rejectsNonReadonlyStatement() {
        StepVerifier.create(sqlToolsService.executeQuery("DELETE FROM comments LIMIT 1", null))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST,
                Messages.SQL_PROXY_FORBIDDEN_STATEMENT))
            .verify();
    }

    @Test
    @DisplayName("查询非白名单表被拒绝")
    void rejectsTableOutsideWhitelist() {
        String expectedMessage = String.format(Messages.SQL_PROXY_TABLE_NOT_IN_WHITELIST, "secret_table");

        StepVerifier.create(sqlToolsService.executeQuery("SELECT id FROM secret_table LIMIT 5", null))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST, expectedMessage))
            .verify();
    }

    @Test
    @DisplayName("白名单已开放文章表并校验查询")
    void acceptsArticlesTable() {
        String sql = "SELECT id FROM articles LIMIT 5";
        when(databaseClient.sql(sql)).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.all()).thenReturn(Flux.just(Map.of("id", 108L)));

        StepVerifier.create(sqlToolsService.executeQuery(sql, null))
            .assertNext(result -> {
                assertThat(result.getColumns()).containsExactly("id");
                assertThat(result.getRowCount()).isEqualTo(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("白名单包含全部新增表")
    void whitelistContainsAllServiceTables() {
        assertThat(SqlTools.TABLE_WHITELIST)
            .contains("articles", "authorization", "notification_outbox", "sync_event_outbox");
    }

    @Test
    @DisplayName("缺少 LIMIT 的查询被拒绝")
    void rejectsQueryWithoutLimit() {
        StepVerifier.create(sqlToolsService.executeQuery("SELECT id FROM comments", null))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST,
                Messages.SQL_PROXY_LIMIT_REQUIRED))
            .verify();
    }

    @Test
    @DisplayName("LIMIT 超过上限的查询被拒绝")
    void rejectsQueryBeyondMaxLimit() {
        StepVerifier.create(sqlToolsService.executeQuery("SELECT id FROM comments LIMIT 101", null))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST,
                Messages.SQL_PROXY_LIMIT_EXCEEDED))
            .verify();
    }

    @Test
    @DisplayName("通过校验的查询按列顺序返回行数据")
    void executesValidQueryAndMapsRows() {
        String sql = "SELECT id FROM comments WHERE user_id = :uid LIMIT 10";
        when(databaseClient.sql(sql)).thenReturn(executeSpec);
        when(executeSpec.bind("uid", 7)).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.all()).thenReturn(Flux.just(Map.of("id", 7L)));

        StepVerifier.create(sqlToolsService.executeQuery(sql, Map.of("uid", 7)))
            .assertNext(result -> {
                assertThat(result.getColumns()).containsExactly("id");
                assertThat(result.getRows()).hasSize(1);
                assertThat(result.getRows().get(0)).containsExactly(7L);
                assertThat(result.getRowCount()).isEqualTo(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("查询无结果时返回空结果集")
    void executesValidQueryWithoutRows() {
        String sql = "SELECT id FROM comments LIMIT 10";
        when(databaseClient.sql(sql)).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.all()).thenReturn(Flux.empty());

        StepVerifier.create(sqlToolsService.executeQuery(sql, null))
            .assertNext(result -> {
                assertThat(result.getColumns()).isEmpty();
                assertThat(result.getRows()).isEmpty();
                assertThat(result.getRowCount()).isZero();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("仅带尾部单分号的查询被视为单条语句执行")
    void acceptsTrailingSemicolon() {
        when(databaseClient.sql("SELECT id FROM comments LIMIT 10")).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.all()).thenReturn(Flux.just(Map.of("id", 1L)));

        StepVerifier.create(sqlToolsService.executeQuery("SELECT id FROM comments LIMIT 10; ", null))
            .assertNext(result -> assertThat(result.getRowCount()).isEqualTo(1))
            .verifyComplete();
    }

    @Test
    @DisplayName("查询表结构时非白名单表被拒绝")
    void rejectsTableSchemaOutsideWhitelist() {
        assertThatThrownBy(() -> sqlToolsService.getTables("secret_table"))
            .isInstanceOf(BusinessException.class)
            .hasMessage(String.format(Messages.SQL_PROXY_TABLE_NOT_IN_WHITELIST, "secret_table"));
    }

    @Test
    @DisplayName("单表查询同时返回行数与列信息且空值归一为空字符串")
    void returnsSingleTableSchemaWithRowCountAndColumns() {
        when(databaseClient.sql(SqlTools.countRowsSql("comments"))).thenReturn(executeSpec);
        when(databaseClient.sql(SqlTools.describeTableSql("comments"))).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.one()).thenReturn(Mono.just(Map.of("cnt", 3)));
        Map<String, Object> idColumn = new HashMap<>();
        idColumn.put("Field", "id");
        idColumn.put("Type", "bigint");
        idColumn.put("Key", "PRI");
        idColumn.put("Comment", "主键");
        Map<String, Object> contentColumn = new HashMap<>();
        contentColumn.put("Field", "content");
        contentColumn.put("Type", "text");
        contentColumn.put("Key", null);
        contentColumn.put("Comment", null);
        when(fetchSpec.all()).thenReturn(Flux.just(idColumn, contentColumn));

        StepVerifier.create(sqlToolsService.getTables(" comments "))
            .assertNext(tables -> {
                assertThat(tables).hasSize(1);
                assertThat(tables.get(0).getTable()).isEqualTo("comments");
                assertThat(tables.get(0).getRowCount()).isEqualTo(3);
                assertThat(tables.get(0).getColumns()).hasSize(2);
                assertThat(tables.get(0).getColumns().get(0).getName()).isEqualTo("id");
                assertThat(tables.get(0).getColumns().get(0).getKey()).isEqualTo("PRI");
                assertThat(tables.get(0).getColumns().get(1).getKey()).isEmpty();
                assertThat(tables.get(0).getColumns().get(1).getComment()).isEmpty();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("全表查询每张表都返回行数与列信息")
    void returnsAllTableSchemasWithRowCountAndColumns() {
        when(databaseClient.sql(anyString())).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.one()).thenReturn(Mono.just(Map.of("cnt", 5)));
        when(fetchSpec.all())
            .thenReturn(Flux.just(Map.of("Field", "id", "Type", "bigint", "Key", "PRI", "Comment", "")));

        StepVerifier.create(sqlToolsService.getTables(null))
            .assertNext(tables -> {
                assertThat(tables).hasSize(SqlTools.TABLE_WHITELIST.size());
                assertThat(tables).allSatisfy(table -> {
                    assertThat(table.getRowCount()).isEqualTo(5);
                    assertThat(table.getColumns()).hasSize(1);
                    assertThat(table.getColumns().get(0).getName()).isEqualTo("id");
                });
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("全表查询单表统计或列查询失败时降级为 -1 与空列表")
    void degradesFailedTableSchemaInAllTables() {
        when(databaseClient.sql(anyString())).thenReturn(executeSpec);
        when(executeSpec.fetch()).thenReturn(fetchSpec);
        when(fetchSpec.one()).thenReturn(Mono.error(new RuntimeException("db down")));
        when(fetchSpec.all()).thenReturn(Flux.error(new RuntimeException("db down")));

        StepVerifier.create(sqlToolsService.getTables(""))
            .assertNext(tables -> {
                assertThat(tables).hasSize(SqlTools.TABLE_WHITELIST.size());
                assertThat(tables).allSatisfy(table -> {
                    assertThat(table.getRowCount()).isEqualTo(-1);
                    assertThat(table.getColumns()).isEmpty();
                });
            })
            .verifyComplete();
    }

    private boolean isBusinessError(Throwable error, int expectedStatus, String expectedMessage) {
        return error instanceof BusinessException businessException
            && businessException.getHttpStatus() == expectedStatus
            && expectedMessage.equals(businessException.getErrorMessage());
    }
}
