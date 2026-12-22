package com.hcsy.spring.web.controller;

import java.util.Arrays;
import java.util.List;

import org.springdoc.core.annotations.ParameterObject;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ModelAttribute;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.CommentsService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.ParamSource;
import com.hcsy.spring.common.constants.SyncChangeType;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.AiCommentsReplaceDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.dto.CommentCreateDTO;
import com.hcsy.spring.entity.dto.CommentUpdateDTO;
import com.hcsy.spring.entity.dto.CommentsQueryDTO;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.vo.AICommentsVO;
import com.hcsy.spring.entity.vo.CommentSyncVO;
import com.hcsy.spring.entity.vo.CommentsVO;
import com.hcsy.spring.entity.vo.MapDataVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.entity.vo.UserVO;
import com.hcsy.spring.web.logging.annotation.ApiLog;
import com.hcsy.spring.web.security.annotation.RequireInternalToken;
import com.hcsy.spring.web.security.annotation.RequirePermission;
import com.hcsy.spring.web.swagger.annotation.ApiErrorCode;
import com.hcsy.spring.web.sync.annotation.DataSync;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 评论控制器，聚合 /comments 下的评论增删改查、普通与AI评论分页条件查询、评论评分统计及同步数据接口
 */
@RestController
@RequestMapping("/comments")
@RequiredArgsConstructor
@Tag(name = "评论模块", description = "文章评论功能相关API，包括评论发布、回复、删除、评论列表查询等")
public class CommentsController {
    private final CommentsService commentsService;

