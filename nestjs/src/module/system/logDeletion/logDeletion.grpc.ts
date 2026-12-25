import { Injectable } from "@nestjs/common";
import { GrpcHandlerRegistry, toQueryString } from "src/module/common/grpc";
import { LogDeletionService } from "./logDeletion.service";

/**
 * 日志删除墓碑 gRPC 注册器，把墓碑游标同步 RPC 映射到现有删除日志服务
 */
@Injectable()
export class LogDeletionGrpcRegistrar {
  /**
   * 构造并注册删除墓碑游标同步 RPC 处理器
   */
  constructor(
    private readonly logDeletionService: LogDeletionService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register(
      "SyncLogDeletions",
      async (params) => {
        const cursorText = toQueryString(params.cursor);
        const cursor = cursorText === "" ? null : cursorText;
        return await this.logDeletionService.findByCursor(
          cursor,
          Number(params.limit) || 1000,
        );
      },
      undefined,
      "nestjs.log.LogInternalService",
    );
  }
}
