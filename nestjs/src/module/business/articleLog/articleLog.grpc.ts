import { Injectable } from "@nestjs/common";
import { GrpcHandlerRegistry, toQueryString } from "src/module/common/grpc";
import { ArticleLogService } from "./articleLog.service";

/**
 * 文章日志 gRPC 注册器，把 LogInternalService 中文章日志与搜索关键词相关 RPC 映射到现有服务
 */
@Injectable()
export class ArticleLogGrpcRegistrar {
  /**
   * 构造并注册文章日志域的 4 个内部 RPC 处理器
   */
  constructor(
    private readonly articleLogService: ArticleLogService,
    registry: GrpcHandlerRegistry,
  ) {
    registry.register(
      "SyncArticleLogs",
      async (params) => {
        const cursorText = toQueryString(params.cursor);
        const cursor = cursorText === "" ? null : cursorText;
        return await this.articleLogService.findByCursor(
          cursor,
          Number(params.limit) || 1000,
        );
      },
      undefined,
      "nestjs.log.LogInternalService",
    );
    registry.register(
      "GetSearchHistory",
      async (params) => {
        const keywords: string[] =
          await this.articleLogService.getSearchHistory(
            Number(params.user_id ?? params.userId),
          );
        return { keywords };
      },
      undefined,
      "nestjs.log.LogInternalService",
    );
    registry.register(
      "GetArticleViewDistribution",
      async (params) =>
        this.articleLogService.getViewDistribution(
          Number(params.user_id ?? params.userId),
        ),
      undefined,
      "nestjs.log.LogInternalService",
    );
    registry.register(
      "GetSearchKeywords",
      async () => this.articleLogService.getSearchKeywords(),
      undefined,
      "nestjs.log.LogInternalService",
    );
  }
}
