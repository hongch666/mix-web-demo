import { Controller, Get, Query, Res } from "@nestjs/common";
import {
  ApiOperation,
  ApiResponse as ApiErrorResponse,
  ApiTags,
} from "@nestjs/swagger";
import type { FastifyReply } from "fastify";
import { HttpCode } from "src/common/constants";
import {
  ApiRedirectResponse,
  ApiResponse,
  ApiResponseModel,
  SwaggerGithubAuthorizeData,
  success,
} from "src/common/utils";
import { ApiLog } from "src/framework/decorators";
import {
  GithubAuthorizeQueryDto,
  GithubCallbackQueryDto,
} from "src/module/integration/github/dto";
import { GoogleService } from "./google.service";

/**
 * Google 登录模块控制器，提供获取授权地址与 OAuth 回调处理两个接口
 */
@Controller("google")
@ApiTags("Google 登录模块")
export class GoogleController {
  constructor(private readonly googleService: GoogleService) {}

  /**
   * 获取 Google OAuth 授权地址，返回授权 URL 与随机生成的 state 供前端跳转
   */
  @Get("authorize")
  @ApiOperation({
    summary: "获取 Google 授权地址",
    description: "返回 Google OAuth 授权地址，前端拿到后直接跳转",
  })
  @ApiErrorResponse({
    status: 503,
    description: "Redis 客户端未就绪，无法生成 OAuth state",
  })
  @ApiLog("获取 Google 授权地址")
  @ApiResponseModel({ data: SwaggerGithubAuthorizeData })
  async authorize(
    @Query() query: GithubAuthorizeQueryDto,
  ): Promise<ApiResponse<{ authorizeUrl: string; state: string }>> {
    const data: { authorizeUrl: string; state: string } =
      await this.googleService.buildAuthorizeUrl(query);
    return success(data);
  }

  /**
   * 处理 Google OAuth 回调，完成换取令牌和登录票据后以 302 重定向到前端页面
   */
  @Get("callback")
  @ApiOperation({
    summary: "Google 回调处理",
    description: "处理 Google OAuth 回调，成功后重定向到前端成功页",
  })
  @ApiLog({ message: "Google 回调处理", excludeFields: ["code"] })
  @ApiRedirectResponse("重定向到前端回调地址")
  async callback(
    @Query() query: GithubCallbackQueryDto,
    @Res() reply: FastifyReply,
  ): Promise<void> {
    const redirectUrl: string = await this.googleService.handleCallback(query);
    reply.code(HttpCode.FOUND).header("Location", redirectUrl).send();
  }
}
