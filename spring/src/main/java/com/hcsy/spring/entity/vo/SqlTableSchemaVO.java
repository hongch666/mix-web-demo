package com.hcsy.spring.entity.vo;

import java.util.List;

import io.swagger.v3.oas.annotations.media.Schema;
import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

/**
 * 数据库表结构视图对象
 * 用于 SQL 代理工具返回白名单表信息，统一包含表名、行数与列信息
 */
@Data
@AllArgsConstructor
@NoArgsConstructor
@Schema(description = "数据库表结构，包含表名、行数与列信息")
public class SqlTableSchemaVO {

    @Schema(description = "表名", requiredMode = Schema.RequiredMode.REQUIRED)
    private String table;

    @Schema(description = "表行数，无法统计时为 -1", requiredMode = Schema.RequiredMode.REQUIRED)
    private Integer rowCount;

    @Schema(
        description = "列信息，按表列顺序排列；不传表名查询全部表时也会返回",
        requiredMode = Schema.RequiredMode.REQUIRED)
    private List<SqlColumnInfoVO> columns;
}
