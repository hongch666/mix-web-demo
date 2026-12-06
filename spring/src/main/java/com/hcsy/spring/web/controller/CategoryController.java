package com.hcsy.spring.web.controller;

import java.util.Arrays;
import java.util.List;

import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.hcsy.spring.application.service.CategoryReferenceService;
import com.hcsy.spring.application.service.CategoryService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.ParamSource;
import com.hcsy.spring.common.constants.SyncChangeType;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.Result;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.dto.CategoryCreateDTO;
import com.hcsy.spring.entity.dto.CategoryUpdateDTO;
import com.hcsy.spring.entity.dto.SubCategoryCreateDTO;
import com.hcsy.spring.entity.dto.SubCategoryUpdateDTO;
import com.hcsy.spring.entity.vo.CategoryReferenceVO;
import com.hcsy.spring.entity.vo.CategorySyncVO;
import com.hcsy.spring.entity.vo.CategoryVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.entity.vo.SubCategorySyncVO;
import com.hcsy.spring.entity.vo.SubCategoryVO;
import com.hcsy.spring.entity.vo.SubCategoryWithParentVO;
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
 * 分类控制器，聚合 /category 下的分类与子分类增删改查、层级分页查询及Neo4j同步数据接口
 */
@RestController
@RequestMapping("/category")
@RequiredArgsConstructor
@Tag(name = "分类模块", description = "文章分类管理相关API，包括分类增删改查、子分类管理、层级查询等")
public class CategoryController {

    private final CategoryService categoryService;
    private final CategoryReferenceService categoryReferenceService;

