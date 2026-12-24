package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.hamcrest.Matchers.equalTo;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.reactive.WebFluxTest;
import org.springframework.boot.test.mock.mockito.MockBean;
import org.springframework.context.annotation.Import;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;

import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.ArticleStatsService;
import com.hcsy.spring.application.service.PermissionChecker;
import com.hcsy.spring.common.constants.HeaderNames;
import com.hcsy.spring.common.utils.SimpleLogger;
import com.hcsy.spring.config.JacksonConfig;
import com.hcsy.spring.entity.dto.ArticleCreateDTO;
import com.hcsy.spring.entity.dto.ArticleUpdateDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.vo.ArticleExportVO;
import com.hcsy.spring.entity.vo.ArticleStatsBatchVO;
import com.hcsy.spring.entity.vo.ArticleSyncVO;
import com.hcsy.spring.entity.vo.ArticleWithCategoryVO;
import com.hcsy.spring.entity.vo.CategoryArticleCountVO;
import com.hcsy.spring.entity.vo.MonthlyPublishCountVO;
import com.hcsy.spring.entity.vo.UserArticleStatsVO;

import reactor.core.publisher.Mono;

@WebFluxTest(controllers = ArticleController.class)
@Import(JacksonConfig.class)
class ArticleControllerTest {

    @Autowired
    private WebTestClient client;

    @MockBean
    private SimpleLogger simpleLogger;

    @MockBean
    private ArticleService articleService;
    @MockBean
    private ArticleStatsService articleStatsService;
    @MockBean
    private PermissionChecker permissionChecker;

