package com.hcsy.spring.web.controller;

import java.util.List;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.ArticleLikeService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.ParamSource;
import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.ArticleLikeDTO;
import com.hcsy.spring.entity.vo.ArticleLikeVO;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.entity.vo.LikeCheckVO;
import com.hcsy.spring.entity.vo.LikeCountVO;
import com.hcsy.spring.entity.vo.MapDataVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.security.annotation.RequireInternalToken;
import com.hcsy.spring.web.security.annotation.RequirePermission;
import com.hcsy.spring.web.swagger.annotation.ApiErrorCode;
import com.hcsy.spring.web.sync.annotation.ArticleSync;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 文章点赞控制器，聚合 /likes 下的点赞、取消点赞、点赞状态与列表查询及各类点赞统计接口
 */
@RestController
@RequestMapping("/likes")
@RequiredArgsConstructor
@Tag(name = "文章点赞模块", description = "文章点赞功能相关API，包括文章点赞、取消点赞、点赞状态查询、点赞统计等")
public class ArticleLikeController {

    private final ArticleLikeService articleLikeService;

    /** 为指定用户新增一条文章点赞记录，仅已发布文章可点赞，重复点赞时返回409冲突 */
    @PostMapping
    @Operation(summary = "添加点赞", description = "为已发布文章添加点赞，未发布文章不可点赞")
    @ApiErrorCode(code = "404", description = "文章不存在")
    @ApiErrorCode(code = "409", description = "已经点赞过该文章")
    @ApiErrorCode(code = "422", description = "文章未发布")
    @ArticleSync(action = SyncAction.LIKE, resource = SyncResource.LIKES, description = "点赞了1篇文章")
    @ApiLog("添加点赞")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.BODY,
        paramName = "userId")
    public Mono<Result<Void>> addLike(@Valid @RequestBody ArticleLikeDTO dto) {
        return articleLikeService.addLike(dto.getArticleId(), dto.getUserId())
            .flatMap(success -> success
                ? Mono.just(Result.<Void>success())
                : Mono.error(new BusinessException(HttpCode.CONFLICT, Messages.LIKE_FAIL)));
    }

    /** 按文章ID与用户ID取消点赞 */
    @DeleteMapping
    @Operation(summary = "取消点赞", description = "取消对文章的点赞")
    @ApiErrorCode(code = "409", description = "点赞记录不存在")
    @ArticleSync(action = SyncAction.UNLIKE, resource = SyncResource.LIKES, description = "取消点赞了1篇文章")
    @ApiLog("取消点赞")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.QUERY,
        paramName = "user_id")
    public Mono<Result<Void>> removeLike(
        @Parameter(description = "文章ID", required = true) @RequestParam(value = "article_id",
            required = true) Long articleId,
        @Parameter(description = "用户ID", required = true) @RequestParam(value = "user_id",
            required = true) Long userId) {
        return articleLikeService.removeLike(articleId, userId)
            .flatMap(success -> success
                ? Mono.just(Result.<Void>success())
                : Mono.error(new BusinessException(HttpCode.CONFLICT, Messages.UNLIKE_FAIL)));
    }

    /** 分页返回指定用户的点赞列表，含点赞总数与带文章详情的点赞记录，需管理员或本人权限 */
    @GetMapping("/user/{user_id}")
    @Operation(summary = "查询用户的所有点赞", description = "分页查询某个用户的所有点赞记录（包含文章详情）")
    @ApiLog("查询用户点赞")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.PATH_SINGLE,
        paramName = "user_id")
    public Mono<Result<PageVO<ArticleLikeVO>>> listUserLikes(
        @Parameter(description = "用户ID", required = true) @PathVariable("user_id") Long userId,
        @Parameter(description = "页码", required = false) @RequestParam(defaultValue = "1") int page,
        @Parameter(description = "每页数量", required = false) @RequestParam(defaultValue = "10") int size) {
        return articleLikeService.listUserLikes(userId, page, size)
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords())));
    }

    /** 按文章ID与用户ID查询是否已点赞，返回布尔结果 */
    @GetMapping("/check")
    @Operation(summary = "检查用户是否点赞", description = "查询用户是否点赞过某篇文章")
    @ApiLog("检查点赞状态")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.QUERY,
        paramName = "user_id")
    public Mono<Result<LikeCheckVO>> isLiked(
        @Parameter(description = "文章ID", required = true) @RequestParam(value = "article_id",
            required = true) Long articleId,
        @Parameter(description = "用户ID", required = true) @RequestParam(value = "user_id",
            required = true) Long userId) {
        return articleLikeService.isLiked(articleId, userId)
            .map(liked -> Result.success(new LikeCheckVO(liked)));
    }

    /** 返回指定文章的总点赞数 */
    @GetMapping("/count/{article_id}")
    @Operation(summary = "获取文章的点赞数", description = "获取某篇文章的总点赞数")
    @ApiLog("获取点赞数")
    public Mono<Result<LikeCountVO>> getLikeCount(
        @Parameter(description = "文章ID", required = true) @PathVariable("article_id") Long articleId) {
        return articleLikeService.getLikeCountByArticleId(articleId)
            .map(count -> Result.success(new LikeCountVO(count)));
    }

    /** 内部接口，返回指定用户的点赞记录总数 */
    @GetMapping("/internal/statistics/user/{userId}")
    @Operation(summary = "获取用户点赞总数（内部）", description = "返回指定用户的点赞记录总数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户点赞总数", skipMq = true)
    public Mono<Result<Long>> getUserTotalLikes(@PathVariable Long userId) {
        return articleLikeService.getUserTotalLikes(userId).map(Result::success);
    }

    /** 内部接口，返回指定作者已发布文章收到的点赞总数 */
    @GetMapping("/internal/statistics/author/{userId}")
    @Operation(summary = "获取作者文章获赞总数（内部）", description = "返回指定作者已发布文章收到的点赞总数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取作者文章获赞总数", skipMq = true)
    public Mono<Result<Long>> getAuthorReceivedLikes(@PathVariable Long userId) {
        return articleLikeService.getAuthorReceivedLikes(userId).map(Result::success);
    }

    /** 内部接口，返回全站文章的总点赞数 */
    @GetMapping("/internal/statistics/total")
    @Operation(summary = "获取总点赞数（内部）", description = "获取所有文章的总点赞数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取总点赞数", skipMq = true)
    public Mono<Result<Long>> getTotalLikes() {
        return articleLikeService.getTotalLikes().map(Result::success);
    }

    /** 内部接口，返回每篇文章的平均点赞数 */
    @GetMapping("/internal/statistics/average")
    @Operation(summary = "获取平均点赞数（内部）", description = "获取每篇文章的平均点赞数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取平均点赞数", skipMq = true)
    public Mono<Result<Double>> getAverageLikes() {
        return articleLikeService.getAverageLikes().map(Result::success);
    }

    /** 内部接口，返回指定用户本月的点赞趋势统计 */
    @GetMapping("/internal/statistics/monthly-trend/{userId}")
    @Operation(summary = "获取用户月度点赞趋势（内部）", description = "获取用户本月点赞的趋势，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户月度点赞趋势", skipMq = true)
    public Mono<Result<MapDataVO>> getMonthlyLikeTrend(@PathVariable Long userId) {
        return articleLikeService.getMonthlyLikeTrend(userId).map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回点赞表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/neo4j-sync")
    @Operation(summary = "获取点赞表数据用于Neo4j同步（内部）", description = "获取点赞表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步点赞数据", skipMq = true)
    public Mono<Result<List<ArticleRelationSyncVO>>> getNeo4jSyncLikes(
        @RequestParam(required = false) String updatedAfter) {
        return articleLikeService.getNeo4jSyncLikes(updatedAfter).map(Result::success);
    }
}
