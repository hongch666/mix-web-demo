package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.ArticleCollectService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.ArticleCollectDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.vo.ArticleCollectVO;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.entity.vo.MapDataVO;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class ArticleCollectControllerTest {

    @Mock
    private ArticleCollectService articleCollectService;
    @InjectMocks
    private ArticleCollectController controller;

    @Test
    @DisplayName("收藏成功返回成功结果")
    void addCollectReturnsSuccess() {
        when(articleCollectService.addCollect(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.addCollect(new ArticleCollectDTO(1L, 2L)))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("重复收藏返回冲突错误")
    void addCollectReturnsConflictWhenFailed() {
        when(articleCollectService.addCollect(1L, 2L)).thenReturn(Mono.just(false));

        StepVerifier.create(controller.addCollect(new ArticleCollectDTO(1L, 2L)))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("取消收藏成功返回成功结果")
    void removeCollectReturnsSuccess() {
        when(articleCollectService.removeCollect(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.removeCollect(1L, 2L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("取消不存在的收藏返回冲突错误")
    void removeCollectReturnsConflictWhenFailed() {
        when(articleCollectService.removeCollect(1L, 2L)).thenReturn(Mono.just(false));

        StepVerifier.create(controller.removeCollect(1L, 2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("分页查询用户收藏返回分页结构")
    void listUserCollectsReturnsPage() {
        PageDTO<ArticleCollectVO> page = new PageDTO<>();
        page.setTotal(2L);
        page.setRecords(List.of(new ArticleCollectVO()));
        when(articleCollectService.listUserCollects(2L, 1, 10)).thenReturn(Mono.just(page));

        StepVerifier.create(controller.listUserCollects(2L, 1, 10))
            .assertNext(result -> {
                assertThat(result.getData().getTotal()).isEqualTo(2L);
                assertThat(result.getData().getList()).hasSize(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("查询收藏状态返回布尔包装")
    void isCollectedReturnsCheck() {
        when(articleCollectService.isCollected(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.isCollected(1L, 2L))
            .assertNext(result -> assertThat(result.getData().getCollected()).isTrue())
            .verifyComplete();
    }

    @Test
    @DisplayName("查询文章收藏数返回统计值")
    void getCollectCountReturnsCount() {
        when(articleCollectService.getCollectCountByArticleId(1L)).thenReturn(Mono.just(5L));

        StepVerifier.create(controller.getCollectCount(1L))
            .assertNext(result -> assertThat(result.getData().getCollectCount()).isEqualTo(5L))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部统计接口返回对应数据")
    void internalStatisticsReturnData() {
        when(articleCollectService.getUserTotalCollects(2L)).thenReturn(Mono.just(4L));
        when(articleCollectService.getAuthorReceivedCollects(2L)).thenReturn(Mono.just(6L));
        when(articleCollectService.getTotalCollects()).thenReturn(Mono.just(8L));
        when(articleCollectService.getAverageCollects()).thenReturn(Mono.just(1.5D));
        when(articleCollectService.getMonthlyCollectTrend(2L)).thenReturn(Mono.just(new MapDataVO()));

        StepVerifier.create(controller.getUserTotalCollects(2L))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(4L))
            .verifyComplete();
        StepVerifier.create(controller.getAuthorReceivedCollects(2L))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(6L))
            .verifyComplete();
        StepVerifier.create(controller.getTotalCollects())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(8L))
            .verifyComplete();
        StepVerifier.create(controller.getAverageCollects())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(1.5D))
            .verifyComplete();
        StepVerifier.create(controller.getMonthlyCollectTrend(2L))
            .assertNext(result -> assertThat(result.getData()).isNotNull())
            .verifyComplete();
    }

    @Test
    @DisplayName("内部增量同步返回收藏列表")
    void getNeo4jSyncCollectsReturnsList() {
        List<ArticleRelationSyncVO> list = List.of(new ArticleRelationSyncVO());
        when(articleCollectService.getNeo4jSyncCollects("2026-01-01")).thenReturn(Mono.just(list));

        StepVerifier.create(controller.getNeo4jSyncCollects("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
    }
}
