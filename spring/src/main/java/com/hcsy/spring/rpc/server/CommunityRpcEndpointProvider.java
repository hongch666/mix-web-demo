package com.hcsy.spring.rpc.server;

import static com.hcsy.spring.rpc.GrpcPaths.path;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Function;

import org.springframework.stereotype.Component;

import com.hcsy.spring.entity.dto.AiCommentsReplaceDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.web.controller.ArticleCollectController;
import com.hcsy.spring.web.controller.ArticleLikeController;
import com.hcsy.spring.web.controller.CommentsController;

import com.fasterxml.jackson.databind.JsonNode;
import reactor.core.publisher.Mono;

/**
 * 评论、点赞与收藏三个内部服务的 20 个 gRPC 方法适配器
 */
@Component
public class CommunityRpcEndpointProvider implements GrpcEndpointProvider {

    private static final String COMMENT_SERVICE = "spring.comment.CommentInternalService";
    private static final String LIKE_SERVICE = "spring.like.ArticleLikeInternalService";
    private static final String COLLECT_SERVICE = "spring.collect.ArticleCollectInternalService";

    private final CommentsController commentsController;
    private final ArticleLikeController articleLikeController;
    private final ArticleCollectController articleCollectController;

    /** 注入评论、点赞与收藏 Controller 容器代理 */
    public CommunityRpcEndpointProvider(CommentsController commentsController,
        ArticleLikeController articleLikeController, ArticleCollectController articleCollectController) {
        this.commentsController = commentsController;
        this.articleLikeController = articleLikeController;
        this.articleCollectController = articleCollectController;
    }

    /** 返回评论、点赞与收藏域全部 20 个内部 RPC 的适配函数 */
    @Override
    public Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> endpoints() {
        Map<String, Function<GrpcRequestContext, Mono<JsonNode>>> entries = new LinkedHashMap<>();
        entries.put(path(COMMENT_SERVICE, "GetCommentsByIds"), ctx -> ctx.data(
            commentsController.getCommentsByIds(ctx.validatedBody(BatchIdsDTO.class))));
        entries.put(path(COMMENT_SERVICE, "GetNeo4jSyncComments"), ctx -> ctx.data(
            commentsController.getNeo4jSyncComments(ctx.paramString(null, "updated_after"))));
        entries.put(path(COMMENT_SERVICE, "CreateComment"), ctx -> ctx.data(
            commentsController.createCommentInternal(ctx.validatedBody(Comments.class))));
        entries.put(path(COMMENT_SERVICE, "ReplaceAiComments"), ctx -> ctx.data(
            commentsController.replaceAiComments(ctx.requireLong("article_id"),
                ctx.validatedBody(AiCommentsReplaceDTO.class))));
        entries.put(path(COMMENT_SERVICE, "GetAiCommentCount"), ctx -> ctx.data(
            commentsController.getAiCommentsNumByArticleId(ctx.requireLong("article_id"))));
        entries.put(path(COMMENT_SERVICE, "DeleteAiComments"), ctx -> ctx.data(
            commentsController.deleteAiCommentsByArticleId(ctx.requireLong("article_id"))));
        entries.put(path(COMMENT_SERVICE, "GetMonthlyCommentTrend"), ctx -> ctx.data(
            commentsController.getMonthlyCommentTrend(ctx.requireLong("user_id"))));
        entries.put(path(COMMENT_SERVICE, "GetUserTotalComments"), ctx -> ctx.data(
            commentsController.getUserTotalComments(ctx.requireLong("user_id"))));

        entries.put(path(LIKE_SERVICE, "GetUserTotalLikes"), ctx -> ctx.data(
            articleLikeController.getUserTotalLikes(ctx.requireLong("user_id"))));
        entries.put(path(LIKE_SERVICE, "GetAuthorReceivedLikes"), ctx -> ctx.data(
            articleLikeController.getAuthorReceivedLikes(ctx.requireLong("user_id"))));
        entries.put(path(LIKE_SERVICE, "GetTotalLikes"), ctx -> ctx.data(articleLikeController.getTotalLikes()));
        entries.put(path(LIKE_SERVICE, "GetAverageLikes"),
            ctx -> ctx.data(articleLikeController.getAverageLikes()));
        entries.put(path(LIKE_SERVICE, "GetMonthlyLikeTrend"), ctx -> ctx.data(
            articleLikeController.getMonthlyLikeTrend(ctx.requireLong("user_id"))));
        entries.put(path(LIKE_SERVICE, "GetNeo4jSyncLikes"), ctx -> ctx.data(
            articleLikeController.getNeo4jSyncLikes(ctx.paramString(null, "updated_after"))));

        entries.put(path(COLLECT_SERVICE, "GetUserTotalCollects"), ctx -> ctx.data(
            articleCollectController.getUserTotalCollects(ctx.requireLong("user_id"))));
        entries.put(path(COLLECT_SERVICE, "GetAuthorReceivedCollects"), ctx -> ctx.data(
            articleCollectController.getAuthorReceivedCollects(ctx.requireLong("user_id"))));
        entries.put(path(COLLECT_SERVICE, "GetTotalCollects"), ctx -> ctx.data(
            articleCollectController.getTotalCollects()));
        entries.put(path(COLLECT_SERVICE, "GetAverageCollects"), ctx -> ctx.data(
            articleCollectController.getAverageCollects()));
        entries.put(path(COLLECT_SERVICE, "GetMonthlyCollectTrend"), ctx -> ctx.data(
            articleCollectController.getMonthlyCollectTrend(ctx.requireLong("user_id"))));
        entries.put(path(COLLECT_SERVICE, "GetNeo4jSyncCollects"), ctx -> ctx.data(
            articleCollectController.getNeo4jSyncCollects(ctx.paramString(null, "updated_after"))));
        return Map.copyOf(entries);
    }
}
