package com.hcsy.spring.web.controller;

import static org.hamcrest.Matchers.equalTo;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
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

import com.hcsy.spring.application.service.CommentsService;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.vo.AICommentsVO;
import com.hcsy.spring.entity.vo.CommentSyncVO;
import com.hcsy.spring.entity.vo.CommentsVO;
import com.hcsy.spring.entity.vo.MapDataVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.entity.vo.UserVO;

import reactor.core.publisher.Mono;

@WebFluxTest(controllers = CommentsController.class)
@Import(JacksonConfig.class)
class CommentsControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private SimpleLogger simpleLogger;

    @MockBean
    private CommentsService commentsService;

    @Test
    @DisplayName("创建评论成功返回 ID、作者缺失返回 HTTP 404、参数非法返回 HTTP 400")
    void createCommentMapsHttpOutcomes() {
        Comments saved = new Comments();
        saved.setId(5L);
        when(commentsService.createComment(any())).thenReturn(Mono.just(saved));
        String validBody = "{\"content\":\"很好\",\"star\":5.0,\"article_title\":\"文章\",\"username\":\"alice\"}";

        client.post().uri("/comments").contentType(MediaType.APPLICATION_JSON).bodyValue(validBody)
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data").value(equalTo(5));

        when(commentsService.createComment(any())).thenReturn(Mono.empty());
        client.post().uri("/comments").contentType(MediaType.APPLICATION_JSON).bodyValue(validBody)
            .exchange().expectStatus().isNotFound().expectBody().jsonPath("$.code").value(equalTo(404));

        client.post().uri("/comments").contentType(MediaType.APPLICATION_JSON).bodyValue("{}")
            .exchange().expectStatus().isBadRequest().expectBody().jsonPath("$.code").value(equalTo(400));
    }

    @Test
    @DisplayName("修改评论成功与缺失分别返回 200 与 HTTP 404，缺少 id 返回 HTTP 400")
    void updateCommentMapsHttpOutcomes() {
        String validBody = "{\"id\":5,\"content\":\"修改\",\"star\":4.0,\"article_title\":\"文章\",\"username\":\"alice\"}";
        when(commentsService.updateComment(any())).thenReturn(Mono.just(new Comments()));

        client.put().uri("/comments").contentType(MediaType.APPLICATION_JSON).bodyValue(validBody)
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));

        when(commentsService.updateComment(any())).thenReturn(Mono.empty());
        client.put().uri("/comments").contentType(MediaType.APPLICATION_JSON).bodyValue(validBody)
            .exchange().expectStatus().isNotFound();

        client.put().uri("/comments").contentType(MediaType.APPLICATION_JSON).bodyValue("{\"content\":\"修改\"}")
            .exchange().expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("删除与批量删除评论返回成功并解析逗号分隔 ID")
    void deleteCommentEndpointsReturnSuccess() {
        when(commentsService.deleteComment(1L)).thenReturn(Mono.empty());
        when(commentsService.deleteComments(List.of(1L, 2L))).thenReturn(Mono.empty());

        client.delete().uri("/comments/1").exchange().expectStatus().isOk();
        client.delete().uri("/comments/batch/1,2").exchange().expectStatus().isOk();
        verify(commentsService).deleteComments(List.of(1L, 2L));
    }

    @Test
    @DisplayName("查询评论详情存在返回 200，不存在返回 HTTP 404")
    void getCommentsByIdHandlesPresentAndMissing() {
        when(commentsService.getCommentDetail(1L)).thenReturn(Mono.just(new CommentsVO()));
        when(commentsService.getCommentDetail(2L)).thenReturn(Mono.empty());

        client.get().uri("/comments/1").exchange().expectStatus().isOk().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.get().uri("/comments/2").exchange().expectStatus().isNotFound().expectBody().jsonPath("$.code")
            .value(equalTo(404));
    }

    @Test
    @DisplayName("分页查询普通与 AI 评论返回分页结构，Query 参数校验失败返回 HTTP 400")
    void listCommentsEndpointsReturnPagesAndValidateQuery() {
        PageDTO<Comments> page = new PageDTO<>();
        PageVO<CommentsVO> pageVO = new PageVO<>(1L, List.of(new CommentsVO()));
        when(commentsService.listCommentsWithFilter(anyLong(), anyLong(), any())).thenReturn(Mono.just(page));
        when(commentsService.listAICommentsWithFilter(anyLong(), anyLong(), any())).thenReturn(Mono.just(page));
        when(commentsService.listCommentDetails(page)).thenReturn(Mono.just(pageVO));

        client.get().uri("/comments").exchange().expectStatus().isOk().expectBody().jsonPath("$.data.total")
            .value(equalTo(1));
        client.get().uri("/comments/ai").exchange().expectStatus().isOk().expectBody().jsonPath("$.data.list.length()")
            .value(equalTo(1));

        client.get().uri("/comments/ai?author_id=-1")
            .exchange().expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("按用户与文章查询评论返回分页，排序参数非法返回 HTTP 400 且不调用查询服务")
    void listByUserAndArticleAndSortValidation() {
        PageDTO<Comments> page = new PageDTO<>();
        PageVO<CommentsVO> pageVO = new PageVO<>(1L, List.of(new CommentsVO()));
        when(commentsService.listCommentsByUserId(1, 10, 5L)).thenReturn(Mono.just(page));
        when(commentsService.listCommentsByArticleId(1, 10, 6L, "star")).thenReturn(Mono.just(page));
        when(commentsService.listCommentDetails(page)).thenReturn(Mono.just(pageVO));

        client.get().uri("/comments/user/5").exchange().expectStatus().isOk().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.get().uri("/comments/article/6?sortWay=star").exchange().expectStatus().isOk();

        client.get().uri("/comments/article/6?sortWay=invalid")
            .exchange().expectStatus().isBadRequest().expectBody().jsonPath("$.code").value(equalTo(400));
        verify(commentsService).listCommentsByArticleId(1, 10, 6L, "star");
    }

    @Test
    @DisplayName("AI 评论作者与文章 AI 评论接口返回列表")
    void aiCommentQueriesReturnLists() {
        when(commentsService.listConfiguredAiAuthors()).thenReturn(Mono.just(List.of(new UserVO())));
        when(commentsService.listAICommentDetailsByArticleId(7L)).thenReturn(Mono.just(List.of(new AICommentsVO())));

        client.get().uri("/comments/ai/authors").exchange().expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/comments/article/ai/7").exchange().expectBody().jsonPath("$.data.length()")
            .value(equalTo(1));
    }

    @Test
    @DisplayName("内部批量、同步、保存与替换 AI 评论接口走 HTTP 请求并校验嵌套评论参数")
    void internalCommentEndpointsValidateAndReturnData() {
        when(commentsService.getCommentSyncByIds(List.of(1L, 2L))).thenReturn(Mono.just(List.of(new CommentSyncVO())));
        when(commentsService.getNeo4jSyncComments("2026-01-01")).thenReturn(Mono.just(List.of(new CommentSyncVO())));
        when(commentsService.save(any(Comments.class))).thenReturn(Mono.just(new Comments()));
        when(commentsService.replaceAiComments(eq(7L), any())).thenReturn(Mono.empty());

        client.post().uri("/comments/internal/batch").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"ids\":[1,2]}").exchange().expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/comments/internal/neo4j-sync?updatedAfter=2026-01-01")
            .exchange().expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.post().uri("/comments/internal/create").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{}").exchange().expectStatus().isOk();
        client.post().uri("/comments/internal/ai/replace/7").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"comments\":[{\"user_id\":1,\"content\":\"评论\",\"star\":5.0}]}")
            .exchange().expectStatus().isOk();
        client.post().uri("/comments/internal/ai/replace/7").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"comments\":[]}")
            .exchange().expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("内部 AI 评论统计与趋势接口返回对应数据")
    void internalAiStatisticsReturnData() {
        when(commentsService.getAiCommentsNumByArticleId(7L)).thenReturn(Mono.just(3L));
        when(commentsService.deleteAiCommentsByArticleId(7L)).thenReturn(Mono.empty());
        when(commentsService.getMonthlyCommentTrend(5L)).thenReturn(Mono.just(new MapDataVO()));
        when(commentsService.getUserTotalComments(5L)).thenReturn(Mono.just(8L));

        client.get().uri("/comments/internal/statistics/ai-count/7").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(3));
        client.post().uri("/comments/internal/statistics/delete-ai/7").exchange().expectStatus().isOk();
        client.get().uri("/comments/internal/statistics/monthly-trend/5").exchange().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.get().uri("/comments/internal/statistics/user/5").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(8));
    }

}
