package com.hcsy.spring.web.controller;

import static org.hamcrest.Matchers.equalTo;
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

import com.hcsy.spring.application.service.ArticleLikeService;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.vo.ArticleLikeVO;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.entity.vo.MapDataVO;

import reactor.core.publisher.Mono;

@WebFluxTest(controllers = ArticleLikeController.class)
@Import(JacksonConfig.class)
class ArticleLikeControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private SimpleLogger simpleLogger;

    @MockBean
    private ArticleLikeService articleLikeService;

    @Test
    @DisplayName("添加点赞成功与重复点赞分别返回 200 和 HTTP 409")
    void addLikeMapsSuccessAndConflictOverHttp() {
        when(articleLikeService.addLike(1L, 2L)).thenReturn(Mono.just(true));
        when(articleLikeService.addLike(3L, 2L)).thenReturn(Mono.just(false));

        client.post().uri("/likes").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"article_id\":1,\"user_id\":2}").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));

        client.post().uri("/likes").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"article_id\":3,\"user_id\":2}").exchange()
            .expectStatus().isEqualTo(409).expectBody().jsonPath("$.code").value(equalTo(409));
    }

    @Test
    @DisplayName("添加点赞缺少必填字段时参数校验返回 HTTP 400")
    void addLikeReturnsBadRequestOnMissingField() {
        client.post().uri("/likes").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"article_id\":1}").exchange()
            .expectStatus().isBadRequest().expectBody().jsonPath("$.code").value(equalTo(400));
    }

    @Test
    @DisplayName("取消点赞成功与失败返回 200 和 HTTP 409，缺少查询参数返回 HTTP 400")
    void removeLikeMapsOutcomesAndQueryBinding() {
        when(articleLikeService.removeLike(1L, 2L)).thenReturn(Mono.just(true));
        when(articleLikeService.removeLike(3L, 2L)).thenReturn(Mono.just(false));

        client.delete().uri("/likes?article_id=1&user_id=2")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
        client.delete().uri("/likes?article_id=3&user_id=2")
            .exchange().expectStatus().isEqualTo(409);
        client.delete().uri("/likes?user_id=2")
            .exchange().expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("分页查询用户点赞返回分页结构与下划线参数绑定")
    void listUserLikesReturnsPage() {
        PageDTO<ArticleLikeVO> page = new PageDTO<>();
        page.setTotal(3L);
        page.setRecords(List.of(new ArticleLikeVO()));
        when(articleLikeService.listUserLikes(2L, 1, 10)).thenReturn(Mono.just(page));

        client.get().uri("/likes/user/2?page=1&size=10")
            .exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data.total").value(equalTo(3))
            .jsonPath("$.data.list.length()").value(equalTo(1));
    }

    @Test
    @DisplayName("查询点赞状态与文章点赞数返回布尔和计数 JSON 字段")
    void isLikedAndCountReturnFields() {
        when(articleLikeService.isLiked(1L, 2L)).thenReturn(Mono.just(true));
        when(articleLikeService.getLikeCountByArticleId(1L)).thenReturn(Mono.just(5L));

        client.get().uri("/likes/check?article_id=1&user_id=2")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data.liked").value(equalTo(true));
        client.get().uri("/likes/count/1")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data.like_count").value(equalTo(5));
    }

    @Test
    @DisplayName("内部统计接口与 Neo4j 同步接口返回对应数据")
    void internalStatisticsAndSyncReturnData() {
        when(articleLikeService.getUserTotalLikes(2L)).thenReturn(Mono.just(4L));
        when(articleLikeService.getAuthorReceivedLikes(2L)).thenReturn(Mono.just(6L));
        when(articleLikeService.getTotalLikes()).thenReturn(Mono.just(8L));
        when(articleLikeService.getAverageLikes()).thenReturn(Mono.just(1.5D));
        when(articleLikeService.getMonthlyLikeTrend(2L)).thenReturn(Mono.just(new MapDataVO()));
        when(articleLikeService.getNeo4jSyncLikes("2026-01-01"))
            .thenReturn(Mono.just(List.of(new ArticleRelationSyncVO())));

        client.get().uri("/likes/internal/statistics/user/2").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(4));
        client.get().uri("/likes/internal/statistics/author/2").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(6));
        client.get().uri("/likes/internal/statistics/total").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(8));
        client.get().uri("/likes/internal/statistics/average").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(1.5));
        client.get().uri("/likes/internal/statistics/monthly-trend/2").exchange().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.get().uri("/likes/internal/neo4j-sync?updatedAfter=2026-01-01").exchange().expectBody()
            .jsonPath("$.data.length()").value(equalTo(1));
    }
}
