package com.hcsy.spring.web.controller;

import java.util.Arrays;
import java.util.List;
import java.util.Objects;

import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.ArticleStatsService;
import com.hcsy.spring.application.service.PermissionChecker;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.ParamSource;
import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.dto.ArticleCreateDTO;
import com.hcsy.spring.entity.dto.ArticleStatsBatchDTO;
import com.hcsy.spring.entity.dto.ArticleUpdateDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.vo.ArticleExportVO;
import com.hcsy.spring.entity.vo.ArticleStatsBatchVO;
import com.hcsy.spring.entity.vo.ArticleSyncVO;
import com.hcsy.spring.entity.vo.ArticleWithCategoryVO;
import com.hcsy.spring.entity.vo.CategoryArticleCountVO;
import com.hcsy.spring.entity.vo.MonthlyPublishCountVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.entity.vo.UserArticleStatsVO;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.security.annotation.RequireInternalToken;
import com.hcsy.spring.web.security.annotation.RequirePermission;
import com.hcsy.spring.web.swagger.annotation.ApiErrorCode;
import com.hcsy.spring.web.sync.annotation.ArticleSync;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 文章控制器，聚合 /articles 下的文章增删改查、发布、阅读量、用户文章分页、标题检索与统计导出等接口
 */
@RestController
@RequestMapping("/articles")
@RequiredArgsConstructor
@Tag(name = "文章模块", description = "文章管理功能相关API，包括文章增删改查、搜索排序等")
public class ArticleController {

    private final ArticleService articleService;
    private final ArticleStatsService articleStatsService;
    private final PermissionChecker permissionChecker;

