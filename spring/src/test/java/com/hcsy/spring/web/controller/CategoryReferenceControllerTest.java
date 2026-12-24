package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.equalTo;
import static org.hamcrest.Matchers.nullValue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.hcsy.spring.application.service.CategoryReferenceService;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.entity.dto.CategoryReferenceCreateDTO;
import com.hcsy.spring.entity.dto.CategoryReferenceUpdateDTO;
import com.hcsy.spring.entity.vo.CategoryReferenceVO;

import reactor.core.publisher.Mono;

@WebFluxTest(controllers = CategoryReferenceController.class)
class CategoryReferenceControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private CategoryReferenceService categoryReferenceService;

    @MockBean
    private SimpleLogger simpleLogger;

    @Test
    @DisplayName("创建权威参考文本：HTTP 下划线请求体绑定为驼峰 DTO 并返回成功")
    void addCategoryReferenceBindsSnakeCaseBodyAndReturnsSuccess() {
        when(categoryReferenceService.addCategoryReference(any())).thenReturn(Mono.just(1L));

        client.post().uri("/category/reference")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"sub_category_id\": 7, \"type\": \"link\", \"link\": \"https://example.com/doc\"}")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));

        ArgumentCaptor<CategoryReferenceCreateDTO> captor = ArgumentCaptor.forClass(CategoryReferenceCreateDTO.class);
        verify(categoryReferenceService).addCategoryReference(captor.capture());
        assertThat(captor.getValue().getSubCategoryId()).isEqualTo(7L);
        assertThat(captor.getValue().getType()).isEqualTo("link");
    }

    @Test
    @DisplayName("创建权威参考文本：缺少子分类ID时由参数校验返回 HTTP 400 且不调用服务")
    void addCategoryReferenceReturnsBadRequestWhenSubCategoryMissing() {
        client.post().uri("/category/reference")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"type\": \"link\"}")
            .exchange()
            .expectStatus().isBadRequest()
            .expectBody()
            .jsonPath("$.code").value(equalTo(400));

        verifyNoInteractions(categoryReferenceService);
    }

    @Test
    @DisplayName("创建权威参考文本：类型不在 link/pdf 白名单时返回 HTTP 400")
    void addCategoryReferenceReturnsBadRequestWhenTypeInvalid() {
        client.post().uri("/category/reference")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"sub_category_id\": 7, \"type\": \"ftp\"}")
            .exchange()
            .expectStatus().isBadRequest();

        verifyNoInteractions(categoryReferenceService);
    }

    @Test
    @DisplayName("修改权威参考文本：合法 HTTP 请求返回成功")
    void updateCategoryReferenceReturnsSuccess() {
        when(categoryReferenceService.updateCategoryReference(any())).thenReturn(Mono.empty());

        client.put().uri("/category/reference")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"sub_category_id\": 7, \"type\": \"pdf\", \"pdf\": \"https://example.com/a.pdf\"}")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));

        ArgumentCaptor<CategoryReferenceUpdateDTO> captor = ArgumentCaptor.forClass(CategoryReferenceUpdateDTO.class);
        verify(categoryReferenceService).updateCategoryReference(captor.capture());
        assertThat(captor.getValue().getSubCategoryId()).isEqualTo(7L);
        assertThat(captor.getValue().getPdf()).isEqualTo("https://example.com/a.pdf");
    }

    @Test
    @DisplayName("删除权威参考文本：路径参数绑定下划线名称并返回成功")
    void deleteCategoryReferenceBindsSnakeCasePathVariable() {
        when(categoryReferenceService.deleteCategoryReference(7L)).thenReturn(Mono.empty());

        client.delete().uri("/category/reference/sub/7")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));

        verify(categoryReferenceService).deleteCategoryReference(7L);
    }

    @Test
    @DisplayName("查询权威参考文本：存在时返回下划线字段响应")
    void getCategoryReferenceReturnsContent() {
        CategoryReferenceVO vo = new CategoryReferenceVO(5L, 7L, "link", "https://example.com", null);
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(7L)).thenReturn(Mono.just(vo));

        client.get().uri("/category/reference/sub/7")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200))
            .jsonPath("$.data.sub_category_id").value(equalTo(7))
            .jsonPath("$.data.link").value(equalTo("https://example.com"));
    }

    @Test
    @DisplayName("查询权威参考文本：不存在时返回成功且 data 为 null")
    void getCategoryReferenceReturnsEmptySuccess() {
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(2L)).thenReturn(Mono.empty());

        client.get().uri("/category/reference/sub/2")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200))
            .jsonPath("$.data").value(nullValue());
    }
}
