import { Body, Controller, Delete, Get, Param, Query } from "@nestjs/common";
import {
  ApiOperation,
  ApiResponse as ApiErrorResponse,
  ApiTags,
} from "@nestjs/swagger";
import {
  ApiResponse,
  ApiResponseModel,
  SwaggerArticleLogPageData,
  SwaggerArticleLogSyncData,
  SwaggerArticleSearchHistoryData,
  SwaggerArticleViewDistributionData,
  SwaggerNullData,
  SwaggerSearchKeywordsData,
  success,
} from "src/common/utils";
import {
  ApiLog,
  RequireAdmin,
  RequireInternalToken,
} from "src/framework/decorators";
import { ArticleLogService } from "./articleLog.service";
import { QueryArticleLogDto } from "./dto/articleLog.dto";

/**
 * 文章日志接口，提供日志查询、删除、游标同步及搜索历史与浏览分布等内部统计接口
 */
@Controller("article-logs")
@ApiTags("文章日志模块")
export class ArticleLogController {
  constructor(private readonly logService: ArticleLogService) {}

  /**
   * 分页查询文章日志，支持用户名、文章标题等条件模糊过滤
   */
  @Get("list")
  @ApiOperation({
    summary: "查询文章日志",
    description:
      "可根据用户ID、文章ID、操作类型查询，支持 page 分页与 nextCursor 游标翻页，无过滤条件时 total 为集合估算值",
  })
  @ApiErrorResponse({ status: 403, description: "非管理员无权查询" })
  @ApiLog("查询文章日志")
  @RequireAdmin()
  @ApiResponseModel({ data: SwaggerArticleLogPageData })
  async findByFilter(
    @Query() query: QueryArticleLogDto,
  ): Promise<ApiResponse<unknown>> {
    const data: unknown = await this.logService.findByFilter(query);
    return success(data);
  }

  /**
   * 按 MongoDB ID 游标增量同步文章日志，供 FastAPI 数仓调用
   */
  @Get("internal/sync")
  @ApiOperation({
    summary: "游标同步文章日志",
    description: "供 FastAPI 数仓按 MongoDB ID 游标增量同步文章日志",
  })
  @ApiLog({ message: "游标同步文章日志", skipMq: true })
  @RequireInternalToken()
  @ApiResponseModel({ data: SwaggerArticleLogSyncData })
  async sync(
    @Query("cursor") cursor: string | undefined,
    @Query("limit") limit: string | undefined,
  ): Promise<ApiResponse<unknown>> {
    const data = await this.logService.findByCursor(
      cursor || null,
      Number(limit) || 1000,
    );
    return success(data);
  }

  /**
   * 根据日志 ID 删除单条文章日志
   */
  @Delete(":id")
  @ApiOperation({
    summary: "删除文章日志",
    description: "通过文章日志 ID 删除日志",
  })
  @ApiErrorResponse({ status: 403, description: "非管理员无权删除" })
  @ApiErrorResponse({ status: 404, description: "日志 ID 不存在" })
  @ApiLog("删除文章日志")
  @RequireAdmin()
  @ApiResponseModel({ data: SwaggerNullData })
  async remove(@Param("id") id: string): Promise<ApiResponse<null>> {
    await this.logService.removeById(id);
    return success(null);
  }

  /**
   * 批量删除文章日志，多个 ID 用英文逗号分隔
   */
  @Delete("batch/:ids")
  @ApiOperation({
    summary: "批量删除文章日志",
    description: "通过日志ID路径参数批量删除，多个ID用英文逗号分隔",
  })
  @ApiErrorResponse({ status: 403, description: "非管理员无权删除" })
  @ApiErrorResponse({ status: 404, description: "存在不存在的日志 ID" })
  @ApiLog("批量删除文章日志")
  @RequireAdmin()
  @ApiResponseModel({ data: SwaggerNullData })
  async removeByIds(@Param("ids") ids: string): Promise<ApiResponse<null>> {
    const idArr: string[] = ids
      .split(",")
      .map((id: string) => id.trim())
      .filter(Boolean);
    await this.logService.removeByIds(idArr);
    return success(null);
  }

  /**
   * 获取指定用户最近去重的搜索关键词，供 GoZero 内部远程调用
   */
  @Get("internal/search-history/:user_id")
  @ApiOperation({
    summary: "获取搜索历史",
    description: "根据用户ID获取最近去重的搜索关键词，供 GoZero 内部远程调用",
  })
  @ApiLog({ message: "获取搜索历史", skipMq: true })
  @RequireInternalToken()
  @ApiResponseModel({ data: SwaggerArticleSearchHistoryData })
  async getSearchHistory(
    @Param("user_id") userId: string,
  ): Promise<ApiResponse<{ keywords: string[] }>> {
    const keywords: string[] = await this.logService.getSearchHistory(
      Number(userId),
    );
    return success({ keywords });
  }

  /**
   * 获取指定用户浏览过的文章及浏览次数分布，供 FastAPI 内部远程调用
   */
  @Get("internal/view-distribution/:user_id")
  @ApiOperation({
    summary: "获取文章浏览分布",
    description:
      "根据用户ID获取浏览过的文章及浏览次数分布，供 FastAPI 内部远程调用",
  })
  @ApiLog({ message: "获取文章浏览分布", skipMq: true })
  @RequireInternalToken()
  @ApiResponseModel({ data: SwaggerArticleViewDistributionData })
  async getViewDistribution(
    @Param("user_id") userId: string,
  ): Promise<ApiResponse<unknown>> {
    const data: unknown = await this.logService.getViewDistribution(
      Number(userId),
    );
    return success(data);
  }

  /**
   * 获取所有去重搜索关键词及搜索次数，供 FastAPI 词云功能内部远程调用
   */
  @Get("internal/search-keywords")
  @ApiOperation({
    summary: "获取搜索关键词",
    description:
      "获取所有去重的搜索关键词及搜索次数（按次数降序），供 FastAPI 词云功能内部远程调用",
  })
  @ApiLog({ message: "获取搜索关键词", skipMq: true })
  @RequireInternalToken()
  @ApiResponseModel({ data: SwaggerSearchKeywordsData })
  async getSearchKeywords(): Promise<ApiResponse<unknown>> {
    const data: unknown = await this.logService.getSearchKeywords();
    return success(data);
  }
}
