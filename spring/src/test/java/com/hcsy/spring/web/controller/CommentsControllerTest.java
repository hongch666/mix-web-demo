package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.CommentsService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.AiCommentsReplaceDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
import com.hcsy.spring.entity.dto.CommentCreateDTO;
import com.hcsy.spring.entity.dto.CommentUpdateDTO;
import com.hcsy.spring.entity.dto.CommentsQueryDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.vo.AICommentsVO;
import com.hcsy.spring.entity.vo.CommentSyncVO;
import com.hcsy.spring.entity.vo.CommentsVO;
import com.hcsy.spring.entity.vo.MapDataVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.entity.vo.UserVO;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class CommentsControllerTest {

    @Mock
    private CommentsService commentsService;
    @InjectMocks
    private CommentsController controller;

    @Test
    @DisplayName("创建评论返回新评论ID")
    void createCommentReturnsId() {
        Comments saved = new Comments();
        saved.setId(5L);
        when(commentsService.createComment(any(CommentCreateDTO.class))).thenReturn(Mono.just(saved));

        StepVerifier.create(controller.createComment(new CommentCreateDTO()))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(5L))
            .verifyComplete();
    }

    @Test
    @DisplayName("创建评论未找到关联数据返回404")
    void createCommentReturnsNotFoundWhenEmpty() {
        when(commentsService.createComment(any(CommentCreateDTO.class))).thenReturn(Mono.empty());

        StepVerifier.create(controller.createComment(new CommentCreateDTO()))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("修改评论成功与缺失分别返回成功与404")
    void updateCommentHandlesPresentAndEmpty() {
        when(commentsService.updateComment(any(CommentUpdateDTO.class))).thenReturn(Mono.just(new Comments()));

        StepVerifier.create(controller.updateComment(new CommentUpdateDTO()))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("修改评论未找到返回404")
    void updateCommentReturnsNotFoundWhenEmpty() {
        when(commentsService.updateComment(any(CommentUpdateDTO.class))).thenReturn(Mono.empty());

        StepVerifier.create(controller.updateComment(new CommentUpdateDTO()))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("删除评论与批量删除评论返回成功结果")
    void deleteCommentEndpointsReturnSuccess() {
        when(commentsService.deleteComment(1L)).thenReturn(Mono.empty());
        when(commentsService.deleteComments(List.of(1L, 2L))).thenReturn(Mono.empty());

        StepVerifier.create(controller.deleteComment(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.deleteComments("1, 2,,"))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        verify(commentsService).deleteComments(List.of(1L, 2L));
    }

    @Test
    @DisplayName("查询评论详情存在与不存在分别返回数据与404")
    void getCommentsByIdHandlesPresentAndMissing() {
        when(commentsService.getCommentDetail(1L)).thenReturn(Mono.just(new CommentsVO()));
        when(commentsService.getCommentDetail(2L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.getCommentsById(1L))
            .assertNext(result -> assertThat(result.getData()).isInstanceOf(CommentsVO.class))
            .verifyComplete();
        StepVerifier.create(controller.getCommentsById(2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("分页查询普通评论与AI评论返回分页结构")
    void listCommentsEndpointsReturnPages() {
        PageDTO<Comments> page = new PageDTO<>();
        PageVO<CommentsVO> pageVO = new PageVO<>(1L, List.of(new CommentsVO()));
        when(commentsService.listCommentsWithFilter(eq(1L), eq(10L), any(CommentsQueryDTO.class)))
            .thenReturn(Mono.just(page));
        when(commentsService.listAICommentsWithFilter(eq(1L), eq(10L), any(CommentsQueryDTO.class)))
            .thenReturn(Mono.just(page));
        when(commentsService.listCommentDetails(page)).thenReturn(Mono.just(pageVO));

        StepVerifier.create(controller.listComments(new CommentsQueryDTO()))
            .assertNext(result -> assertThat(result.getData().getTotal()).isEqualTo(1L))
            .verifyComplete();
        StepVerifier.create(controller.listAIComments(new CommentsQueryDTO()))
            .assertNext(result -> assertThat(result.getData().getList()).hasSize(1))
            .verifyComplete();
    }

    @Test
    @DisplayName("按用户与按文章分页查询评论返回分页结构")
    void listCommentsByUserAndArticleReturnPages() {
        PageDTO<Comments> page = new PageDTO<>();
        PageVO<CommentsVO> pageVO = new PageVO<>(1L, List.of(new CommentsVO()));
        when(commentsService.listCommentsByUserId(1, 10, 5L)).thenReturn(Mono.just(page));
        when(commentsService.listCommentsByArticleId(1, 10, 6L, "star")).thenReturn(Mono.just(page));
        when(commentsService.listCommentDetails(page)).thenReturn(Mono.just(pageVO));

        StepVerifier.create(controller.listCommentsByUserId(5L, 10, 1))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.listCommentsByArticleId(6L, "star", 10, 1))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("按文章查询评论排序参数非法返回400")
    void listCommentsByArticleRejectsInvalidSort() {
        StepVerifier.create(controller.listCommentsByArticleId(6L, "invalid", 10, 1))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.BAD_REQUEST))
            .verify();
    }

    @Test
    @DisplayName("查询AI评论作者与文章AI评论返回列表")
    void aiCommentQueriesReturnLists() {
        when(commentsService.listConfiguredAiAuthors()).thenReturn(Mono.just(List.of(new UserVO())));
        when(commentsService.listAICommentDetailsByArticleId(7L))
            .thenReturn(Mono.just(List.of(new AICommentsVO())));

        StepVerifier.create(controller.listAiAuthors())
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.listAICommentsByArticleId(7L))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部评论同步与保存替换接口返回成功")
    void internalCommentEndpointsReturnSuccess() {
        BatchIdsDTO dto = new BatchIdsDTO(List.of(1L, 2L));
        when(commentsService.getCommentSyncByIds(List.of(1L, 2L)))
            .thenReturn(Mono.just(List.of(new CommentSyncVO())));
        when(commentsService.getNeo4jSyncComments("2026-01-01"))
            .thenReturn(Mono.just(List.of(new CommentSyncVO())));
        when(commentsService.save(any(Comments.class))).thenReturn(Mono.just(new Comments()));
        AiCommentsReplaceDTO replace = new AiCommentsReplaceDTO(List.of());
        when(commentsService.replaceAiComments(7L, replace)).thenReturn(Mono.empty());

        StepVerifier.create(controller.getCommentsByIds(dto))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getNeo4jSyncComments("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.createCommentInternal(new Comments()))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.replaceAiComments(7L, replace))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部AI评论统计与趋势接口返回对应数据")
    void internalAiStatisticsReturnData() {
        when(commentsService.getAiCommentsNumByArticleId(7L)).thenReturn(Mono.just(3L));
        when(commentsService.deleteAiCommentsByArticleId(7L)).thenReturn(Mono.empty());
        when(commentsService.getMonthlyCommentTrend(5L)).thenReturn(Mono.just(new MapDataVO()));
        when(commentsService.getUserTotalComments(5L)).thenReturn(Mono.just(8L));

        StepVerifier.create(controller.getAiCommentsNumByArticleId(7L))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(3L))
            .verifyComplete();
        StepVerifier.create(controller.deleteAiCommentsByArticleId(7L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.getMonthlyCommentTrend(5L))
            .assertNext(result -> assertThat(result.getData()).isNotNull())
            .verifyComplete();
        StepVerifier.create(controller.getUserTotalComments(5L))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(8L))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部批量查询使用传入ID集合并忽略空Flux")
    void internalBatchUsesProvidedIds() {
        BatchIdsDTO dto = new BatchIdsDTO(List.of(3L));
        when(commentsService.getCommentSyncByIds(List.of(3L))).thenReturn(Mono.just(List.of()));
        when(commentsService.getNeo4jSyncComments(null)).thenReturn(Mono.just(List.of()));

        StepVerifier.create(controller.getCommentsByIds(dto))
            .assertNext(result -> assertThat(result.getData()).isEmpty())
            .verifyComplete();
        StepVerifier.create(controller.getNeo4jSyncComments(null))
            .assertNext(result -> assertThat(result.getData()).isEmpty())
            .verifyComplete();
    }
}