    @Test
    @DisplayName("创建文章：HTTP 下划线请求体反序列化并返回新文章ID")
    void createArticleReturnsIdOverHttp() {
        Article article = new Article();
        article.setId(11L);
        when(articleService.createArticle(any(ArticleCreateDTO.class))).thenReturn(Mono.just(article));

        client.post().uri("/articles")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"title\":\"标题\",\"content\":\"正文\",\"username\":\"alice\",\"sub_category_id\":3}")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200))
            .jsonPath("$.data").value(equalTo(11));

        ArgumentCaptor<ArticleCreateDTO> captor = ArgumentCaptor.forClass(ArticleCreateDTO.class);
        verify(articleService).createArticle(captor.capture());
        assertThat(captor.getValue().getSubCategoryId()).isEqualTo(3);
    }

    @Test
    @DisplayName("创建文章：作者不存在时业务空结果经异常处理返回 HTTP 404")
    void createArticleReturnsNotFoundWhenEmpty() {
        when(articleService.createArticle(any(ArticleCreateDTO.class))).thenReturn(Mono.empty());

        client.post().uri("/articles")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"title\":\"标题\",\"content\":\"正文\",\"username\":\"alice\",\"sub_category_id\":3}")
            .exchange()
            .expectStatus().isNotFound()
            .expectBody()
            .jsonPath("$.code").value(equalTo(404));
    }

    @Test
    @DisplayName("创建文章：缺少标题或子分类ID时参数校验返回 HTTP 400 且拦截在服务之前")
    void createArticleReturnsBadRequestOnInvalidBody() {
        client.post().uri("/articles")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"content\":\"正文\",\"username\":\"alice\"}")
            .exchange()
            .expectStatus().isBadRequest()
            .expectBody()
            .jsonPath("$.code").value(equalTo(400));

        verify(articleService, never()).createArticle(any());
    }

    @Test
    @DisplayName("分页查询已发布与未发布文章返回分页 JSON 结构")
    void pageEndpointsReturnPages() {
        PageDTO<Article> page = new PageDTO<>();
        page.setTotal(2L);
        page.setRecords(List.of(new Article()));
        PageDTO<ArticleWithCategoryVO> detailPage = new PageDTO<>();
        detailPage.setTotal(1L);
        detailPage.setRecords(List.of(new ArticleWithCategoryVO()));
        when(articleService.listPublishedArticles(1, 10)).thenReturn(Mono.just(page));
        when(articleService.listUnpublishedArticlesWithCategory(1, 10)).thenReturn(Mono.just(detailPage));

        client.get().uri("/articles/internal/list")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.data.total").value(equalTo(2))
            .jsonPath("$.data.list[0]").exists();

        client.get().uri("/articles/unpublished/list")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.data.total").value(equalTo(1))
            .jsonPath("$.data.list").isArray();
    }

    @Test
    @DisplayName("按用户查文章：网关请求头注入用户上下文，本人含草稿、他人不含草稿")
    void getArticlesByUserUsesGatewayUserHeader() {
        PageDTO<ArticleWithCategoryVO> page = new PageDTO<>();
        page.setTotal(1L);
        page.setRecords(List.of());
        when(articleService.listArticlesByIdWithCategory(1, 10, 5L, true)).thenReturn(Mono.just(page));
        when(articleService.listArticlesByIdWithCategory(1, 10, 5L, false)).thenReturn(Mono.just(page));

        client.get().uri("/articles/user/5")
            .header(HeaderNames.USER_ID, "5")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));

        client.get().uri("/articles/user/5")
            .header(HeaderNames.USER_ID, "6")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));

        verify(articleService).listArticlesByIdWithCategory(1, 10, 5L, true);
        verify(articleService).listArticlesByIdWithCategory(1, 10, 5L, false);
    }

    @Test
    @DisplayName("查询文章详情存在与缺失分别返回 200 与 HTTP 404")
    void getArticleByIdHandlesPresentAndMissing() {
        when(articleService.getArticleDetail(1L)).thenReturn(Mono.just(new ArticleWithCategoryVO()));
        when(articleService.getArticleDetail(2L)).thenReturn(Mono.empty());

        client.get().uri("/articles/1")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));

        client.get().uri("/articles/2")
            .exchange()
            .expectStatus().isNotFound()
            .expectBody()
            .jsonPath("$.code").value(equalTo(404));

        client.get().uri("/articles/internal/1")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));
    }

    @Test
    @DisplayName("更新文章：根据上下文身份判定管理员标记并透传给服务")
    void updateArticleUsesAdminFlagFromHttpContext() {
        when(permissionChecker.hasAnyRole(eq(1L), any(String[].class))).thenReturn(Mono.just(true));
        when(articleService.updateArticle(any(ArticleUpdateDTO.class), eq(true))).thenReturn(Mono.just(true));

        client.put().uri("/articles")
            .header(HeaderNames.USER_ID, "1")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"id\":9,\"title\":\"新标题\",\"content\":\"新正文\",\"username\":\"alice\",\"sub_category_id\":2}")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));
    }

    @Test
    @DisplayName("更新文章：服务返回空时经异常处理映射为 HTTP 404")
    void updateArticleReturnsNotFoundWhenEmpty() {
        when(permissionChecker.hasAnyRole(eq(2L), any(String[].class))).thenReturn(Mono.empty());
        when(articleService.updateArticle(any(ArticleUpdateDTO.class), eq(false))).thenReturn(Mono.empty());

        client.put().uri("/articles")
            .header(HeaderNames.USER_ID, "2")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"id\":9,\"title\":\"新标题\",\"content\":\"新正文\",\"username\":\"alice\",\"sub_category_id\":2}")
            .exchange()
            .expectStatus().isNotFound()
            .expectBody()
            .jsonPath("$.code").value(equalTo(404));
    }

    @Test
    @DisplayName("删除、批量删除、发布与阅读量写接口返回成功且批量 ID 正确解析")
    void writeEndpointsReturnSuccessOverHttp() {
        when(articleService.deleteArticle(1L)).thenReturn(Mono.just(true));
        when(articleService.deleteArticles(List.of(1L, 2L))).thenReturn(Mono.just(true));
        when(articleService.publishArticle(1L)).thenReturn(Mono.empty());
        when(articleService.addViewArticle(1L)).thenReturn(Mono.empty());

        client.delete().uri("/articles/1").exchange().expectStatus().isOk().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.delete().uri("/articles/batch/1,2").exchange().expectStatus().isOk().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.put().uri("/articles/publish/1").exchange().expectStatus().isOk().expectBody().jsonPath("$.code")
            .value(equalTo(200));
        client.put().uri("/articles/view/1").exchange().expectStatus().isOk().expectBody().jsonPath("$.code")
            .value(equalTo(200));

        verify(articleService).deleteArticles(List.of(1L, 2L));
    }

    @Test
    @DisplayName("内部批量查询、标题查询与统计批量接口完成 HTTP 参数与响应绑定")
    void internalBatchAndStatsBatchBindHttpBodies() {
        when(articleService.getArticleDetailsByIds(List.of(1L, 2L)))
            .thenReturn(Mono.just(List.of(new ArticleWithCategoryVO())));
        when(articleService.getArticleDetailsByTitle("标题"))
            .thenReturn(Mono.just(List.of(new ArticleWithCategoryVO())));
        when(articleStatsService.getStatsBatch(List.of(1L), List.of(2L)))
            .thenReturn(Mono.just(new ArticleStatsBatchVO()));

        client.post().uri("/articles/internal/batch")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"ids\":[1,2]}")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.data").isArray()
            .jsonPath("$.data.length()").value(equalTo(1));

        client.get().uri("/articles/internal/by-title?title=标题")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.data.length()").value(equalTo(1));

        client.post().uri("/articles/internal/stats/batch")
            .contentType(MediaType.APPLICATION_JSON)
            .bodyValue("{\"ids\":[1],\"author_ids\":[2]}")
            .exchange()
            .expectStatus().isOk()
            .expectBody()
            .jsonPath("$.code").value(equalTo(200));
    }

    @Test
    @DisplayName("内部统计接口返回各自统计结果")
    void internalStatisticsEndpointsReturnData() {
        when(articleService.getTotalViews()).thenReturn(Mono.just(100));
        when(articleService.getTotalArticles()).thenReturn(Mono.just(10L));
        when(articleService.getActiveAuthors()).thenReturn(Mono.just(3L));
        when(articleService.getAverageViews()).thenReturn(Mono.just(9.5D));
        when(articleService.getArticlesForExcelExport()).thenReturn(Mono.just(List.of(new ArticleExportVO())));
        when(articleService.getTop10Articles()).thenReturn(Mono.just(List.of(new ArticleSyncVO())));
        when(articleService.getCategoryArticleCount()).thenReturn(Mono.just(List.of(new CategoryArticleCountVO())));
        when(articleService.getMonthlyPublishCount()).thenReturn(Mono.just(List.of(new MonthlyPublishCountVO())));
        when(articleService.getUserArticleStats(5L)).thenReturn(Mono.just(new UserArticleStatsVO()));
        when(articleService.getNeo4jSyncArticles("2026-01-01")).thenReturn(Mono.just(List.of(new ArticleSyncVO())));

        client.get().uri("/articles/internal/statistics/total-views").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data").value(equalTo(100));
        client.get().uri("/articles/internal/statistics/total").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data").value(equalTo(10));
        client.get().uri("/articles/internal/statistics/active-authors").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data").value(equalTo(3));
        client.get().uri("/articles/internal/statistics/average-views").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data").value(equalTo(9.5));
        client.get().uri("/articles/internal/statistics/excel-export").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/articles/internal/statistics/top10").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/articles/internal/statistics/category-count").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/articles/internal/statistics/monthly-publish-count").exchange().expectStatus().isOk()
            .expectBody().jsonPath("$.data.length()").value(equalTo(1));
        client.get().uri("/articles/internal/statistics/user/5").exchange().expectStatus().isOk().expectBody()
            .jsonPath("$.code").value(equalTo(200));
        client.get().uri("/articles/internal/neo4j-sync?updatedAfter=2026-01-01").exchange()
            .expectStatus().isOk().expectBody().jsonPath("$.data.length()").value(equalTo(1));
    }
}
