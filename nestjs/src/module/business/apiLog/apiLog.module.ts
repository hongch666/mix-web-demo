import { Module } from "@nestjs/common";
import { MongooseModule } from "@nestjs/mongoose";
import { GrpcModule } from "src/module/common/grpc";
import { NacosModule } from "src/module/common/nacos";
import { LogDeletionModule } from "src/module/system/logDeletion";
import { ApiLogConsumerService } from "./apiLog.consume.service";
import { ApiLogController } from "./apiLog.controller";
import { ApiLogGrpcRegistrar } from "./apiLog.grpc";
import { ApiLogService } from "./apiLog.service";
import { ApiLog, ApiLogSchema } from "./schema/apiLog.schema";

/**
 * API 日志模块，注册日志控制器、消息消费者与查询服务并导出服务
 */
@Module({
  imports: [
    MongooseModule.forFeature([{ name: ApiLog.name, schema: ApiLogSchema }]),
    LogDeletionModule,
    NacosModule,
    GrpcModule,
  ],
  providers: [ApiLogService, ApiLogConsumerService, ApiLogGrpcRegistrar],
  controllers: [ApiLogController],
  exports: [ApiLogService],
})
export class ApiLogModule {}
