package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.ArticleLikeService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.ArticleLikeDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.vo.ArticleLikeVO;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.entity.vo.LikeCheckVO;
import com.hcsy.spring.entity.vo.MapDataVO;
import com.hcsy.spring.entity.vo.PageVO;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class ArticleLikeControllerTest {

    @Mock
    private ArticleLikeService articleLikeService;
    @InjectMocks
    private ArticleLikeController controller;

    @Test
    @DisplayName("点赞成功返回成功结果")
    void addLikeReturnsSuccess() {
        when(articleLikeService.addLike(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.addLike(new ArticleLikeDTO(1L, 2L)))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("重复点赞返回冲突错误")
    void addLikeReturnsConflictWhenFailed() {
        when(articleLikeService.addLike(1L, 2L)).thenReturn(Mono.just(false));

        StepVerifier.create(controller.addLike(new ArticleLikeDTO(1L, 2L)))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("取消点赞成功返回成功结果")
    void removeLikeReturnsSuccess() {
        when(articleLikeService.removeLike(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.removeLike(1L, 2L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("取消不存在的点赞返回冲突错误")
    void removeLikeReturnsConflictWhenFailed() {
        when(articleLikeService.removeLike(1L, 2L)).thenReturn(Mono.just(false));

        StepVerifier.create(controller.removeLike(1L, 2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("分页查询用户点赞返回分页结构")
    void listUserLikesReturnsPage() {
        PageDTO<ArticleLikeVO> page = new PageDTO<>();
        page.setTotal(3L);
        page.setRecords(List.of(new ArticleLikeVO()));
        when(articleLikeService.listUserLikes(2L, 1, 10)).thenReturn(Mono.just(page));

        StepVerifier.create(controller.listUserLikes(2L, 1, 10))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                PageVO<ArticleLikeVO> vo = result.getData();
                assertThat(vo.getTotal()).isEqualTo(3L);
                assertThat(vo.getList()).hasSize(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("查询点赞状态返回布尔包装")
    void isLikedReturnsCheck() {
        when(articleLikeService.isLiked(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.isLiked(1L, 2L))
            .assertNext(result -> assertThat(result.getData()).isInstanceOf(LikeCheckVO.class)
                .extracting(LikeCheckVO::getLiked).isEqualTo(true))
            .verifyComplete();
    }

    @Test
    @DisplayName("查询文章点赞数返回统计值")
    void getLikeCountReturnsCount() {
        when(articleLikeService.getLikeCountByArticleId(1L)).thenReturn(Mono.just(5L));

        StepVerifier.create(controller.getLikeCount(1L))
            .assertNext(result -> assertThat(result.getData().getLikeCount()).isEqualTo(5L))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部统计接口返回对应数据")
    void internalStatisticsReturnData() {
        when(articleLikeService.getUserTotalLikes(2L)).thenReturn(Mono.just(4L));
        when(articleLikeService.getAuthorReceivedLikes(2L)).thenReturn(Mono.just(6L));
        when(articleLikeService.getTotalLikes()).thenReturn(Mono.just(8L));
        when(articleLikeService.getAverageLikes()).thenReturn(Mono.just(1.5D));
        when(articleLikeService.getMonthlyLikeTrend(2L)).thenReturn(Mono.just(new MapDataVO()));

        StepVerifier.create(controller.getUserTotalLikes(2L))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(4L))
            .verifyComplete();
        StepVerifier.create(controller.getAuthorReceivedLikes(2L))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(6L))
            .verifyComplete();
        StepVerifier.create(controller.getTotalLikes())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(8L))
            .verifyComplete();
        StepVerifier.create(controller.getAverageLikes())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(1.5D))
            .verifyComplete();
        StepVerifier.create(controller.getMonthlyLikeTrend(2L))
            .assertNext(result -> assertThat(result.getData()).isNotNull())
            .verifyComplete();
    }

    @Test
    @DisplayName("内部增量同步返回点赞列表")
    void getNeo4jSyncLikesReturnsList() {
        List<ArticleRelationSyncVO> list = List.of(new ArticleRelationSyncVO());
        when(articleLikeService.getNeo4jSyncLikes("2026-01-01")).thenReturn(Mono.just(list));

        StepVerifier.create(controller.getNeo4jSyncLikes("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        verify(articleLikeService).getNeo4jSyncLikes("2026-01-01");
    }
}
