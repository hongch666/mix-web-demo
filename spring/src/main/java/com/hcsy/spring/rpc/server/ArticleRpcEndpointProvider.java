package com.hcsy.spring.rpc.server;

import static com.hcsy.spring.rpc.GrpcPaths.path;

import java.util.Map;
import java.util.function.Function;

import org.springframework.stereotype.Component;

import com.hcsy.spring.entity.dto.ArticleStatsBatchDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.web.controller.ArticleController;

import com.fasterxml.jackson.databind.JsonNode;
import reactor.core.publisher.Mono;

/**
 * ArticleInternalService 的 15 个 gRPC 方法适配器，复用 ArticleController 代理保留权限切面与 VO 映射
 */
@Component
public class ArticleRpcEndpointProvider implements GrpcEndpointProvider {

    private static final String SERVICE = "spring.article.ArticleInternalService";

    private final ArticleController articleController;

    /** 注入 ArticleController 容器代理 */
    public ArticleRpcEndpointProvider(ArticleController articleController) {
        this.articleController = articleController;
    }

    /** 返回文章域全部 15 个内部 RPC 的适配函数 */
    @Override
    public Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> endpoints() {
        return Map.ofEntries(
            Map.entry(path(SERVICE, "GetPublishedArticles"), ctx -> ctx.data(
                articleController.getPublishedArticles(ctx.paramInt(1, "page"), ctx.paramInt(10, "size")))),
            Map.entry(path(SERVICE, "GetArticleById"), ctx -> ctx.data(
                articleController.getInternalArticleById(ctx.requireLong("id")))),
            Map.entry(path(SERVICE, "GetArticlesByIds"), ctx -> ctx.data(
                articleController.getArticleByIds(ctx.validatedBody(BatchIdsDTO.class)))),
            Map.entry(path(SERVICE, "GetArticlesByTitle"), ctx -> ctx.data(
                articleController.getArticlesByTitle(ctx.requiredString("title")))),
            Map.entry(path(SERVICE, "GetArticleStatsBatch"), ctx -> ctx.data(
                articleController.getArticleStatsBatch(ctx.validatedBody(ArticleStatsBatchDTO.class)))),
            Map.entry(path(SERVICE, "GetTotalViews"), ctx -> ctx.data(articleController.getTotalViews())),
            Map.entry(path(SERVICE, "GetTotalArticles"), ctx -> ctx.data(articleController.getTotalArticles())),
            Map.entry(path(SERVICE, "GetActiveAuthors"), ctx -> ctx.data(articleController.getActiveAuthors())),
            Map.entry(path(SERVICE, "GetAverageViews"), ctx -> ctx.data(articleController.getAverageViews())),
            Map.entry(path(SERVICE, "GetArticlesForExcelExport"), ctx -> ctx.data(
                articleController.getArticlesForExcelExport())),
            Map.entry(path(SERVICE, "GetTop10Articles"), ctx -> ctx.data(articleController.getTop10Articles())),
            Map.entry(path(SERVICE, "GetCategoryArticleCount"), ctx -> ctx.data(
                articleController.getCategoryArticleCount())),
            Map.entry(path(SERVICE, "GetMonthlyPublishCount"), ctx -> ctx.data(
                articleController.getMonthlyPublishCount())),
            Map.entry(path(SERVICE, "GetUserArticleStats"), ctx -> ctx.data(
                articleController.getUserArticleStats(ctx.requireLong("user_id")))),
            Map.entry(path(SERVICE, "GetNeo4jSyncArticles"), ctx -> ctx.data(
                articleController.getNeo4jSyncArticles(ctx.paramString(null, "updated_after")))));
    }
}
