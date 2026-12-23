package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.ArticleStatsService;
import com.hcsy.spring.application.service.PermissionChecker;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.dto.ArticleCreateDTO;
import com.hcsy.spring.entity.dto.ArticleStatsBatchDTO;
import com.hcsy.spring.entity.dto.ArticleUpdateDTO;
import com.hcsy.spring.entity.dto.BatchIdsDTO;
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
import reactor.test.StepVerifier;
import reactor.util.context.Context;

@ExtendWith(MockitoExtension.class)
class ArticleControllerTest {

    @Mock
    private ArticleService articleService;
    @Mock
    private ArticleStatsService articleStatsService;
    @Mock
    private PermissionChecker permissionChecker;
    @InjectMocks
    private ArticleController controller;

    @Test
    @DisplayName("创建文章返回新文章ID")
    void createArticleReturnsId() {
        Article article = new Article();
        article.setId(11L);
        when(articleService.createArticle(any(ArticleCreateDTO.class))).thenReturn(Mono.just(article));

        StepVerifier.create(controller.createArticle(new ArticleCreateDTO()))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(11L))
            .verifyComplete();
    }

    @Test
    @DisplayName("创建文章作者不存在返回404")
    void createArticleReturnsNotFoundWhenEmpty() {
        when(articleService.createArticle(any(ArticleCreateDTO.class))).thenReturn(Mono.empty());

        StepVerifier.create(controller.createArticle(new ArticleCreateDTO()))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("分页查询已发布与未发布文章返回分页结构")
    void pageEndpointsReturnPages() {
        PageDTO<Article> page = new PageDTO<>();
        page.setTotal(2L);
        page.setRecords(List.of(new Article()));
        PageDTO<ArticleWithCategoryVO> detailPage = new PageDTO<>();
        detailPage.setTotal(1L);
        detailPage.setRecords(List.of(new ArticleWithCategoryVO()));
        when(articleService.listPublishedArticles(1, 10)).thenReturn(Mono.just(page));
        when(articleService.listUnpublishedArticlesWithCategory(1, 10)).thenReturn(Mono.just(detailPage));

        StepVerifier.create(controller.getPublishedArticles(1, 10))
            .assertNext(result -> assertThat(result.getData().getTotal()).isEqualTo(2L))
            .verifyComplete();
        StepVerifier.create(controller.getUnpublishedArticles(1, 10))
            .assertNext(result -> assertThat(result.getData().getList()).hasSize(1))
            .verifyComplete();
    }

    @Test
    @DisplayName("查询本人文章时包含草稿")
    void getArticlesByUserIdIncludesDraftForSelf() {
        PageDTO<ArticleWithCategoryVO> page = new PageDTO<>();
        page.setTotal(1L);
        page.setRecords(List.of());
        when(articleService.listArticlesByIdWithCategory(1, 10, 5L, true)).thenReturn(Mono.just(page));

        StepVerifier.create(controller.getArticlesByUserId(1, 10, 5L)
            .contextWrite(Context.of(UserContext.CONTEXT_KEY_USER_ID, 5L)))
            .assertNext(result -> assertThat(result.getData().getTotal()).isEqualTo(1L))
            .verifyComplete();
    }

    @Test
    @DisplayName("查询他人文章时不包含草稿")
    void getArticlesByUserIdExcludesDraftForOthers() {
        PageDTO<ArticleWithCategoryVO> page = new PageDTO<>();
        page.setRecords(List.of());
        when(articleService.listArticlesByIdWithCategory(1, 10, 5L, false)).thenReturn(Mono.just(page));

        StepVerifier.create(controller.getArticlesByUserId(1, 10, 5L)
            .contextWrite(Context.of(UserContext.CONTEXT_KEY_USER_ID, 6L)))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("查询文章详情存在与缺失分别返回数据与404")
    void getArticleByIdHandlesPresentAndMissing() {
        when(articleService.getArticleDetail(1L)).thenReturn(Mono.just(new ArticleWithCategoryVO()));
        when(articleService.getArticleDetail(2L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.getArticleById(1L))
            .assertNext(result -> assertThat(result.getData()).isInstanceOf(ArticleWithCategoryVO.class))
            .verifyComplete();
        StepVerifier.create(controller.getArticleById(2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
        StepVerifier.create(controller.getInternalArticleById(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("更新文章按管理员身份传入状态修改权限")
    void updateArticleUsesAdminFlag() {
        ArticleUpdateDTO dto = new ArticleUpdateDTO();
        when(permissionChecker.hasAnyRole(1L, new String[] { "admin" })).thenReturn(Mono.just(true));
        when(articleService.updateArticle(dto, true)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.updateArticle(dto)
            .contextWrite(Context.of(UserContext.CONTEXT_KEY_USER_ID, 1L)))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("更新文章不存在返回404")
    void updateArticleReturnsNotFoundWhenEmpty() {
        ArticleUpdateDTO dto = new ArticleUpdateDTO();
        when(permissionChecker.hasAnyRole(2L, new String[] { "admin" })).thenReturn(Mono.empty());
        when(articleService.updateArticle(dto, false)).thenReturn(Mono.empty());

        StepVerifier.create(controller.updateArticle(dto)
            .contextWrite(Context.of(UserContext.CONTEXT_KEY_USER_ID, 2L)))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    @DisplayName("删除文章、批量删除与发布阅读返回成功结果")
    void writeEndpointsReturnSuccess() {
        when(articleService.deleteArticle(1L)).thenReturn(Mono.just(true));
        when(articleService.deleteArticles(List.of(1L, 2L))).thenReturn(Mono.just(true));
        when(articleService.publishArticle(1L)).thenReturn(Mono.empty());
        when(articleService.addViewArticle(1L)).thenReturn(Mono.empty());

        StepVerifier.create(controller.deleteArticle(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.deleteArticles("1, 2,,"))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.publishArticle(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        StepVerifier.create(controller.addViewArticle(1L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
        verify(articleService).deleteArticles(List.of(1L, 2L));
    }

    @Test
    @DisplayName("内部批量、标题搜索与统计批量接口返回数据")
    void internalBatchAndQueryEndpointsReturnData() {
        BatchIdsDTO ids = new BatchIdsDTO(List.of(1L, 2L));
        when(articleService.getArticleDetailsByIds(List.of(1L, 2L)))
            .thenReturn(Mono.just(List.of(new ArticleWithCategoryVO())));
        when(articleService.getArticleDetailsByTitle("标题"))
            .thenReturn(Mono.just(List.of(new ArticleWithCategoryVO())));
        ArticleStatsBatchDTO statsDto = new ArticleStatsBatchDTO(List.of(1L), List.of(2L));
        when(articleStatsService.getStatsBatch(List.of(1L), List.of(2L)))
            .thenReturn(Mono.just(new ArticleStatsBatchVO()));

        StepVerifier.create(controller.getArticleByIds(ids))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getArticlesByTitle("标题"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getArticleStatsBatch(statsDto))
            .assertNext(result -> assertThat(result.getData()).isInstanceOf(ArticleStatsBatchVO.class))
            .verifyComplete();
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
        when(articleService.getNeo4jSyncArticles("2026-01-01"))
            .thenReturn(Mono.just(List.of(new ArticleSyncVO())));

        StepVerifier.create(controller.getTotalViews())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(100))
            .verifyComplete();
        StepVerifier.create(controller.getTotalArticles())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(10L))
            .verifyComplete();
        StepVerifier.create(controller.getActiveAuthors())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(3L))
            .verifyComplete();
        StepVerifier.create(controller.getAverageViews())
            .assertNext(result -> assertThat(result.getData()).isEqualTo(9.5D))
            .verifyComplete();
        StepVerifier.create(controller.getArticlesForExcelExport())
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getTop10Articles())
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getCategoryArticleCount())
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getMonthlyPublishCount())
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
        StepVerifier.create(controller.getUserArticleStats(5L))
            .assertNext(result -> assertThat(result.getData()).isInstanceOf(UserArticleStatsVO.class))
            .verifyComplete();
        StepVerifier.create(controller.getNeo4jSyncArticles("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
    }
}
