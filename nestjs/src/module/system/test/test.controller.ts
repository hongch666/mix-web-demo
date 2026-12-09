import { Controller, Get } from "@nestjs/common";
import { ApiOperation, ApiTags } from "@nestjs/swagger";
import {
  ApiResponse,
  ApiResponseModel,
  SwaggerRedisDiagnosticData,
  SwaggerStringData,
} from "src/common/utils";
import { ApiLog } from "src/framework/decorators";
import type { RedisDiagnostic } from "./test.service";
import { TestService } from "./test.service";

/**
 * 测试接口，用于验证 NestJS 服务可用性
 */
@Controller("test")
@ApiTags("测试模块")
export class TestController {
  constructor(private readonly testService: TestService) {}

  /**
   * 返回 NestJS 服务的欢迎信息
   */
  @Get("nestjs")
  @ApiOperation({
    summary: "测试NestJS服务",
    description: "输出欢迎信息",
  })
  @ApiLog({ message: "测试NestJS服务", skipMq: true })
  @ApiResponseModel({ data: SwaggerStringData })
  async getNestjs(): Promise<ApiResponse<string>> {
    return this.testService.getWelcomeMessage();
  }

  /**
   * 依次执行 Redis 连接状态、PING、基础 EVAL 与微信扫码脚本自检
   */
  @Get("redis")
  @ApiOperation({
    summary: "Redis 连通性自检",
    description:
      "无需登录令牌，返回客户端状态与各项命令结果，命令失败时原样返回 Redis 的错误信息，用于定位扫码登录等依赖 Redis 的故障",
  })
  @ApiLog({ message: "Redis 连通性自检", skipMq: true })
  @ApiResponseModel({ data: SwaggerRedisDiagnosticData })
  async diagnoseRedis(): Promise<ApiResponse<RedisDiagnostic>> {
    return this.testService.diagnoseRedis();
  }
}
