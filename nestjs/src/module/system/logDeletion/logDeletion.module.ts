import { Module } from "@nestjs/common";
import { MongooseModule } from "@nestjs/mongoose";
import { GrpcModule } from "src/module/common/grpc";
import { LogDeletionController } from "./logDeletion.controller";
import { LogDeletionGrpcRegistrar } from "./logDeletion.grpc";
import { LogDeletionService } from "./logDeletion.service";
import { LogDeletion, LogDeletionSchema } from "./schema/logDeletion.schema";

/**
 * 日志删除墓碑模块，注册墓碑集合、同步控制器与记录服务并导出服务
 */
@Module({
  imports: [
    MongooseModule.forFeature([
      { name: LogDeletion.name, schema: LogDeletionSchema },
    ]),
    GrpcModule,
  ],
  providers: [LogDeletionService, LogDeletionGrpcRegistrar],
  controllers: [LogDeletionController],
  exports: [LogDeletionService],
})
export class LogDeletionModule {}
