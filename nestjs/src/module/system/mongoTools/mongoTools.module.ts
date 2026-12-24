import { Module } from "@nestjs/common";
import { GrpcModule } from "src/module/common/grpc";
import { MongoToolsController } from "./mongoTools.controller";
import { MongoToolsGrpcRegistrar } from "./mongoTools.grpc";
import { MongoToolsService } from "./mongoTools.service";

/**
 * MongoDB 工具模块，注册并导出受限日志查询服务
 */
@Module({
  imports: [GrpcModule],
  providers: [MongoToolsService, MongoToolsGrpcRegistrar],
  controllers: [MongoToolsController],
  exports: [MongoToolsService],
})
export class MongoToolsModule {}
