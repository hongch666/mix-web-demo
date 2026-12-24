package com.hcsy.spring.web.controller;

import static org.hamcrest.Matchers.equalTo;
import static org.hamcrest.Matchers.nullValue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.hcsy.spring.application.service.CategoryReferenceService;
import com.hcsy.spring.application.service.CategoryService;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.po.Category;
import com.hcsy.spring.entity.po.SubCategory;
import com.hcsy.spring.entity.vo.CategoryReferenceVO;
import com.hcsy.spring.entity.vo.CategorySyncVO;
import com.hcsy.spring.entity.vo.CategoryVO;
import com.hcsy.spring.entity.vo.SubCategorySyncVO;
import com.hcsy.spring.entity.vo.SubCategoryWithParentVO;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

@WebFluxTest(controllers = CategoryController.class)
@Import(JacksonConfig.class)
class CategoryControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private SimpleLogger simpleLogger;

    @MockBean
    private CategoryService categoryService;
    @MockBean
    private CategoryReferenceService categoryReferenceService;

    @Test
    @DisplayName("新增分类返回 ID，缺少名称时校验失败返回 HTTP 400 且不调用服务")
    void addCategoryReturnsIdAndValidatesName() {
        when(categoryService.addCategory(any())).thenReturn(Mono.just(7L));

        client.post().uri("/category").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"name\":\"技术\"}").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.data").value(equalTo(7));

        client.post().uri("/category").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{}").exchange()
            .expectStatus().isBadRequest().expectBody().jsonPath("$.code").value(equalTo(400));

        verify(categoryService, times(1)).addCategory(any());
    }

    @Test
    @DisplayName("修改与删除分类返回成功，批量 ID 字符串解析为 Long 列表")
    void updateAndDeleteCategoryReturnSuccess() {
        when(categoryService.updateCategory(any())).thenReturn(Mono.empty());
        when(categoryService.deleteCategory(1L)).thenReturn(Mono.empty());
        when(categoryService.deleteCategories(List.of(1L, 2L))).thenReturn(Mono.empty());

        client.put().uri("/category").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"id\":1,\"name\":\"技术\"}").exchange().expectStatus().isOk();
        client.delete().uri("/category/1").exchange().expectStatus().isOk();
        client.delete().uri("/category/batch/1,2").exchange().expectStatus().isOk();

        verify(categoryService).deleteCategories(List.of(1L, 2L));
    }

    @Test
    @DisplayName("子分类增删改走 HTTP 校验并正确解析批量 ID")
    void subCategoryWriteEndpointsValidateAndReturnSuccess() {
        when(categoryService.addSubCategory(any())).thenReturn(Mono.just(9L));
        when(categoryService.updateSubCategory(any())).thenReturn(Mono.empty());
        when(categoryService.deleteSubCategory(3L)).thenReturn(Mono.empty());
        when(categoryService.deleteSubCategories(List.of(3L, 4L))).thenReturn(Mono.empty());

        client.post().uri("/category/sub").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"name\":\"子类\",\"category_id\":1}").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.data").value(equalTo(9));
        client.put().uri("/category/sub").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"id\":3,\"name\":\"子类\",\"category_id\":1}").exchange()
            .expectStatus().isOk();
        client.delete().uri("/category/sub/3").exchange().expectStatus().isOk();
        client.delete().uri("/category/sub/batch/3,4").exchange().expectStatus().isOk();

        client.post().uri("/category/sub").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"name\":\"子类\"}").exchange()
            .expectStatus().isBadRequest();

        verify(categoryService).deleteSubCategories(List.of(3L, 4L));
    }

    @Test
    @DisplayName("分页查询分类与按 ID 查询存在和缺失分支返回对应 HTTP 结果")
    void pageAndDetailEndpointsReturnResults() {
        PageDTO<CategoryVO> page = new PageDTO<>();
        page.setTotal(5L);
        page.setRecords(List.of(new CategoryVO()));
        when(categoryService.pageCategory(1, 10)).thenReturn(Mono.just(page));
        when(categoryService.getCategoryById(1L)).thenReturn(Mono.just(new CategoryVO()));
        when(categoryService.getCategoryById(2L)).thenReturn(Mono.empty());

        client.get().uri("/category/list").exchange().expectStatus().isOk()
            .expectBody().jsonPath("$.data.total").value(equalTo(5)).jsonPath("$.data.list.length()").value(equalTo(1));
        client.get().uri("/category/1").exchange().expectStatus().isOk().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.get().uri("/category/2").exchange().expectStatus().isNotFound().expectBody().jsonPath("$.code")
            .value(equalTo(404));
    }

    @Test
    @DisplayName("内部批量查询分类与子分类返回映射后的 VO 列表")
    void internalBatchQueriesReturnLists() {
        Category category = new Category();
        category.setId(1L);
        SubCategory subCategory = new SubCategory();
        subCategory.setId(2L);
        when(categoryService.listByIds(List.of(1L, 2L))).thenReturn(Flux.just(category));
        when(categoryService.listSubCategoriesByIds(List.of(1L, 2L))).thenReturn(Flux.just(subCategory));
        when(categoryService.listAllCategories()).thenReturn(Flux.just(category));

        client.post().uri("/category/internal/batch").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"ids\":[1,2]}").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.post().uri("/category/internal/sub/batch").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"ids\":[1,2]}").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/category/internal/all").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.data.length()").value(equalTo(1));
    }

    @Test
    @DisplayName("内部层级、同步与参考文本查询接口返回对应数据或空值")
    void internalHierarchyAndReferenceEndpointsReturnData() {
        when(categoryService.listAllSubCategoriesWithParent()).thenReturn(Flux.just(new SubCategoryWithParentVO()));
        when(categoryService.getNeo4jSyncCategories("2026-01-01")).thenReturn(Mono.just(List.of(new CategorySyncVO())));
        when(categoryService.getNeo4jSyncSubCategories("2026-01-01"))
            .thenReturn(Mono.just(List.of(new SubCategorySyncVO())));
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(1L))
            .thenReturn(Mono.just(new CategoryReferenceVO()));
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(2L)).thenReturn(Mono.empty());

        client.get().uri("/category/internal/sub/with-parent").exchange().expectBody().jsonPath("$.data.length()")
            .value(equalTo(1));
        client.get().uri("/category/internal/neo4j-sync?updatedAfter=2026-01-01").exchange()
            .expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/category/internal/sub/neo4j-sync?updatedAfter=2026-01-01").exchange()
            .expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/category/internal/reference/sub/1").exchange().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.get().uri("/category/internal/reference/sub/2").exchange().expectBody().jsonPath("$.data")
            .value(nullValue());
    }
}
