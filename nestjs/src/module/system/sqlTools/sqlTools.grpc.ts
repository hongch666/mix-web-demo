import { Injectable, ValidationPipe } from "@nestjs/common";
import {
  createGrpcValidationPipe,
  GrpcHandlerRegistry,
  toQueryString,
} from "src/module/common/grpc";
import { SqlQueryDto } from "./dto/sqlQuery.dto";
import { SqlToolsService } from "./sqlTools.service";

/**
 * SQL 工具 gRPC 注册器，把表结构查询与只读 SQL 执行 RPC 映射到现有 SQL 工具服务
 */
@Injectable()
export class SqlToolsGrpcRegistrar {
  private readonly validationPipe: ValidationPipe = createGrpcValidationPipe();

  /**
   * 构造并注册 SQL 工具域的 2 个内部 RPC 处理器
   */
  constructor(
    private readonly sqlToolsService: SqlToolsService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register(
      "GetSqlTables",
      async (params) => {
        const table = toQueryString(params.table);
        return await this.sqlToolsService.getTables(
          table === "" ? undefined : table,
        );
      },
      undefined,
      "nestjs.tool.ToolInternalService",
    );
    registry.register(
      "ExecuteSqlQuery",
      async (_params, body) => {
        const dto = (await this.validationPipe.transform(body, {
          type: "body",
          metatype: SqlQueryDto,
          data: undefined,
        })) as SqlQueryDto;
        return await this.sqlToolsService.executeQuery(
          dto.query,
          dto.params ?? {},
        );
      },
      undefined,
      "nestjs.tool.ToolInternalService",
    );
  }
}
