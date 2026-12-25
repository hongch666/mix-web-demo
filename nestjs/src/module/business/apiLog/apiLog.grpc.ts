import { Injectable } from "@nestjs/common";
import { GrpcHandlerRegistry, toQueryString } from "src/module/common/grpc";
import { ApiLogService } from "./apiLog.service";

/**
 * API 日志 gRPC 注册器，把 LogInternalService 中 API 日志相关 RPC 映射到现有日志服务
 */
@Injectable()
export class ApiLogGrpcRegistrar {
  /**
   * 构造并注册 API 日志域的 3 个内部 RPC 处理器
   */
  constructor(
    private readonly apiLogService: ApiLogService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register(
      "SyncApiLogs",
      async (params) => {
        const cursorText = toQueryString(params.cursor);
        const cursor = cursorText === "" ? null : cursorText;
        return await this.apiLogService.findByCursor(
          cursor,
          Number(params.limit) || 1000,
        );
      },
      undefined,
      "nestjs.log.LogInternalService",
    );
    registry.register(
      "GetApiAverageSpeed",
      async () => this.apiLogService.getApiAverageResponseTime(),
      undefined,
      "nestjs.log.LogInternalService",
    );
    registry.register(
      "GetCalledCount",
      async () => this.apiLogService.getCalledCount(),
      undefined,
      "nestjs.log.LogInternalService",
    );
  }
}
