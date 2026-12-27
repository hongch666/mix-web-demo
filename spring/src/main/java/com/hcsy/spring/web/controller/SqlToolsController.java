package com.hcsy.spring.web.controller;

import java.util.List;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.SqlToolsService;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.SqlQueryDTO;
import com.hcsy.spring.entity.vo.SqlQueryResultVO;
import com.hcsy.spring.entity.vo.SqlTableSchemaVO;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.security.annotation.RequireInternalToken;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * SQL工具接口（供FastAPI Agent远程调用）
 * 提供受限的只读参数化SQL查询能力，表名白名单控制
 */
@RestController
@RequestMapping("/sql-tools")
@RequiredArgsConstructor
@Tag(name = "SQL工具", description = "供FastAPI Agent远程调用的SQL工具接口")
public class SqlToolsController {

    private final SqlToolsService sqlToolsService;

    /** 内部接口，返回白名单内 MySQL 表结构信息，每项统一包含表名、行数与列信息 */
    @GetMapping("/internal/tables")
    @Operation(
        summary = "获取表结构信息（内部）",
        description = "获取白名单内 MySQL 表结构列表，每项包含 table（表名）、row_count（表行数，无法统计时为 -1）"
            + "与 columns（列信息，每项包含 name、type、key、comment）；不传 table 返回所有白名单表，传 table 返回单表结构")
    @RequireInternalToken
    @ApiLog(value = "内部获取表结构信息", skipMq = true)
    public Mono<Result<List<SqlTableSchemaVO>>> getTables(
        @RequestParam(required = false) String table) {
        return sqlToolsService.getTables(table).map(Result::success);
    }

    /** 内部接口，执行只读参数化 SQL 查询，统一返回列名、行与行数 */
    @PostMapping("/internal/query")
    @Operation(
        summary = "执行只读SQL查询（内部）",
        description = "执行白名单内只读参数化 SQL 查询，返回 data 包含 columns（列名）、rows（按列顺序排列的行值）"
            + "与 row_count（返回行数）；query 使用 :param 占位并必须包含 LIMIT（上限 100），params 值可为字符串、数字、布尔或 null")
    @RequireInternalToken
    @ApiLog(value = "内部执行SQL查询", skipMq = true)
    public Mono<Result<SqlQueryResultVO>> executeQuery(
        @Valid @RequestBody SqlQueryDTO dto) {
        return sqlToolsService.executeQuery(dto.getQuery(), dto.getParams())
            .map(Result::success);
    }
}
