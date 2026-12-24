import { Module } from "@nestjs/common";
import { ConfigModule } from "@nestjs/config";
import { TypeOrmModule } from "@nestjs/typeorm";
import { RedisModule } from "src/module/common/redis";
import { GrpcModule } from "src/module/common/grpc";
import { ApiLogModule } from "src/module/business/apiLog";
import { OssObjectModule } from "src/module/system/ossObject";
import { Task } from "./entities/task.entity";
import { TaskConsumerService } from "./task.consume.service";
import { TaskController } from "./task.controller";
import { TaskGrpcRegistrar } from "./task.grpc";
import { TaskService } from "./task.service";

/**
 * 定时任务模块，注册任务控制器、任务执行服务与任务执行记录消费者，聚合 API 日志与 OSS 对象清理能力并依赖 Redis 分布式锁
 */
@Module({
  imports: [
    ApiLogModule,
    RedisModule,
    OssObjectModule,
    ConfigModule,
    GrpcModule,
    TypeOrmModule.forFeature([Task]),
  ],
  controllers: [TaskController],
  providers: [TaskService, TaskConsumerService, TaskGrpcRegistrar],
  exports: [TaskService],
})
export class TaskModule {}