    /** 管理员新增文章分类并返回新分类ID，结果同步Neo4j图谱与数仓 */
    @Operation(summary = "新增分类", description = "管理员新增文章分类，分类信息同步写入 Neo4j 图谱并记录操作日志")
    @PostMapping()
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.CATEGORY, paramSource = ParamSource.BODY,
        paramName = "id")
    @DataSync(resource = SyncResource.CATEGORY, changeType = SyncChangeType.INSERT, description = "新增分类后同步图谱与数仓")
    @ApiLog("新增分类")
    public Mono<Result<Long>> addCategory(@Validated @RequestBody CategoryCreateDTO dto) {
        return categoryService.addCategory(dto).map(Result::success);
    }

    /** 管理员修改指定分类信息，结果同步Neo4j图谱与数仓 */
    @Operation(summary = "修改分类", description = "管理员修改文章分类信息，修改结果同步更新 Neo4j 图谱并记录操作日志")
    @PutMapping()
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.CATEGORY, paramSource = ParamSource.BODY,
        paramName = "id")
    @DataSync(resource = SyncResource.CATEGORY, changeType = SyncChangeType.UPDATE, description = "修改分类后同步图谱与数仓")
    @ApiLog("修改分类")
    public Mono<Result<Void>> updateCategory(@Validated @RequestBody CategoryUpdateDTO dto) {
        return categoryService.updateCategory(dto).thenReturn(Result.<Void>success());
    }

    /** 管理员删除指定分类并级联删除其下子分类，同时同步删除图谱节点 */
    @Operation(summary = "删除分类（级联删除子分类）", description = "管理员删除指定分类，级联删除其下所有子分类，并同步删除 Neo4j 图谱中的对应节点")
    @DeleteMapping("/{id}")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.CATEGORY, paramSource = ParamSource.PATH_SINGLE,
        paramName = "id")
    @DataSync(resource = SyncResource.CATEGORY, changeType = SyncChangeType.DELETE, description = "删除分类后同步图谱与数仓")
    @ApiLog("删除分类")
    public Mono<Result<Void>> deleteCategory(@PathVariable Long id) {
        return categoryService.deleteCategory(id).thenReturn(Result.<Void>success());
    }

    /** 管理员按逗号分隔的ID列表批量删除分类，逐个级联删除子分类并同步图谱 */
    @Operation(summary = "批量删除分类（级联删除子分类）", description = "管理员按逗号分隔的ID列表批量删除分类，逐个级联删除子分类，并同步删除 Neo4j 图谱节点")
    @DeleteMapping("/batch/{ids}")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.CATEGORY, paramSource = ParamSource.PATH_SINGLE,
        paramName = "ids")
    @DataSync(resource = SyncResource.CATEGORY, changeType = SyncChangeType.DELETE, description = "批量删除分类后同步图谱与数仓")
    @ApiLog("批量删除分类")
    public Mono<Result<Void>> deleteCategories(@PathVariable String ids) {
        List<Long> idList = Arrays.stream(ids.split(","))
            .map(String::trim)
            .filter(s -> !s.isEmpty())
            .map(Long::valueOf)
            .toList();
        return categoryService.deleteCategories(idList).thenReturn(Result.<Void>success());
    }

    /** 管理员在指定分类下新增子分类并返回新子分类ID，结果同步图谱与数仓 */
    @Operation(summary = "新增子分类", description = "管理员在指定分类下新增子分类，同步写入 Neo4j 图谱并记录操作日志")
    @PostMapping("/sub")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.SUB_CATEGORY, paramSource = ParamSource.BODY,
        paramName = "id")
    @DataSync(resource = SyncResource.SUB_CATEGORY, changeType = SyncChangeType.INSERT, description = "新增子分类后同步图谱与数仓")
    @ApiLog("新增子分类")
    public Mono<Result<Long>> addSubCategory(@Validated @RequestBody SubCategoryCreateDTO dto) {
        return categoryService.addSubCategory(dto).map(Result::success);
    }

    /** 管理员修改指定子分类信息，结果同步图谱与数仓 */
    @Operation(summary = "修改子分类", description = "管理员修改指定子分类信息，修改结果同步更新 Neo4j 图谱并记录操作日志")
    @PutMapping("/sub")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.SUB_CATEGORY, paramSource = ParamSource.BODY,
        paramName = "id")
    @DataSync(resource = SyncResource.SUB_CATEGORY, changeType = SyncChangeType.UPDATE, description = "修改子分类后同步图谱与数仓")
    @ApiLog("修改子分类")
    public Mono<Result<Void>> updateSubCategory(@Validated @RequestBody SubCategoryUpdateDTO dto) {
        return categoryService.updateSubCategory(dto).thenReturn(Result.<Void>success());
    }

    /** 管理员删除指定子分类并同步删除图谱节点 */
    @Operation(summary = "删除子分类", description = "管理员删除指定子分类，并同步删除 Neo4j 图谱中的对应节点")
    @DeleteMapping("/sub/{id}")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.SUB_CATEGORY,
        paramSource = ParamSource.PATH_SINGLE,
        paramName = "id")
    @DataSync(resource = SyncResource.SUB_CATEGORY, changeType = SyncChangeType.DELETE, description = "删除子分类后同步图谱与数仓")
    @ApiLog("删除子分类")
    public Mono<Result<Void>> deleteSubCategory(@PathVariable Long id) {
        return categoryService.deleteSubCategory(id).thenReturn(Result.<Void>success());
    }

    /** 管理员按逗号分隔的ID列表批量删除子分类并同步图谱 */
    @Operation(summary = "批量删除子分类", description = "管理员按逗号分隔的ID列表批量删除子分类，并同步删除 Neo4j 图谱节点")
    @DeleteMapping("/sub/batch/{ids}")
    @RequirePermission(roles = { "admin" }, businessType = BusinessType.SUB_CATEGORY,
        paramSource = ParamSource.PATH_SINGLE,
        paramName = "ids")
    @DataSync(resource = SyncResource.SUB_CATEGORY, changeType = SyncChangeType.DELETE, description = "批量删除子分类后同步图谱与数仓")
    @ApiLog("批量删除子分类")
    public Mono<Result<Void>> deleteSubCategories(@PathVariable String ids) {
        List<Long> idList = Arrays.stream(ids.split(","))
            .map(String::trim)
            .filter(s -> !s.isEmpty())
            .map(Long::valueOf)
            .toList();
        return categoryService.deleteSubCategories(idList).thenReturn(Result.<Void>success());
    }

    /** 分页返回分类列表及各分类下子分类的层级结构信息 */
    @Operation(summary = "分页查询分类（含子分类信息）", description = "按页码与每页大小分页查询分类列表，返回分类及其子分类的层级结构信息")
    @GetMapping("/list")
    @ApiLog("分页查询分类")
    public Mono<Result<PageVO<CategoryVO>>> pageCategory(@RequestParam(defaultValue = "1") int page,
        @RequestParam(defaultValue = "10") int size) {
        return categoryService.pageCategory(page, size)
            .map(result -> Result.success(new PageVO<>(result.getTotal(), result.getRecords())));
    }

    /** 按ID返回分类详情及子分类层级信息，不存在时返回404 */
    @Operation(summary = "根据ID查询分类（含子分类信息）", description = "根据分类ID查询单个分类详情，返回分类及其子分类的层级结构信息，不存在时返回404")
    @ApiErrorCode(code = "404", description = "分类不存在")
    @GetMapping("/{id}")
    @ApiLog("根据ID查询分类")
    public Mono<Result<CategoryVO>> getCategoryById(@PathVariable Long id) {
        return categoryService.getCategoryById(id)
            .map(Result::success)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_CATEGORY)));
    }

    /** 内部接口，按ID列表批量返回分类信息 */
    @PostMapping("/internal/batch")
    @Operation(summary = "批量查询分类（内部）", description = "根据ID列表批量查询分类，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部批量查询分类", skipMq = true)
    public Mono<Result<List<CategoryVO>>> getCategoryByIds(@Valid @RequestBody BatchIdsDTO dto) {
        return categoryService.listByIds(dto.getIds())
            .map(category -> {
                CategoryVO vo = new CategoryVO();
                org.springframework.beans.BeanUtils.copyProperties(category, vo);
                return vo;
            })
            .collectList()
            .map(Result::success);
    }

    /** 内部接口，按ID列表批量返回子分类信息 */
    @PostMapping("/internal/sub/batch")
    @Operation(summary = "批量查询子分类（内部）", description = "根据ID列表批量查询子分类，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部批量查询子分类", skipMq = true)
    public Mono<Result<List<SubCategoryVO>>> getSubCategoryByIds(@Valid @RequestBody BatchIdsDTO dto) {
        return categoryService.listSubCategoriesByIds(dto.getIds())
            .map(sub -> {
                SubCategoryVO vo = new SubCategoryVO();
                org.springframework.beans.BeanUtils.copyProperties(sub, vo);
                return vo;
            })
            .collectList()
            .map(Result::success);
    }

    /** 内部接口，不分页返回全部分类列表 */
    @GetMapping("/internal/all")
    @Operation(summary = "获取所有分类（内部）", description = "获取所有分类列表，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取所有分类", skipMq = true)
    public Mono<Result<List<CategoryVO>>> getAllCategories() {
        return categoryService.listAllCategories()
            .map(category -> {
                CategoryVO vo = new CategoryVO();
                org.springframework.beans.BeanUtils.copyProperties(category, vo);
                return vo;
            })
            .collectList()
            .map(Result::success);
    }

    /** 内部接口，返回所有子分类及其父分类名称的层级信息 */
    @GetMapping("/internal/sub/with-parent")
    @Operation(summary = "获取子分类及其父分类信息（内部）", description = "获取所有子分类及对应的父分类名称，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部获取子分类及父分类信息", skipMq = true)
    public Mono<Result<List<SubCategoryWithParentVO>>> getSubcategoriesWithParent() {
        return categoryService.listAllSubCategoriesWithParent()
            .collectList()
            .map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回分类表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/neo4j-sync")
    @Operation(summary = "获取分类表数据用于Neo4j同步（内部）", description = "获取分类表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步分类数据", skipMq = true)
    public Mono<Result<List<CategorySyncVO>>> getNeo4jSyncCategories(
        @RequestParam(required = false) String updatedAfter) {
        return categoryService.getNeo4jSyncCategories(updatedAfter).map(Result::success);
    }

    /** 内部接口，按 updatedAfter 增量返回子分类表数据供 FastAPI 同步 Neo4j */
    @GetMapping("/internal/sub/neo4j-sync")
    @Operation(summary = "获取子分类表数据用于Neo4j同步（内部）", description = "获取子分类表数据，支持增量同步，供FastAPI同步Neo4j使用")
    @RequireInternalToken
    @ApiLog(value = "内部获取Neo4j同步子分类数据", skipMq = true)
    public Mono<Result<List<SubCategorySyncVO>>> getNeo4jSyncSubCategories(
        @RequestParam(required = false) String updatedAfter) {
        return categoryService.getNeo4jSyncSubCategories(updatedAfter).map(Result::success);
    }

    /** 内部接口，按子分类ID返回权威参考文本，供内部服务远程调用 */
    @GetMapping("/internal/reference/sub/{sub_category_id}")
    @Operation(summary = "根据子分类ID获取权威参考文本（内部）", description = "按子分类ID查询权威参考文本，不存在时返回空数据，供内部服务远程调用")
    @RequireInternalToken
    @ApiLog(value = "内部查询权威参考文本", skipMq = true)
    public Mono<Result<CategoryReferenceVO>> getCategoryReferenceInternal(
        @PathVariable("sub_category_id") Long subCategoryId) {
        return categoryReferenceService.getCategoryReferenceBySubCategoryId(subCategoryId)
            .map(Result::success)
            .defaultIfEmpty(Result.<CategoryReferenceVO>success(null));
    }
}
