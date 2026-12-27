package com.hcsy.spring.application.service.impl;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.regex.Matcher;

import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.stereotype.Service;

import com.hcsy.spring.application.service.SqlToolsService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.SqlTools;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.vo.SqlColumnInfoVO;
import com.hcsy.spring.entity.vo.SqlQueryResultVO;
import com.hcsy.spring.entity.vo.SqlTableSchemaVO;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * SQL工具服务实现
 * 提供受限的只读参数化SQL查询能力，供FastAPI Agent远程调用
 */
@Service
@RequiredArgsConstructor
public class SqlToolsServiceImpl implements SqlToolsService {

    private final DatabaseClient databaseClient;
    private final SimpleLogger logger;

    /**
     * 实现查询白名单内表结构，指定表名时返回单表列信息，否则返回全表及行数
     */
    @Override
    public Mono<List<SqlTableSchemaVO>> getTables(String table) {
        if (table != null && !table.isBlank()) {
            return getSingleTableSchema(table.trim());
        }
        return getAllTableSchemas();
    }

    /**
     * 实现先校验SQL合法性再以参数化方式执行只读查询
     */
    @Override
    public Mono<SqlQueryResultVO> executeQuery(String query, Map<String, Object> params) {
        return Mono.just(query)
            .map(this::validateQuery)
            .flatMap(validatedQuery -> executeParameterizedQuery(validatedQuery, params));
    }

