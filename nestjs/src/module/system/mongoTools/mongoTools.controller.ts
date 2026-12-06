import {
  Body,
  Controller,
  Get,
  HttpCode as HttpCodeDecorator,
  Post,
} from "@nestjs/common";
import { ApiOperation, ApiTags } from "@nestjs/swagger";
import { HttpCode } from "src/common/constants";
import {
  ApiResponse,
  ApiResponseModel,
  SwaggerMongoAggregateData,
  SwaggerMongoCollectionsData,
  SwaggerMongoQueryData,
  success,
} from "src/common/utils";
import { ApiLog, RequireInternalToken } from "src/framework/decorators";
import { AggregateMongoDto, QueryMongoDto } from "./dto/mongoTools.dto";
import { MongoToolsService } from "./mongoTools.service";

/**
 * MongoDB 日志查询工具接口，提供集合列表、只读查询与受限聚合，供 FastAPI 内部远程调用
 */
@Controller("mongo-tools")
@ApiTags("MongoDB工具模块")
export class MongoToolsController {
  constructor(private readonly mongoToolsService: MongoToolsService) {}

  /**
   * 列出白名单内日志集合及其文档数与示例字段
   */
  @Get("internal/collections")
  @ApiOperation({
    summary: "列出日志集合",
    description: "列出白名单内日志集合及其基本信息，供 FastAPI 内部远程调用",
  })
  @ApiLog({ message: "列出日志集合", skipMq: true })
  @RequireInternalToken()
  @ApiResponseModel({ data: SwaggerMongoCollectionsData })
  async listCollections(): Promise<ApiResponse<unknown>> {
    const data: unknown = await this.mongoToolsService.listCollections();
    return success(data);
  }

  /**
   * 对白名单内的日志集合执行只读 find 查询
   */
  @Post("internal/query")
  @HttpCodeDecorator(HttpCode.OK)
  @ApiOperation({
    summary: "查询日志文档",
    description: "对白名单内的日志集合执行只读查询，供 FastAPI 内部远程调用",
  })
  @ApiLog({ message: "查询日志文档", skipMq: true })
  @RequireInternalToken()
  @ApiResponseModel({ data: SwaggerMongoQueryData })
  async query(@Body() dto: QueryMongoDto): Promise<ApiResponse<unknown>> {
    const data: unknown = await this.mongoToolsService.query(
      dto.collectionName,
      dto.filter ?? {},
      dto.limit ?? 10,
    );
    return success(data);
  }

  /**
   * 对白名单内的日志集合执行受限只读聚合管道
   */
  @Post("internal/aggregate")
  @HttpCodeDecorator(HttpCode.OK)
  @ApiOperation({
    summary: "聚合查询日志文档",
    description:
      "对白名单内的日志集合执行受限只读聚合管道，供 FastAPI 内部远程调用",
  })
  @ApiLog({ message: "聚合查询日志文档", skipMq: true })
  @RequireInternalToken()
  @ApiResponseModel({ data: SwaggerMongoAggregateData })
  async aggregate(
    @Body() dto: AggregateMongoDto,
  ): Promise<ApiResponse<unknown>> {
    const data: unknown = await this.mongoToolsService.aggregate(
      dto.collectionName,
      dto.pipeline,
      dto.limit ?? 20,
    );
    return success(data);
  }
}
