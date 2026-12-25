import { Injectable, ValidationPipe } from "@nestjs/common";
import {
  createGrpcValidationPipe,
  GrpcHandlerRegistry,
} from "src/module/common/grpc";
import { AggregateMongoDto, QueryMongoDto } from "./dto/mongoTools.dto";
import { MongoToolsService } from "./mongoTools.service";

/**
 * MongoDB 工具 gRPC 注册器，把日志集合查询与聚合 RPC 映射到现有 MongoDB 工具服务
 */
@Injectable()
export class MongoToolsGrpcRegistrar {
  private readonly validationPipe: ValidationPipe = createGrpcValidationPipe();

  /**
   * 构造并注册 MongoDB 工具域的 3 个内部 RPC 处理器
   */
  constructor(
    private readonly mongoToolsService: MongoToolsService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register(
      "ListMongodbCollections",
      async () => this.mongoToolsService.listCollections(),
      undefined,
      "nestjs.tool.ToolInternalService",
    );
    registry.register(
      "QueryMongodb",
      async (_params, body) => {
        const dto = (await this.validationPipe.transform(body, {
          type: "body",
          metatype: QueryMongoDto,
          data: undefined,
        })) as QueryMongoDto;
        return await this.mongoToolsService.query(
          dto.collectionName,
          dto.filter ?? {},
          dto.limit ?? 10,
        );
      },
      undefined,
      "nestjs.tool.ToolInternalService",
    );
    registry.register(
      "AggregateMongodb",
      async (_params, body) => {
        const dto = (await this.validationPipe.transform(body, {
          type: "body",
          metatype: AggregateMongoDto,
          data: undefined,
        })) as AggregateMongoDto;
        return await this.mongoToolsService.aggregate(
          dto.collectionName,
          dto.pipeline,
          dto.limit ?? 20,
        );
      },
      undefined,
      "nestjs.tool.ToolInternalService",
    );
  }
}