    /** 根据创建DTO新增文章并返回新文章ID，作者不存在时返回404 */
    @PostMapping
    @Operation(summary = "创建文章", description = "通过请求体创建一篇新文章")
    @ApiErrorCode(code = "404", description = "作者不存在")
    @ArticleSync(action = SyncAction.ADD, esSync = true, vectorSync = true, description = "创建了1篇文章")
    @ApiLog("创建文章")
    public Mono<Result<Long>> createArticle(@Valid @RequestBody ArticleCreateDTO dto) {
        return articleService.createArticle(dto).map(saved -> Result.success(saved.getId()))
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_USER)));
    }

    /** 内部接口，分页返回所有已发布文章 */
    @GetMapping("/internal/list")
    @Operation(summary = "获取文章列表", description = "返回所有已发布的文章")
    @RequireInternalToken
    @ApiLog(value = "获取已发布文章列表", skipMq = true)
    public Mono<Result<PageVO<Article>>> getPublishedArticles(
        @RequestParam(defaultValue = "1") int page,
        @RequestParam(defaultValue = "10") int size) {
        return articleService.listPublishedArticles(page, size)
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords())));
    }

    /**
     * 分页返回指定用户的文章（含分类信息）
     * 查询本人时包含草稿，查询其他用户（含管理员）时只返回已发布文章
     */
    @GetMapping("user/{id}")
    @Operation(summary = "获取用户文章", description = "查询本人时返回全部文章（含草稿），查询其他用户时只返回已发布文章")
    @ApiLog("获取用户文章")
    public Mono<Result<PageVO<ArticleWithCategoryVO>>> getArticlesByUserId(
        @RequestParam(defaultValue = "1") int page,
        @RequestParam(defaultValue = "10") int size,
        @PathVariable Long id) {
        return Mono.deferContextual(context -> articleService
            .listArticlesByIdWithCategory(page, size, id, Objects.equals(UserContext.getUserId(context), id))
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords()))));
    }

    /** 按ID返回文章详情（含分类信息），已发布文章公开可读，未发布文章仅作者本人与管理员可读 */
    @GetMapping("/{id}")
    @Operation(summary = "获取文章详情", description = "已发布文章任何人可查看，未发布文章仅作者本人与管理员可查看")
    @ApiErrorCode(code = "403", description = "未发布文章无权查看")
    @ApiErrorCode(code = "404", description = "文章不存在")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.ARTICLE,
        paramSource = ParamSource.PATH_SINGLE, paramName = "id", allowPublished = true)
    @ApiLog("获取文章详情")
    public Mono<Result<ArticleWithCategoryVO>> getArticleById(@PathVariable Long id) {
        return findArticleDetail(id);
    }

    /** 供内部服务按当前用户的文章可见性权限查询详情 */
    @GetMapping("/internal/{id}")
    @Operation(summary = "获取文章详情（内部）", description = "根据当前用户的文章可见性权限查询文章详情")
    @ApiErrorCode(code = "403", description = "未发布文章无权查看")
    @ApiErrorCode(code = "404", description = "文章不存在")
    @RequireInternalToken
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.ARTICLE,
        paramSource = ParamSource.PATH_SINGLE, paramName = "id", allowPublished = true)
    @ApiLog(value = "内部获取文章详情", skipMq = true)
    public Mono<Result<ArticleWithCategoryVO>> getInternalArticleById(@PathVariable Long id) {
        return findArticleDetail(id);
    }

    /** 根据更新DTO修改文章内容，需管理员或作者本人权限，非管理员不允许修改发布状态 */
    @PutMapping
    @Operation(summary = "更新文章", description = "根据DTO更新文章信息，发布状态仅管理员可修改")
    @ApiErrorCode(code = "403", description = "非管理员不能修改发布状态")
    @ApiErrorCode(code = "404", description = "文章或作者不存在")
    @RequirePermission(roles = {
        "admin" }, allowSelf = true, businessType = BusinessType.ARTICLE, paramSource = ParamSource.BODY,
        paramName = "id")
    @ArticleSync(action = SyncAction.EDIT, esSync = true, vectorSync = true, description = "编辑了1篇文章")
    @ApiLog("更新文章")
    public Mono<Result<Void>> updateArticle(@Valid @RequestBody ArticleUpdateDTO dto) {
        return Mono.deferContextual(context -> permissionChecker
            .hasAnyRole(UserContext.getUserId(context), new String[] { "admin" })
            .defaultIfEmpty(false)
            .flatMap(isAdmin -> articleService.updateArticle(dto, isAdmin)
                .map(ignored -> Result.<Void>success())
                .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_USER)))));
    }

    /** 按ID删除文章，需管理员或作者本人权限 */
    @DeleteMapping("/{id}")
    @Operation(summary = "删除文章", description = "根据ID删除文章")
    @RequirePermission(roles = {
        "admin" }, allowSelf = true, businessType = BusinessType.ARTICLE, paramSource = ParamSource.PATH_SINGLE,
        paramName = "id")
    @ArticleSync(action = SyncAction.DELETE, esSync = true, vectorSync = true, description = "删除了1篇文章")
    @ApiLog("删除文章")
    public Mono<Result<Void>> deleteArticle(@PathVariable Long id) {
        return articleService.deleteArticle(id).thenReturn(Result.<Void>success());
    }

    /** 按逗号分隔的ID列表批量删除文章，仅管理员可用 */
    @DeleteMapping("/batch/{ids}")
    @Operation(summary = "批量删除文章", description = "根据ID数组批量删除文章，多个ID用英文逗号分隔")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.ARTICLE, paramSource = ParamSource.PATH_SINGLE,
        paramName = "ids")
    @ArticleSync(action = SyncAction.DELETE, esSync = true, vectorSync = true, description = "批量删除文章")
    @ApiLog("批量删除文章")
    public Mono<Result<Void>> deleteArticles(@PathVariable String ids) {
        List<Long> idList = Arrays.stream(ids.split(","))
            .map(String::trim)
            .filter(s -> !s.isEmpty())
            .map(Long::valueOf)
            .toList();
        return articleService.deleteArticles(idList).thenReturn(Result.<Void>success());
    }

    /** 将指定文章状态改为已发布，仅管理员可用 */
    @PutMapping("/publish/{id}")
    @Operation(summary = "发布文章", description = "将文章状态修改为发布")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.ARTICLE, paramSource = ParamSource.PATH_SINGLE,
        paramName = "id")
    @ArticleSync(action = SyncAction.PUBLISH, esSync = true, vectorSync = true, description = "发布了1篇文章")
    @ApiLog("发布文章")
    public Mono<Result<Void>> publishArticle(@PathVariable Long id) {
        return articleService.publishArticle(id).thenReturn(Result.<Void>success());
    }

    /** 将指定文章阅读量加一并触发浏览日志与下游同步 */
    @PutMapping("/view/{id}")
    @Operation(summary = "增加文章阅读量",
        description = "将指定文章的阅读量加一并写入浏览日志，同时触发下游服务的浏览数据同步；同一用户重复调用会重复累加")
    @ArticleSync(action = SyncAction.VIEW, description = "浏览了1篇文章")
    @ApiLog("增加文章阅读量")
    public Mono<Result<Void>> addViewArticle(@PathVariable Long id) {
        return articleService.addViewArticle(id).thenReturn(Result.<Void>success());
    }

    /** 分页返回所有未发布文章（含分类信息），仅管理员可用 */
    @GetMapping("/unpublished/list")
    @Operation(summary = "获取所有未发布文章", description = "返回所有未发布的文章，支持分页")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.ARTICLE)
    @ApiLog("获取未发布文章列表")
    public Mono<Result<PageVO<ArticleWithCategoryVO>>> getUnpublishedArticles(
        @RequestParam(defaultValue = "1") int page,
        @RequestParam(defaultValue = "10") int size) {
        return articleService.listUnpublishedArticlesWithCategory(page, size)
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords())));
    }

    /** 内部接口，按ID列表批量返回文章详情（含分类信息） */
    @PostMapping("/internal/batch")
    @Operation(summary = "批量查询文章（内部）", description = "根据ID列表批量查询文章，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部批量查询文章", skipMq = true)
    public Mono<Result<List<ArticleWithCategoryVO>>> getArticleByIds(@Valid @RequestBody BatchIdsDTO dto) {
        return articleService.getArticleDetailsByIds(dto.getIds()).map(Result::success);
    }

    /** 内部接口，按标题模糊搜索并返回文章详情列表 */
    @GetMapping("/internal/by-title")
    @Operation(summary = "根据标题模糊搜索文章（内部）", description = "根据标题模糊搜索，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部搜索文章", skipMq = true)
    public Mono<Result<List<ArticleWithCategoryVO>>> getArticlesByTitle(@RequestParam String title) {
        return articleService.getArticleDetailsByTitle(title).map(Result::success);
    }

    /** 批量查询指定文章的统计信息 */
    @PostMapping("/internal/stats/batch")
    @Operation(summary = "批量查询文章统计数据（内部）", description = "一次返回阅读量、点赞、收藏、粉丝与评论评分，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部批量查询文章统计", skipMq = true)
    public Mono<Result<ArticleStatsBatchVO>> getArticleStatsBatch(
        @Valid @RequestBody ArticleStatsBatchDTO dto) {
        return articleStatsService.getStatsBatch(dto.getIds(), dto.getAuthorIds())
            .map(Result::success);
    }

    // ==================== 统计接口 ====================

    /** 查询全部文章的总浏览量 */
    @GetMapping("/internal/statistics/total-views")
    @Operation(summary = "获取文章总阅读量（内部）", description = "获取所有文章的总阅读量，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取文章总阅读量", skipMq = true)
    public Mono<Result<Integer>> getTotalViews() {
        return articleService.getTotalViews().map(Result::success);
    }

    /** 内部接口，返回文章总数 */
    @GetMapping("/internal/statistics/total")
    @Operation(summary = "获取文章总数（内部）", description = "获取文章总数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取文章总数", skipMq = true)
    public Mono<Result<Long>> getTotalArticles() {
        return articleService.getTotalArticles().map(Result::success);
    }

    /** 内部接口，返回有过发文行为的活跃作者数 */
    @GetMapping("/internal/statistics/active-authors")
    @Operation(summary = "获取活跃作者数（内部）", description = "获取活跃作者数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取活跃作者数", skipMq = true)
    public Mono<Result<Long>> getActiveAuthors() {
        return articleService.getActiveAuthors().map(Result::success);
    }

    /** 内部接口，返回文章的平均阅读量 */
    @GetMapping("/internal/statistics/average-views")
    @Operation(summary = "获取平均阅读量（内部）", description = "获取平均阅读量，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取平均阅读量", skipMq = true)
    public Mono<Result<Double>> getAverageViews() {
        return articleService.getAverageViews().map(Result::success);
    }

    /** 内部接口，返回导出Excel所需的全部文章数据 */
    @GetMapping("/internal/statistics/excel-export")
    @Operation(summary = "获取导出Excel所需文章数据（内部）", description = "获取导出Excel所需文章数据，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取导出Excel数据", skipMq = true)
    public Mono<Result<List<ArticleExportVO>>> getArticlesForExcelExport() {
        return articleService.getArticlesForExcelExport().map(Result::success);
    }

    /** 内部接口，返回按阅读量降序排列的Top10文章 */
    @GetMapping("/internal/statistics/top10")
    @Operation(summary = "获取Top10文章（内部）", description = "获取Top10文章（按阅读量降序），供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Top10文章", skipMq = true)
    public Mono<Result<List<ArticleSyncVO>>> getTop10Articles() {
        return articleService.getTop10Articles().map(Result::success);
    }

    /** 内部接口，返回按子分类统计的文章数量分布 */
    @GetMapping("/internal/statistics/category-count")
    @Operation(summary = "获取按子分类统计的文章数量（内部）", description = "获取按子分类统计的文章数量，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取分类文章数量统计", skipMq = true)
    public Mono<Result<List<CategoryArticleCountVO>>> getCategoryArticleCount() {
        return articleService.getCategoryArticleCount().map(Result::success);
    }

    /** 内部接口，返回全部月份的月度文章发布数量统计 */
    @GetMapping("/internal/statistics/monthly-publish-count")
    @Operation(summary = "获取全部月份文章发布数量统计（内部）", description = "获取全部月份文章发布数量统计，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取月度发布数量统计", skipMq = true)
    public Mono<Result<List<MonthlyPublishCountVO>>> getMonthlyPublishCount() {
        return articleService.getMonthlyPublishCount().map(Result::success);
    }

    /** 内部接口，返回指定用户已发布文章的数量与总阅读量 */
    @GetMapping("/internal/statistics/user/{userId}")
    @Operation(summary = "获取用户文章统计（内部）", description = "返回指定用户已发布文章的数量与总阅读量，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户文章统计", skipMq = true)
    public Mono<Result<UserArticleStatsVO>> getUserArticleStats(@PathVariable Long userId) {
        return articleService.getUserArticleStats(userId).map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回文章表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/neo4j-sync")
    @Operation(summary = "获取文章表数据用于Neo4j同步（内部）", description = "获取文章表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步文章数据", skipMq = true)
    public Mono<Result<List<ArticleSyncVO>>> getNeo4jSyncArticles(
        @RequestParam(required = false) String updatedAfter) {
        return articleService.getNeo4jSyncArticles(updatedAfter).map(Result::success);
    }

    /** 按 ID 查询文章详情 */
    private Mono<Result<ArticleWithCategoryVO>> findArticleDetail(Long id) {
        return articleService.getArticleDetail(id)
            .map(Result::success)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_ARTICLE)));
    }

}
