package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.CategoryReferenceService;
import com.hcsy.spring.application.service.CategoryService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.dto.CategoryCreateDTO;
import com.hcsy.spring.entity.dto.CategoryUpdateDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.dto.SubCategoryCreateDTO;
import com.hcsy.spring.entity.dto.SubCategoryUpdateDTO;
import com.hcsy.spring.entity.po.Category;
import com.hcsy.spring.entity.po.SubCategory;
import com.hcsy.spring.entity.vo.CategoryReferenceVO;
import com.hcsy.spring.entity.vo.CategorySyncVO;
import com.hcsy.spring.entity.vo.CategoryVO;
import com.hcsy.spring.entity.vo.SubCategorySyncVO;
import com.hcsy.spring.entity.vo.SubCategoryVO;
import com.hcsy.spring.entity.vo.SubCategoryWithParentVO;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class CategoryControllerTest {

    @Mock
    private CategoryService categoryService;
    @Mock
    private CategoryReferenceService categoryReferenceService;
    @InjectMocks
    private CategoryController controller;

    @Test
    @DisplayName("新增分类返回新分类ID")
    void addCategoryReturnsId() {
        when(categoryService.addCategory(any(CategoryCreateDTO.class))).thenReturn(Mono.just(7L));

        StepVerifier.create(controller.addCategory(new CategoryCreateDTO()))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                assertThat(result.getData()).isEqualTo(7L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("修改与删除分类返回成功结果")
    void updateAndDeleteCategoryReturnSuccess() {
        when(categoryService.updateCategory(any(CategoryUpdateDTO.class))).thenReturn(Mono.empty());
        when(categoryService.deleteCategory(1L)).thenReturn(Mono.empty());
        when(categoryService.deleteCategories(List.of(1L, 2L))).thenReturn(Mono.empty());

        StepVerifier.create(controller.updateCategory(new CategoryUpdateDTO()))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.deleteCategory(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.deleteCategories("1, 2,,"))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        verify(categoryService).deleteCategories(List.of(1L, 2L));
    }

    @Test
    @DisplayName("子分类增删改返回成功结果并正确解析批量ID")
    void subCategoryWriteEndpointsReturnSuccess() {
        when(categoryService.addSubCategory(any(SubCategoryCreateDTO.class))).thenReturn(Mono.just(9L));
        when(categoryService.updateSubCategory(any(SubCategoryUpdateDTO.class))).thenReturn(Mono.empty());
        when(categoryService.deleteSubCategory(3L)).thenReturn(Mono.empty());
        when(categoryService.deleteSubCategories(List.of(3L, 4L))).thenReturn(Mono.empty());

        StepVerifier.create(controller.addSubCategory(new SubCategoryCreateDTO()))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(9L))
            .verifyComplete();
        StepVerifier.create(controller.updateSubCategory(new SubCategoryUpdateDTO()))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.deleteSubCategory(3L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.deleteSubCategories("3,4,"))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        verify(categoryService).deleteSubCategories(List.of(3L, 4L));
    }

    @Test
    @DisplayName("分页查询分类返回分页结果")
    void pageCategoryReturnsPage() {
        PageDTO<CategoryVO> page = new PageDTO<>();
        page.setTotal(5L);
        page.setRecords(List.of(new CategoryVO()));
        when(categoryService.pageCategory(1, 10)).thenReturn(Mono.just(page));

        StepVerifier.create(controller.pageCategory(1, 10))
            .assertNext(result -> {
                assertThat(result.getData().getTotal()).isEqualTo(5L);
                assertThat(result.getData().getList()).hasSize(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("按ID查询分类存在时返回分类")
    void getCategoryByIdReturnsCategory() {
        when(categoryService.getCategoryById(1L)).thenReturn(Mono.just(new CategoryVO()));

        StepVerifier.create(controller.getCategoryById(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("按ID查询分类不存在时返回404错误")
    void getCategoryByIdReturnsNotFound() {
        when(categoryService.getCategoryById(2L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.getCategoryById(2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("内部批量查询分类与子分类返回映射后的列表")
    void internalBatchQueriesMapEntities() {
        BatchIdsDTO dto = new BatchIdsDTO(List.of(1L, 2L));
        Category category = new Category();
        category.setId(1L);
        SubCategory subCategory = new SubCategory();
        subCategory.setId(2L);
        when(categoryService.listByIds(List.of(1L, 2L))).thenReturn(Flux.just(category));
        when(categoryService.listSubCategoriesByIds(List.of(1L, 2L))).thenReturn(Flux.just(subCategory));
        when(categoryService.listAllCategories()).thenReturn(Flux.just(category));

        StepVerifier.create(controller.getCategoryByIds(dto))
            .assertNext(result -> assertThat(result.getData()).extracting(CategoryVO::getId).containsExactly(1L))
            .verifyComplete();
        StepVerifier.create(controller.getSubCategoryByIds(dto))
            .assertNext(result -> assertThat(result.getData()).extracting(SubCategoryVO::getId)
                .containsExactly(2L))
            .verifyComplete();
        StepVerifier.create(controller.getAllCategories())
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部层级与增量同步接口返回对应列表")
    void internalHierarchyAndSyncEndpointsReturnData() {
        when(categoryService.listAllSubCategoriesWithParent())
            .thenReturn(Flux.just(new SubCategoryWithParentVO()));
        when(categoryService.getNeo4jSyncCategories("2026-01-01"))
            .thenReturn(Mono.just(List.of(new CategorySyncVO())));
        when(categoryService.getNeo4jSyncSubCategories("2026-01-01"))
            .thenReturn(Mono.just(List.of(new SubCategorySyncVO())));

        StepVerifier.create(controller.getSubcategoriesWithParent())
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getNeo4jSyncCategories("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getNeo4jSyncSubCategories("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部查询权威参考文本存在与缺失分别返回数据与空结果")
    void internalCategoryReferenceHandlesPresentAndMissing() {
        CategoryReferenceVO vo = new CategoryReferenceVO();
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(1L)).thenReturn(Mono.just(vo));
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(2L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.getCategoryReferenceInternal(1L))
            .assertNext(result -> assertThat(result.getData()).isSameAs(vo))
            .verifyComplete();
        StepVerifier.create(controller.getCategoryReferenceInternal(2L))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                assertThat(result.getData()).isNull();
            })
            .verifyComplete();
    }
}
