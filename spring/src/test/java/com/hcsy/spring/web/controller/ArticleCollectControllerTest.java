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

import com.hcsy.spring.application.service.ArticleCollectService;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.vo.ArticleCollectVO;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.entity.vo.MapDataVO;

import reactor.core.publisher.Mono;

@WebFluxTest(controllers = ArticleCollectController.class)
@Import(JacksonConfig.class)
class ArticleCollectControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private SimpleLogger simpleLogger;

    @MockBean
    private ArticleCollectService articleCollectService;

    @Test
    @DisplayName("添加收藏成功与重复收藏分别返回 200 和 HTTP 409，缺少字段返回 HTTP 400")
    void addCollectMapsOutcomesAndValidation() {
        when(articleCollectService.addCollect(1L, 2L)).thenReturn(Mono.just(true));
        when(articleCollectService.addCollect(3L, 2L)).thenReturn(Mono.just(false));

        client.post().uri("/collects").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"article_id\":1,\"user_id\":2}").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
        client.post().uri("/collects").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"article_id\":3,\"user_id\":2}").exchange()
            .expectStatus().isEqualTo(409);
        client.post().uri("/collects").contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{}").exchange()
            .expectStatus().isBadRequest();
    }

    @Test
    @DisplayName("取消收藏成功与失败返回 200 和 HTTP 409")
    void removeCollectMapsOutcomes() {
        when(articleCollectService.removeCollect(1L, 2L)).thenReturn(Mono.just(true));
        when(articleCollectService.removeCollect(3L, 2L)).thenReturn(Mono.just(false));

        client.delete().uri("/collects?article_id=1&user_id=2")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.code").value(equalTo(200));
        client.delete().uri("/collects?article_id=3&user_id=2")
            .exchange().expectStatus().isEqualTo(409);
    }

    @Test
    @DisplayName("分页查询用户收藏返回分页结构")
    void listUserCollectsReturnsPage() {
        PageDTO<ArticleCollectVO> page = new PageDTO<>();
        page.setTotal(2L);
        page.setRecords(List.of(new ArticleCollectVO()));
        when(articleCollectService.listUserCollects(2L, 1, 10)).thenReturn(Mono.just(page));

        client.get().uri("/collects/user/2")
            .exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data.total").value(equalTo(2))
            .jsonPath("$.data.list.length()").value(equalTo(1));
    }

    @Test
    @DisplayName("查询收藏状态与收藏数返回布尔和计数 JSON 字段")
    void isCollectedAndCountReturnFields() {
        when(articleCollectService.isCollected(1L, 2L)).thenReturn(Mono.just(true));
        when(articleCollectService.getCollectCountByArticleId(1L)).thenReturn(Mono.just(5L));

        client.get().uri("/collects/check?article_id=1&user_id=2")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data.collected").value(equalTo(true));
        client.get().uri("/collects/count/1")
            .exchange().expectStatus().isOk().expectBody().jsonPath("$.data.collect_count").value(equalTo(5));
    }

    @Test
    @DisplayName("内部统计接口与 Neo4j 同步接口返回对应数据")
    void internalStatisticsAndSyncReturnData() {
        when(articleCollectService.getUserTotalCollects(2L)).thenReturn(Mono.just(4L));
        when(articleCollectService.getAuthorReceivedCollects(2L)).thenReturn(Mono.just(6L));
        when(articleCollectService.getTotalCollects()).thenReturn(Mono.just(8L));
        when(articleCollectService.getAverageCollects()).thenReturn(Mono.just(1.5D));
        when(articleCollectService.getMonthlyCollectTrend(2L)).thenReturn(Mono.just(new MapDataVO()));
        when(articleCollectService.getNeo4jSyncCollects("2026-01-01"))
            .thenReturn(Mono.just(List.of(new ArticleRelationSyncVO())));

        client.get().uri("/collects/internal/statistics/user/2").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(4));
        client.get().uri("/collects/internal/statistics/author/2").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(6));
        client.get().uri("/collects/internal/statistics/total").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(8));
        client.get().uri("/collects/internal/statistics/average").exchange().expectBody().jsonPath("$.data")
            .value(equalTo(1.5));
        client.get().uri("/collects/internal/statistics/monthly-trend/2").exchange().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.get().uri("/collects/internal/neo4j-sync?updatedAfter=2026-01-01").exchange()
            .expectBody().jsonPath("$.data.length()").value(equalTo(1));
    }
}