    /**
     * 校验SQL仅限只读前缀、单条语句、表白名单且必须带LIMIT
     */
    private String validateQuery(String query) {
        if (query == null || query.isBlank()) {
            throw new BusinessException(Messages.SQL_PROXY_FORBIDDEN_STATEMENT);
        }

        String normalized = query.trim().replaceAll(SqlTools.WHITESPACE_PATTERN.pattern(), " ");
        String upperNormalized = normalized.toUpperCase();

        // 1. 检查多条语句（先移除字符串字面量，避免字符串内的 ; 被误判）
        String withoutStringLiterals = SqlTools.STRING_LITERAL_PATTERN.matcher(normalized).replaceAll("");
        if (withoutStringLiterals.contains(";")) {
            String withoutTrailing = SqlTools.TRAILING_SEMICOLON_PATTERN.matcher(normalized).replaceAll("");
            String withoutTrailingLiterals = SqlTools.STRING_LITERAL_PATTERN.matcher(withoutTrailing).replaceAll("");
            if (withoutTrailingLiterals.contains(";")) {
                throw new BusinessException(HttpCode.BAD_REQUEST, Messages.SQL_PROXY_MULTIPLE_STATEMENTS);
            }
            normalized = withoutTrailing;
            upperNormalized = normalized.toUpperCase();
        }

        // 2. 检查语句类型
        boolean allowed = false;
        for (String prefix : SqlTools.ALLOWED_PREFIXES) {
            if (upperNormalized.startsWith(prefix)) {
                allowed = true;
                break;
            }
        }
        if (!allowed) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.SQL_PROXY_FORBIDDEN_STATEMENT);
        }

        // 3. 检查表名白名单
        Matcher tableMatcher = SqlTools.TABLE_NAME_PATTERN.matcher(normalized);
        while (tableMatcher.find()) {
            String tableName = tableMatcher.group(1).toLowerCase();
            if (!SqlTools.TABLE_WHITELIST.contains(tableName)) {
                throw new BusinessException(HttpCode.BAD_REQUEST,
                    String.format(Messages.SQL_PROXY_TABLE_NOT_IN_WHITELIST, tableName));
            }
        }

        // 4. 检查LIMIT
        Matcher limitMatcher = SqlTools.LIMIT_PATTERN.matcher(normalized);
        if (!limitMatcher.find()) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.SQL_PROXY_LIMIT_REQUIRED);
        }
        int limit = Integer.parseInt(limitMatcher.group(1));
        if (limit > SqlTools.MAX_LIMIT) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.SQL_PROXY_LIMIT_EXCEEDED);
        }

        // 5. 参数化占位符为可选：只读前缀 + 表白名单 + LIMIT 已充分防护，无参数查询同样合法
        return normalized;
    }

    /**
     * 绑定参数执行SQL并将结果转换为列名与行值结构
     */
    private Mono<SqlQueryResultVO> executeParameterizedQuery(String query, Map<String, Object> params) {
        DatabaseClient.GenericExecuteSpec spec = databaseClient.sql(query);
        if (params != null) {
            for (Map.Entry<String, Object> entry : params.entrySet()) {
                spec = spec.bind(entry.getKey(), entry.getValue());
            }
        }

        return spec.fetch().all()
            .collectList()
            .timeout(SqlTools.QUERY_TIMEOUT)
            .map(rows -> {
                if (rows.isEmpty()) {
                    return new SqlQueryResultVO(List.of(), List.of(), 0);
                }
                // 提取列名（第一行数据的key集合）
                List<String> columns = new ArrayList<>(rows.get(0).keySet());

                // 转换为值列表
                List<List<Object>> rowValues = new ArrayList<>();
                for (Map<String, Object> row : rows) {
                    List<Object> values = new ArrayList<>();
                    for (String col : columns) {
                        values.add(row.get(col));
                    }
                    rowValues.add(values);
                }
                return new SqlQueryResultVO(columns, rowValues, rows.size());
            })
            .onErrorMap(e -> {
                if (e instanceof BusinessException) {
                    return e;
                }
                logger.error(String.format(Messages.SQL_PROXY_QUERY_ERROR, e.getMessage()));
                return new BusinessException(
                    String.format(Messages.SQL_PROXY_QUERY_ERROR, e.getMessage()));
            });
    }

    /**
     * 查询白名单内所有表的行数与列信息，单表行数或列查询失败时降级为 -1 与空列表
     */
    private Mono<List<SqlTableSchemaVO>> getAllTableSchemas() {
        List<String> tableNames = new ArrayList<>(SqlTools.TABLE_WHITELIST);
        return Flux.fromIterable(tableNames)
            .flatMap(tableName -> Mono.zip(
                countTableRows(tableName),
                describeTableColumns(tableName).onErrorResume(e -> Mono.just(List.of())))
                .map(tuple -> new SqlTableSchemaVO(tableName, tuple.getT1(), tuple.getT2())))
            .collectList();
    }

    /**
     * 查询白名单内单表的行数与列信息，行数统计失败时降级为 -1，列查询失败抛出业务异常
     */
    private Mono<List<SqlTableSchemaVO>> getSingleTableSchema(String tableName) {
        if (!SqlTools.TABLE_WHITELIST.contains(tableName)) {
            throw new BusinessException(
                String.format(Messages.SQL_PROXY_TABLE_NOT_IN_WHITELIST, tableName));
        }

        return Mono.zip(countTableRows(tableName), describeTableColumns(tableName))
            .map(tuple -> List.of(new SqlTableSchemaVO(tableName, tuple.getT1(), tuple.getT2())))
            .onErrorMap(e -> e instanceof BusinessException
                ? e
                : new BusinessException(
                    String.format(Messages.SQL_PROXY_TABLE_SCHEMA_ERROR, e.getMessage())));
    }

    /**
     * 统计单张白名单表行数，失败时返回 -1
     */
    private Mono<Integer> countTableRows(String tableName) {
        return databaseClient.sql(SqlTools.countRowsSql(tableName))
            .fetch()
            .one()
            .map(row -> ((Number) row.get("cnt")).intValue())
            .onErrorResume(e -> Mono.just(-1));
    }

    /**
     * 查询单张白名单表的列信息，空值统一转为空字符串
     */
    private Mono<List<SqlColumnInfoVO>> describeTableColumns(String tableName) {
        return databaseClient.sql(SqlTools.describeTableSql(tableName))
            .fetch()
            .all()
            .map(col -> new SqlColumnInfoVO(
                Objects.toString(col.get("Field"), ""),
                Objects.toString(col.get("Type"), ""),
                Objects.toString(col.get("Key"), ""),
                Objects.toString(col.get("Comment"), "")))
            .collectList();
    }
}
