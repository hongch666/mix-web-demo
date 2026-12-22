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

import com.hcsy.spring.application.service.ArticleCollectService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.ParamSource;
import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.ArticleCollectDTO;
import com.hcsy.spring.entity.vo.ArticleCollectVO;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.entity.vo.CollectCheckVO;
import com.hcsy.spring.entity.vo.CollectCountVO;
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
 * 文章收藏控制器，聚合 /collects 下的收藏、取消收藏、收藏状态与列表查询及各类收藏统计接口
 */
@RestController
@RequestMapping("/collects")
@RequiredArgsConstructor
@Tag(name = "文章收藏模块", description = "文章收藏功能相关API，包括收藏、取消收藏、收藏列表查询、收藏统计等")
public class ArticleCollectController {

    private final ArticleCollectService articleCollectService;

    /** 为指定用户新增一条文章收藏记录，仅已发布文章可收藏，重复收藏时返回409冲突 */
    @PostMapping
    @Operation(summary = "添加收藏", description = "为已发布文章添加收藏，未发布文章不可收藏")
    @ApiErrorCode(code = "404", description = "文章不存在")
    @ApiErrorCode(code = "409", description = "已经收藏过该文章")
    @ApiErrorCode(code = "422", description = "文章未发布")
    @ArticleSync(action = SyncAction.COLLECT, resource = SyncResource.COLLECTS, description = "收藏了1篇文章")
    @ApiLog("添加收藏")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.BODY,
        paramName = "userId")
    public Mono<Result<Void>> addCollect(@Valid @RequestBody ArticleCollectDTO dto) {
        return articleCollectService.addCollect(dto.getArticleId(), dto.getUserId())
            .flatMap(success -> success
                ? Mono.just(Result.<Void>success())
                : Mono.error(new BusinessException(HttpCode.CONFLICT, Messages.COLLECT_FAIL)));
    }

    /** 按文章ID与用户ID取消收藏 */
    @DeleteMapping
    @Operation(summary = "取消收藏", description = "取消对文章的收藏")
    @ApiErrorCode(code = "409", description = "收藏记录不存在")
    @ArticleSync(action = SyncAction.UNCOLLECT, resource = SyncResource.COLLECTS, description = "取消收藏了1篇文章")
    @ApiLog("取消收藏")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.QUERY,
        paramName = "user_id")
    public Mono<Result<Void>> removeCollect(
        @Parameter(description = "文章ID", required = true) @RequestParam(value = "article_id",
            required = true) Long articleId,
        @Parameter(description = "用户ID", required = true) @RequestParam(value = "user_id",
            required = true) Long userId) {
        return articleCollectService.removeCollect(articleId, userId)
            .flatMap(success -> success
                ? Mono.just(Result.<Void>success())
                : Mono.error(new BusinessException(HttpCode.CONFLICT, Messages.UNCOLLECT_FAIL)));
    }

    /** 分页返回指定用户的收藏列表，含收藏总数与带文章详情的收藏记录，需管理员或本人权限 */
    @GetMapping("/user/{user_id}")
    @Operation(summary = "查询用户的所有收藏", description = "分页查询某个用户的所有收藏记录（包含文章详情）")
    @ApiLog("查询用户收藏")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.PATH_SINGLE,
        paramName = "user_id")
    public Mono<Result<PageVO<ArticleCollectVO>>> listUserCollects(
        @Parameter(description = "用户ID", required = true) @PathVariable("user_id") Long userId,
        @Parameter(description = "页码", required = false) @RequestParam(defaultValue = "1") int page,
        @Parameter(description = "每页数量", required = false) @RequestParam(defaultValue = "10") int size) {
        return articleCollectService.listUserCollects(userId, page, size)
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords())));
    }

    /** 按文章ID与用户ID查询是否已收藏，返回布尔结果 */
    @GetMapping("/check")
    @Operation(summary = "检查用户是否收藏", description = "查询用户是否收藏过某篇文章")
    @ApiLog("检查收藏状态")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.USER,
        paramSource = ParamSource.QUERY,
        paramName = "user_id")
    public Mono<Result<CollectCheckVO>> isCollected(
        @Parameter(description = "文章ID", required = true) @RequestParam(value = "article_id",
            required = true) Long articleId,
        @Parameter(description = "用户ID", required = true) @RequestParam(value = "user_id",
            required = true) Long userId) {
        return articleCollectService.isCollected(articleId, userId)
            .map(collected -> Result.success(new CollectCheckVO(collected)));
    }

    /** 返回指定文章的总收藏数 */
    @GetMapping("/count/{article_id}")
    @Operation(summary = "获取文章的收藏数", description = "获取某篇文章的总收藏数")
    @ApiLog("获取收藏数")
    public Mono<Result<CollectCountVO>> getCollectCount(
        @Parameter(description = "文章ID", required = true) @PathVariable("article_id") Long articleId) {
        return articleCollectService.getCollectCountByArticleId(articleId)
            .map(count -> Result.success(new CollectCountVO(count)));
    }

    /** 内部接口，返回指定用户的收藏记录总数 */
    @GetMapping("/internal/statistics/user/{userId}")
    @Operation(summary = "获取用户收藏总数（内部）", description = "返回指定用户的收藏记录总数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户收藏总数", skipMq = true)
    public Mono<Result<Long>> getUserTotalCollects(@PathVariable Long userId) {
        return articleCollectService.getUserTotalCollects(userId).map(Result::success);
    }

    /** 内部接口，返回指定作者已发布文章收到的收藏总数 */
    @GetMapping("/internal/statistics/author/{userId}")
    @Operation(summary = "获取作者文章获收藏总数（内部）", description = "返回指定作者已发布文章收到的收藏总数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取作者文章获收藏总数", skipMq = true)
    public Mono<Result<Long>> getAuthorReceivedCollects(@PathVariable Long userId) {
        return articleCollectService.getAuthorReceivedCollects(userId).map(Result::success);
    }

    /** 内部接口，返回全站文章的总收藏数 */
    @GetMapping("/internal/statistics/total")
    @Operation(summary = "获取总收藏数（内部）", description = "获取所有文章的总收藏数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取总收藏数", skipMq = true)
    public Mono<Result<Long>> getTotalCollects() {
        return articleCollectService.getTotalCollects().map(Result::success);
    }

    /** 内部接口，返回每篇文章的平均收藏数 */
    @GetMapping("/internal/statistics/average")
    @Operation(summary = "获取平均收藏数（内部）", description = "获取每篇文章的平均收藏数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取平均收藏数", skipMq = true)
    public Mono<Result<Double>> getAverageCollects() {
        return articleCollectService.getAverageCollects().map(Result::success);
    }

    /** 内部接口，返回指定用户本月的收藏趋势统计 */
    @GetMapping("/internal/statistics/monthly-trend/{userId}")
    @Operation(summary = "获取用户月度收藏趋势（内部）", description = "获取用户本月收藏的趋势，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户月度收藏趋势", skipMq = true)
    public Mono<Result<MapDataVO>> getMonthlyCollectTrend(@PathVariable Long userId) {
        return articleCollectService.getMonthlyCollectTrend(userId).map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回收藏表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/neo4j-sync")
    @Operation(summary = "获取收藏表数据用于Neo4j同步（内部）", description = "获取收藏表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步收藏数据", skipMq = true)
    public Mono<Result<List<ArticleRelationSyncVO>>> getNeo4jSyncCollects(
        @RequestParam(required = false) String updatedAfter) {
        return articleCollectService.getNeo4jSyncCollects(updatedAfter).map(Result::success);
    }
}
