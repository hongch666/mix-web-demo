import {
  Controller,
  HttpCode as HttpCodeDecorator,
  Post,
} from "@nestjs/common";
import {
  ApiOperation,
  ApiResponse as ApiErrorResponse,
  ApiTags,
} from "@nestjs/swagger";
import { HttpCode } from "src/common/constants";
import {
  ApiResponse,
  ApiResponseModel,
  SwaggerNullData,
  success,
} from "src/common/utils";
import { ApiLog, RequireAdmin } from "src/framework/decorators";
import { TaskService } from "./task.service";

/**
 * 定时任务模块控制器，提供仅管理员手动触发定时任务的外部接口
 */
@Controller("task")
@ApiTags("定时任务模块")
export class TaskController {
  constructor(private readonly taskService: TaskService) {}

  /**
   * 管理员手动触发清理超过3个月的 API 日志任务，后台异步执行并立即返回
   */
  @Post("apilog")
  @HttpCodeDecorator(HttpCode.OK)
  @ApiOperation({
    summary: "手动执行清理API日志任务",
    description: "管理员手动触发清理超过3个月的API日志任务",
  })
  @ApiErrorResponse({ status: 403, description: "非管理员无权触发定时任务" })
  @RequireAdmin()
  @ApiLog("手动执行清理API日志任务")
  @ApiResponseModel({ data: SwaggerNullData })
  async executeCleanupOldApiLogsTask(): Promise<ApiResponse<null>> {
    // 交给服务层在后台异步执行，不阻塞接口响应
    await this.taskService.triggerApiLogCleanup();
    return success(null);
  }

  /**
   * 管理员手动触发 OSS 对象清理任务，后台异步执行并立即返回
   */
  @Post("oss-cleanup")
  @HttpCodeDecorator(HttpCode.OK)
  @ApiOperation({
    summary: "手动执行 OSS 对象清理任务",
    description: "管理员手动触发无引用 OSS 对象清理任务",
  })
  @ApiErrorResponse({ status: 403, description: "非管理员无权触发定时任务" })
  @RequireAdmin()
  @ApiLog("手动执行 OSS 对象清理任务")
  @ApiResponseModel({ data: SwaggerNullData })
  async executeOssCleanupTask(): Promise<ApiResponse<null>> {
    await this.taskService.triggerOssCleanup();
    return success(null);
  }
}