    /** 根据创建DTO新增评论并返回新评论ID，文章或用户不存在时返回404 */
    @PostMapping
    @Operation(summary = "新增评论", description = "通过请求体创建评论信息")
    @ApiErrorCode(code = "404", description = "文章或用户不存在")
    @DataSync(resource = SyncResource.COMMENTS, changeType = SyncChangeType.INSERT, description = "新增评论后同步图谱与数仓")
    @ApiLog("新增评论")
    public Mono<Result<Long>> createComment(@Valid @RequestBody CommentCreateDTO dto) {
        return commentsService.createComment(dto).map(saved -> Result.success(saved.getId()))
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_ARTICLE_COMMENT)));
    }

    /** 根据更新DTO修改评论内容，需管理员或评论作者本人权限 */
    @PutMapping
    @Operation(summary = "修改评论", description = "通过请求体修改评论信息")
    @ApiErrorCode(code = "404", description = "评论不存在")
    @RequirePermission(roles = {
        "admin" }, allowSelf = true, businessType = BusinessType.COMMENT, paramSource = ParamSource.BODY,
        paramName = "id")
    @DataSync(resource = SyncResource.COMMENTS, changeType = SyncChangeType.UPDATE, description = "修改评论后同步图谱与数仓")
    @ApiLog("修改评论")
    public Mono<Result<Void>> updateComment(@Valid @RequestBody CommentUpdateDTO dto) {
        return commentsService.updateComment(dto)
            .map(ignored -> Result.<Void>success())
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_ARTICLE_COMMENT)));
    }

    /** 按ID删除评论，需管理员或评论作者本人权限 */
    @DeleteMapping("/{id}")
    @Operation(summary = "删除评论", description = "根据id删除评论")
    @RequirePermission(roles = {
        "admin" }, allowSelf = true, businessType = BusinessType.COMMENT, paramSource = ParamSource.PATH_SINGLE,
        paramName = "id")
    @DataSync(resource = SyncResource.COMMENTS, changeType = SyncChangeType.DELETE, description = "删除评论后同步图谱与数仓")
    @ApiLog("删除评论")
    public Mono<Result<Void>> deleteComment(@PathVariable Long id) {
        return commentsService.deleteComment(id).thenReturn(Result.<Void>success());
    }

    /** 按逗号分隔的ID列表批量删除评论 */
    @DeleteMapping("/batch/{ids}")
    @Operation(summary = "批量删除评论", description = "根据id数组批量删除评论，多个id用英文逗号分隔")
    @RequirePermission(roles = {
        "admin" }, allowSelf = true, businessType = BusinessType.COMMENT, paramSource = ParamSource.PATH_SINGLE,
        paramName = "ids")
    @DataSync(resource = SyncResource.COMMENTS, changeType = SyncChangeType.DELETE, description = "批量删除评论后同步图谱与数仓")
    @ApiLog("批量删除评论")
    public Mono<Result<Void>> deleteComments(@PathVariable String ids) {
        List<Long> idList = Arrays.stream(ids.split(","))
            .map(String::trim).filter(value -> !value.isEmpty()).map(Long::valueOf).toList();
        return commentsService.deleteComments(idList).thenReturn(Result.<Void>success());
    }

    /** 按ID返回评论详情，不存在时返回404 */
    @GetMapping("/{id}")
    @Operation(summary = "根据id查询评论",
        description = "按评论ID返回单条评论详情，包含评论内容、所属文章、评论用户与评分信息；评论不存在时返回 404")
    @ApiErrorCode(code = "404", description = "评论不存在")
    @ApiLog("根据id查询评论")
    public Mono<Result<CommentsVO>> getCommentsById(@PathVariable Long id) {
        return commentsService.getCommentDetail(id)
            .map(Result::success)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.COMMENT_ID + id)));
    }

    /** 分页返回普通用户评论列表，支持用户名与文章标题模糊筛选，仅管理员可用 */
    @GetMapping
    @Operation(summary = "获取普通评论信息", description = "分页获取普通评论信息列表，并支持用户名和文章标题模糊查询")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.COMMENT, paramSource = ParamSource.QUERY)
    @ApiLog("获取普通评论信息")
    public Mono<Result<PageVO<CommentsVO>>> listComments(@ParameterObject @ModelAttribute CommentsQueryDTO query) {
        return commentsService.listCommentsWithFilter(query.getPage(), query.getSize(), query)
            .flatMap(commentsService::listCommentDetails)
            .map(Result::success);
    }

    /** 返回可用于生成评论的 AI 作者 */
    @GetMapping("/ai/authors")
    @Operation(summary = "查询可见的 AI 评论作者")
    @RequirePermission(roles = { "admin" })
    @ApiErrorCode(code = "503", description = "AI 用户配置暂不可用")
    @ApiLog("查询 AI 评论作者")
    public Mono<Result<List<UserVO>>> listAiAuthors() {
        return commentsService.listConfiguredAiAuthors().map(Result::success);
    }

    /** 分页返回AI评论列表，支持AI类型与文章标题模糊筛选，仅管理员可用 */
    @GetMapping("/ai")
    @Operation(summary = "获取AI评论信息", description = "分页获取AI评论信息列表，并支持AI类型和文章标题模糊查询")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.COMMENT, paramSource = ParamSource.QUERY)
    @ApiErrorCode(code = "503", description = "AI 用户配置暂不可用")
    @ApiLog("获取AI评论信息")
    public Mono<Result<PageVO<CommentsVO>>> listAIComments(
        @Valid @ParameterObject @ModelAttribute CommentsQueryDTO query) {
        return commentsService.listAICommentsWithFilter(query.getPage(), query.getSize(), query)
            .flatMap(commentsService::listCommentDetails)
            .map(Result::success);
    }

    /** 分页返回指定用户发表的评论列表 */
    @GetMapping("/user/{id}")
    @Operation(summary = "根据用户id分页获取评论",
        description = "分页返回指定用户发表的评论列表，含评论内容与所属文章信息；page 从 1 开始，size 为每页条数")
    @ApiLog("根据用户id分页获取评论")
    public Mono<Result<PageVO<CommentsVO>>> listCommentsByUserId(
        @PathVariable Long id,
        @RequestParam(defaultValue = "10") int size,
        @RequestParam(defaultValue = "1") int page) {
        return commentsService.listCommentsByUserId(page, size, id)
            .flatMap(commentsService::listCommentDetails)
            .map(Result::success);
    }

    /**
     * 分页返回指定文章的评论，支持按创建时间或评分排序，排序参数非法时返回400
     * 已发布文章的评论公开可读，未发布文章的评论仅作者本人与管理员可读
     */
    @GetMapping("/article/{id}")
    @Operation(summary = "根据文章id分页获取评论",
        description = "分页返回指定文章的评论，支持按创建时间或评分排序；排序参数非法时返回 400")
    @ApiErrorCode(code = "400", description = "排序参数非法")
    @ApiErrorCode(code = "403", description = "未发布文章的评论无权查看")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.ARTICLE,
        paramSource = ParamSource.PATH_SINGLE, paramName = "id", allowPublished = true)
    @ApiLog("根据文章id分页获取评论")
    public Mono<Result<PageVO<CommentsVO>>> listCommentsByArticleId(
        @PathVariable Long id,
        @RequestParam(defaultValue = "create_time") String sortWay,
        @RequestParam(defaultValue = "10") int size,
        @RequestParam(defaultValue = "1") int page) {
        if (!"create_time".equals(sortWay) && !"star".equals(sortWay)) {
            return Mono.error(new BusinessException(HttpCode.BAD_REQUEST, Messages.SORT_WAY + sortWay));
        }
        return commentsService.listCommentsByArticleId(page, size, id, sortWay)
            .flatMap(commentsService::listCommentDetails)
            .map(Result::success);
    }

    /** 返回指定文章的全部AI评论列表，未发布文章的评论仅作者本人与管理员可读 */
    @GetMapping("/article/ai/{id}")
    @Operation(summary = "根据文章id获取AI评论",
        description = "返回指定文章下的全部 AI 评论（由 FastAPI 生成并写入），不含普通用户评论；分页列表请用 /comments/article/{id}")
    @RequirePermission(roles = { "admin" }, allowSelf = true, businessType = BusinessType.ARTICLE,
        paramSource = ParamSource.PATH_SINGLE, paramName = "id", allowPublished = true)
    @ApiErrorCode(code = "503", description = "AI 用户配置暂不可用")
    @ApiLog("根据文章id获取AI评论")
    public Mono<Result<List<AICommentsVO>>> listAICommentsByArticleId(@PathVariable Long id) {
        return commentsService.listAICommentDetailsByArticleId(id).map(Result::success);
    }

    /** 内部接口，按ID列表批量返回评论关联关系，供内部服务精确同步 Neo4j */
    @PostMapping("/internal/batch")
    @Operation(summary = "批量查询评论（内部）", description = "根据ID列表批量查询评论关联关系，供内部服务精确同步 Neo4j 使用")
    @RequireInternalToken
    @ApiLog(value = "内部批量查询评论", skipMq = true)
    public Mono<Result<List<CommentSyncVO>>> getCommentsByIds(@Valid @RequestBody BatchIdsDTO dto) {
        return commentsService.getCommentSyncByIds(dto.getIds()).map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回评论表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/neo4j-sync")
    @Operation(summary = "获取评论表数据用于Neo4j同步（内部）", description = "获取评论表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步评论数据", skipMq = true)
    public Mono<Result<List<CommentSyncVO>>> getNeo4jSyncComments(
        @RequestParam(required = false) String updatedAfter) {
        return commentsService.getNeo4jSyncComments(updatedAfter).map(Result::success);
    }

    /** 内部接口，直接保存评论实体，供内部服务远程调用 */
    @PostMapping("/internal/create")
    @Operation(summary = "创建评论（内部）", description = "创建评论，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部创建评论", skipMq = true)
    public Mono<Result<Void>> createCommentInternal(@RequestBody Comments comments) {
        return commentsService.save(comments).thenReturn(Result.<Void>success());
    }

    /** 替换指定文章的 AI 评论 */
    @PostMapping("/internal/ai/replace/{articleId}")
    @Operation(summary = "按作者替换 AI 评论（内部）")
    @RequireInternalToken
    @ApiLog(value = "内部按作者替换 AI 评论", skipMq = true)
    public Mono<Result<Void>> replaceAiComments(@PathVariable Long articleId,
        @Valid @RequestBody AiCommentsReplaceDTO dto) {
        return commentsService.replaceAiComments(articleId, dto).thenReturn(Result.<Void>success());
    }

    /** 内部接口，返回指定文章的AI评论数量 */
    @GetMapping("/internal/statistics/ai-count/{articleId}")
    @Operation(summary = "获取文章AI评论数（内部）", description = "获取文章的AI评论数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取文章AI评论数", skipMq = true)
    public Mono<Result<Long>> getAiCommentsNumByArticleId(@PathVariable Long articleId) {
        return commentsService.getAiCommentsNumByArticleId(articleId).map(Result::success);
    }

    /** 内部接口，删除指定文章的全部AI评论 */
    @PostMapping("/internal/statistics/delete-ai/{articleId}")
    @Operation(summary = "删除文章AI评论（内部）", description = "删除文章的AI评论，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部删除文章AI评论", skipMq = true)
    public Mono<Result<Void>> deleteAiCommentsByArticleId(@PathVariable Long articleId) {
        return commentsService.deleteAiCommentsByArticleId(articleId).then(Mono.just(Result.success()));
    }

    /** 内部接口，返回指定用户本月的评论趋势统计 */
    @GetMapping("/internal/statistics/monthly-trend/{userId}")
    @Operation(summary = "获取用户月度评论趋势（内部）", description = "获取用户本月评论的趋势，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户月度评论趋势", skipMq = true)
    public Mono<Result<MapDataVO>> getMonthlyCommentTrend(@PathVariable Long userId) {
        return commentsService.getMonthlyCommentTrend(userId).map(Result::success);
    }

    /** 内部接口，返回指定用户发表的评论总数 */
    @GetMapping("/internal/statistics/user/{userId}")
    @Operation(summary = "获取用户评论总数（内部）", description = "返回指定用户发表的评论总数，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取用户评论总数", skipMq = true)
    public Mono<Result<Long>> getUserTotalComments(@PathVariable Long userId) {
        return commentsService.getUserTotalComments(userId).map(Result::success);
    }

}
