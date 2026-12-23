package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.CategoryReferenceService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.entity.dto.CategoryReferenceCreateDTO;
import com.hcsy.spring.entity.dto.CategoryReferenceUpdateDTO;
import com.hcsy.spring.entity.vo.CategoryReferenceVO;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class CategoryReferenceControllerTest {

    @Mock
    private CategoryReferenceService categoryReferenceService;
    @InjectMocks
    private CategoryReferenceController controller;

    @Test
    @DisplayName("创建权威参考文本返回成功结果")
    void addCategoryReferenceReturnsSuccess() {
        when(categoryReferenceService.addCategoryReference(any()))
            .thenReturn(Mono.just(1L));

        StepVerifier.create(controller.addCategoryReference(new CategoryReferenceCreateDTO()))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("修改权威参考文本返回成功结果")
    void updateCategoryReferenceReturnsSuccess() {
        when(categoryReferenceService.updateCategoryReference(any()))
            .thenReturn(Mono.empty());

        StepVerifier.create(controller.updateCategoryReference(new CategoryReferenceUpdateDTO()))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("删除权威参考文本返回成功结果")
    void deleteCategoryReferenceReturnsSuccess() {
        when(categoryReferenceService.deleteCategoryReference(1L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.deleteCategoryReference(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("查询存在的权威参考文本返回内容")
    void getCategoryReferenceReturnsContent() {
        CategoryReferenceVO vo = new CategoryReferenceVO();
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(1L)).thenReturn(Mono.just(vo));

        StepVerifier.create(controller.getCategoryReferenceBySubCategoryId(1L))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                assertThat(result.getData()).isSameAs(vo);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("查询不存在的权威参考文本返回空数据成功结果")
    void getCategoryReferenceReturnsEmptySuccess() {
        when(categoryReferenceService.getCategoryReferenceBySubCategoryId(2L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.getCategoryReferenceBySubCategoryId(2L))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                assertThat(result.getData()).isNull();
            })
            .verifyComplete();
    }
}
