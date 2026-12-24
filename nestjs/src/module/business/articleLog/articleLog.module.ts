import { Module } from "@nestjs/common";
import { MongooseModule } from "@nestjs/mongoose";
import { ClientModule } from "src/module/common/client";
import { GrpcModule } from "src/module/common/grpc";
import { NacosModule } from "src/module/common/nacos";
import { LogDeletionModule } from "src/module/system/logDeletion";
import { LogConsumerService } from "./articleLog.consume.service";
import { ArticleLogController } from "./articleLog.controller";
import { ArticleLogGrpcRegistrar } from "./articleLog.grpc";
import { ArticleLogService } from "./articleLog.service";
import { ArticleLog, ArticleLogSchema } from "./schema/articleLog.schema";

/**
 * 文章日志模块，注册日志控制器、消息消费者与查询服务并导出服务
 */
@Module({
  imports: [
    MongooseModule.forFeature([
      { name: ArticleLog.name, schema: ArticleLogSchema },
    ]),
    ClientModule,
    LogDeletionModule,
    NacosModule,
    GrpcModule,
  ],
  providers: [ArticleLogService, LogConsumerService, ArticleLogGrpcRegistrar],
  controllers: [ArticleLogController],
  exports: [ArticleLogService],
})
export class ArticleLogModule {}
