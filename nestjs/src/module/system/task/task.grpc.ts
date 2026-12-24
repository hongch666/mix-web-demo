import { Injectable } from "@nestjs/common";
import { GrpcHandlerRegistry } from "src/module/common/grpc";
import { TaskService } from "./task.service";

/**
 * 定时任务 gRPC 注册器，把手动触发清理任务 RPC 映射到现有任务服务并立即返回 null
 */
@Injectable()
export class TaskGrpcRegistrar {
  /**
   * 构造并注册 2 个手动触发清理任务的 RPC 处理器
   */
  constructor(
    private readonly taskService: TaskService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register("TriggerApiLogCleanup", async () => {
      await this.taskService.triggerApiLogCleanup();
      return null;
    });
    registry.register("TriggerOssCleanup", async () => {
      await this.taskService.triggerOssCleanup();
      return null;
    });
  }
}
