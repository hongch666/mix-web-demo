import {
  Body,
  Controller,
  Get,
  HttpCode as HttpCodeDecorator,
  Post,
  Query,
} from "@nestjs/common";
import { ApiOperation, ApiQuery, ApiTags } from "@nestjs/swagger";
import { HttpCode } from "src/common/constants";
import {
  ApiResponse,
  ApiResponseModel,
  SwaggerSqlQueryData,
  SwaggerSqlTablesData,
  success,
} from "src/common/utils";
import { ApiLog, RequireInternalToken } from "src/framework/decorators";
import { SqlQueryDto } from "./dto/sqlQuery.dto";
import { TableInfo } from "./sqlTools.interface";
import { SqlToolsService } from "./sqlTools.service";

/**
 * SQL 工具接口，提供白名单表结构查询与只读参数化 SQL 执行，供内部服务远程调用
 */
@ApiTags("SQL工具")
@Controller("sql-tools")
export class SqlToolsController {
  constructor(private readonly sqlToolsService: SqlToolsService) {}

  /**
   * 查询白名单内 MySQL 表结构信息，每项统一包含表名、行数与列信息
   */
  @Get("internal/tables")
  @ApiOperation({
    summary: "获取表结构信息",
    description:
      "获取白名单内 MySQL 表结构列表，每项包含 table（表名）、row_count（表行数，无法统计时为 -1）与 columns（列信息，每项包含 name、type、key、comment）；不传 table 返回所有白名单表，传 table 返回单表结构",
  })
  @ApiQuery({
    name: "table",
    required: false,
    description: "表名，为空则返回所有白名单表",
  })
  @RequireInternalToken()
  @ApiLog({ message: "获取SQL工具表结构信息", skipMq: true })
  @ApiResponseModel({ data: SwaggerSqlTablesData })
  async getTables(
    @Query("table") table?: string,
  ): Promise<ApiResponse<TableInfo[]>> {
    const data = await this.sqlToolsService.getTables(table);
    return success(data);
  }

  /**
   * 在白名单表范围内执行参数化只读 SQL 查询并返回列、行与行数
   */
  @Post("internal/query")
  @HttpCodeDecorator(HttpCode.OK)
  @ApiOperation({
    summary: "执行只读参数化SQL",
    description:
      "在白名单表范围内执行只读参数化 SQL 查询，返回 data 包含 columns（列名）、rows（按列顺序排列的行值）与 row_count（返回行数）；query 使用 :param 占位并必须包含 LIMIT（上限 100），params 值可为字符串、数字、布尔或 null",
  })
  @RequireInternalToken()
  @ApiLog({ message: "执行SQL工具只读查询", skipMq: true })
  @ApiResponseModel({ data: SwaggerSqlQueryData })
  async executeQuery(@Body() dto: SqlQueryDto) {
    const data = await this.sqlToolsService.executeQuery(
      dto.query,
      dto.params ?? {},
    );
    return success(data);
  }
}
