package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyIterable;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.doReturn;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.function.BiFunction;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.PageRequest;
import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.r2dbc.core.RowsFetchSpec;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.ArticleNotificationOutboxService;
import com.hcsy.spring.application.service.AsyncSyncService;
import com.hcsy.spring.application.service.CategoryService;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.ArticleCreateDTO;
import com.hcsy.spring.entity.dto.ArticleUpdateDTO;
import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.projection.ArticleExcelRow;
import com.hcsy.spring.entity.vo.ArticleExportVO;
import com.hcsy.spring.entity.vo.SubCategoryWithParentVO;
import com.hcsy.spring.infra.repository.ArticleCollectRepository;
import com.hcsy.spring.infra.repository.ArticleLikeRepository;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.CommentsRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class ArticleServiceImplTest {

    private static final Long ARTICLE_ID = 5L;
    private static final Long USER_ID = 9L;

    @Mock
    private ArticleRepository articleRepository;
    @Mock
    private ArticleLikeRepository articleLikeRepository;
    @Mock
    private ArticleCollectRepository articleCollectRepository;
    @Mock
    private CommentsRepository commentsRepository;
    @Mock
    private AsyncSyncService asyncSyncService;
    @Mock
    private ArticleNotificationOutboxService articleNotificationOutboxService;
    @Mock
    private UserRepository userRepository;
    @Mock
    private UserService userService;
    @Mock
    private CategoryService categoryService;
    @Mock
    private TransactionalOperator transactionalOperator;
    @Mock
    private DatabaseClient databaseClient;
    @Mock
    private DatabaseClient.GenericExecuteSpec executeSpec;
    @Mock
    private RowsFetchSpec<ArticleExcelRow> rowsFetchSpec;

    private ArticleServiceImpl articleService;

    @BeforeEach
    void setUp() {
        articleService = new ArticleServiceImpl(articleRepository, articleLikeRepository, articleCollectRepository,
            commentsRepository, userRepository, userService, categoryService, asyncSyncService,
            articleNotificationOutboxService, transactionalOperator, databaseClient);
    }

    @Test
    @DisplayName("创建文章时解析作者并返回保存后的主键")
    void createArticleResolvesAuthorAndReturnsSavedArticle() {
        ArticleCreateDTO dto = new ArticleCreateDTO("标题", "内容", "alice", "go", 1, 2);
        User author = new User();
        author.setId(USER_ID);
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));
        when(articleRepository.save(any(Article.class)))
            .thenAnswer(invocation -> {
                Article saved = invocation.getArgument(0);
                saved.setId(ARTICLE_ID);
                return Mono.just(saved);
            });
        when(articleNotificationOutboxService.enqueue(any(ArticlePublishedNotificationEvent.class)))
            .thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.createArticle(dto))
            .assertNext(saved -> {
                assertThat(saved.getId()).isEqualTo(ARTICLE_ID);
                assertThat(saved.getUserId()).isEqualTo(USER_ID);
                assertThat(saved.getViews()).isZero();
            })
            .verifyComplete();

        ArgumentCaptor<ArticlePublishedNotificationEvent> eventCaptor = ArgumentCaptor
            .forClass(ArticlePublishedNotificationEvent.class);
        verify(articleNotificationOutboxService).enqueue(eventCaptor.capture());
        assertThat(eventCaptor.getValue().articleId()).isEqualTo(ARTICLE_ID);
        assertThat(eventCaptor.getValue().authorId()).isEqualTo(USER_ID);
        assertThat(eventCaptor.getValue().title()).isEqualTo("标题");
    }

    @Test
    @DisplayName("创建文章时作者不存在则不写文章")
    void createArticleSkipsSaveWhenAuthorMissing() {
        ArticleCreateDTO dto = new ArticleCreateDTO("标题", "内容", "missing", "go", 1, 2);
        when(userRepository.findByName("missing")).thenReturn(Mono.empty());

        StepVerifier.create(articleService.createArticle(dto)).verifyComplete();

        verify(articleRepository, never()).save(any(Article.class));
    }

    @Test
    @DisplayName("文章详情作者为空时使用默认用户名")
    void getArticleDetailUsesDefaultUsernameForMissingAuthorId() {
        Article article = article();
        article.setUserId(null);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article));
        when(categoryService.getSubCategorySnapshot()).thenReturn(Mono.just(Map.of()));

        StepVerifier.create(articleService.getArticleDetail(ARTICLE_ID))
            .assertNext(detail -> assertThat(detail.getUsername()).isEqualTo(Defaults.DEFAULT_USER))
            .verifyComplete();

        verify(userRepository, never()).findById(any(Long.class));
    }

    @Test
    @DisplayName("文章详情补充子分类名称与父分类信息")
    void getArticleDetailFillsSubCategoryAndCategory() {
        Article article = article();
        article.setSubCategoryId(5);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article));
        when(userService.getUserNamesByIds(List.of(USER_ID))).thenReturn(Mono.just(Map.of(USER_ID, "alice")));
        SubCategoryWithParentVO subCategory = new SubCategoryWithParentVO();
        subCategory.setId(5L);
        subCategory.setName("大数据");
        subCategory.setCategoryId(2L);
        subCategory.setCategoryName("技术");
        when(categoryService.getSubCategorySnapshot()).thenReturn(Mono.just(Map.of(5L, subCategory)));

        StepVerifier.create(articleService.getArticleDetail(ARTICLE_ID))
            .assertNext(detail -> {
                assertThat(detail.getUsername()).isEqualTo("alice");
                assertThat(detail.getSubCategoryId()).isEqualTo(5);
                assertThat(detail.getSubCategoryName()).isEqualTo("大数据");
                assertThat(detail.getCategoryId()).isEqualTo(2L);
                assertThat(detail.getCategoryName()).isEqualTo("技术");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("创建文章不传状态时按草稿保存")
    void createArticleDefaultsToDraftWhenStatusMissing() {
        ArticleCreateDTO dto = new ArticleCreateDTO("标题", "内容", "alice", "go", null, 2);
        User author = new User();
        author.setId(USER_ID);
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));
        when(articleRepository.save(any(Article.class)))
            .thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));
        stubTransactional();

        StepVerifier.create(articleService.createArticle(dto))
            .assertNext(saved -> assertThat(saved.getStatus()).isZero())
            .verifyComplete();
    }

    @Test
    @DisplayName("更新文章时解析作者并传递文章主键")
    void updateArticleResolvesAuthor() {
        ArticleUpdateDTO dto = new ArticleUpdateDTO(ARTICLE_ID);
        dto.setTitle("新标题");
        dto.setContent("新内容");
        dto.setUsername("alice");
        dto.setStatus(1);
        dto.setSubCategoryId(2);
        User author = new User();
        author.setId(USER_ID);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article()));
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));
        when(articleRepository.updateArticle(eq(ARTICLE_ID), eq("新标题"), eq("新内容"), eq(USER_ID),
            any(), eq(1), eq(2), any())).thenReturn(Mono.just(1));
        stubTransactional();

        StepVerifier.create(articleService.updateArticle(dto, true)).expectNext(true).verifyComplete();

        verify(articleRepository).updateArticle(eq(ARTICLE_ID), eq("新标题"), eq("新内容"), eq(USER_ID),
            any(), eq(1), eq(2), any());
        verify(articleLikeRepository, never()).deleteByArticleId(ARTICLE_ID);
    }

    @Test
    @DisplayName("普通用户不传发布状态时沿用原状态并更新成功")
    void updateArticleKeepsStatusWhenNotProvided() {
        ArticleUpdateDTO dto = new ArticleUpdateDTO(ARTICLE_ID);
        dto.setTitle("新标题");
        dto.setContent("新内容");
        dto.setUsername("alice");
        dto.setSubCategoryId(2);
        User author = new User();
        author.setId(USER_ID);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article()));
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));
        when(articleRepository.updateArticle(eq(ARTICLE_ID), eq("新标题"), eq("新内容"), eq(USER_ID),
            any(), eq(1), eq(2), any())).thenReturn(Mono.just(1));
        stubTransactional();

        StepVerifier.create(articleService.updateArticle(dto, false)).expectNext(true).verifyComplete();

        verify(articleRepository).updateArticle(eq(ARTICLE_ID), eq("新标题"), eq("新内容"), eq(USER_ID),
            any(), eq(1), eq(2), any());
    }

    @Test
    @DisplayName("文章由已发布改为草稿时清空互动数据并从知识图谱删除节点")
    void updateArticleClearsInteractionsWhenUnpublished() {
        ArticleUpdateDTO dto = new ArticleUpdateDTO(ARTICLE_ID);
        dto.setTitle("新标题");
        dto.setContent("新内容");
        dto.setUsername("alice");
        dto.setStatus(0);
        dto.setSubCategoryId(2);
        User author = new User();
        author.setId(USER_ID);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article()));
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));
        when(articleRepository.updateArticle(eq(ARTICLE_ID), eq("新标题"), eq("新内容"), eq(USER_ID),
            any(), eq(0), eq(2), any())).thenReturn(Mono.just(1));
        when(articleLikeRepository.deleteByArticleId(ARTICLE_ID)).thenReturn(Mono.empty());
        when(articleCollectRepository.deleteByArticleId(ARTICLE_ID)).thenReturn(Mono.empty());
        when(commentsRepository.deleteByArticleId(ARTICLE_ID)).thenReturn(Mono.empty());
        when(asyncSyncService.syncNeo4jAsync(any(), any(), any())).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.updateArticle(dto, true)).expectNext(true).verifyComplete();

        verify(articleLikeRepository).deleteByArticleId(ARTICLE_ID);
        verify(articleCollectRepository).deleteByArticleId(ARTICLE_ID);
        verify(commentsRepository).deleteByArticleId(ARTICLE_ID);
        verify(asyncSyncService).syncNeo4jAsync(any(), any(), any());
    }

    @Test
    @DisplayName("管理员审核通过草稿时写入发布通知 outbox")
    void updateArticleFromDraftToPublishedEnqueuesNotification() {
        Article existing = article();
        existing.setStatus(0);
        ArticleUpdateDTO dto = new ArticleUpdateDTO(ARTICLE_ID);
        dto.setTitle("审核通过文章");
        dto.setContent("内容");
        dto.setUsername("alice");
        dto.setStatus(1);
        dto.setSubCategoryId(2);
        User author = new User();
        author.setId(USER_ID);
        author.setName("alice");
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(existing));
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));
        when(articleRepository.updateArticle(eq(ARTICLE_ID), eq("审核通过文章"), eq("内容"), eq(USER_ID),
            any(), eq(1), eq(2), any())).thenReturn(Mono.just(1));
        when(articleNotificationOutboxService.enqueue(any(ArticlePublishedNotificationEvent.class)))
            .thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.updateArticle(dto, true)).expectNext(true).verifyComplete();

        ArgumentCaptor<ArticlePublishedNotificationEvent> eventCaptor = ArgumentCaptor
            .forClass(ArticlePublishedNotificationEvent.class);
        verify(articleNotificationOutboxService).enqueue(eventCaptor.capture());
        assertThat(eventCaptor.getValue().articleId()).isEqualTo(ARTICLE_ID);
        assertThat(eventCaptor.getValue().authorId()).isEqualTo(USER_ID);
        assertThat(eventCaptor.getValue().authorName()).isEqualTo("alice");
        assertThat(eventCaptor.getValue().title()).isEqualTo("审核通过文章");
    }

    @Test
    @DisplayName("非管理员不能修改发布状态")
    void updateArticleRejectsStatusChangeForNormalUser() {
        ArticleUpdateDTO dto = new ArticleUpdateDTO(ARTICLE_ID);
        dto.setTitle("新标题");
        dto.setContent("新内容");
        dto.setUsername("alice");
        dto.setStatus(0);
        dto.setSubCategoryId(2);
        User author = new User();
        author.setId(USER_ID);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article()));
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));

        StepVerifier.create(articleService.updateArticle(dto, false))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.FORBIDDEN,
                Messages.ARTICLE_STATUS_ADMIN_ONLY))
            .verify();

        verify(articleRepository, never()).updateArticle(any(), any(), any(), any(), any(), any(), any(), any());
    }

    @Test
    @DisplayName("内部批量文章详情保留请求文章主键")
    void getArticleDetailsByIdsMapsArticles() {
        when(articleRepository.findAllById(List.of(ARTICLE_ID))).thenReturn(Flux.just(article()));

        StepVerifier.create(articleService.getArticleDetailsByIds(List.of(ARTICLE_ID)))
            .assertNext(details -> {
                assertThat(details).hasSize(1);
                assertThat(details.get(0).getId()).isEqualTo(ARTICLE_ID);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("分页查询已发布文章时按页码与每页上限换算分页参数")
    void listPublishedArticlesNormalizesPageRequest() {
        when(articleRepository.findByStatusOrderByCreateAtAsc(1, PageRequest.of(0, 1000)))
            .thenReturn(Flux.just(article()));
        when(articleRepository.countByStatus(1)).thenReturn(Mono.just(1L));

        StepVerifier.create(articleService.listPublishedArticles(0, 5000))
            .assertNext(page -> {
                assertThat(page.getTotal()).isEqualTo(1L);
                assertThat(page.getRecords()).hasSize(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("删除不存在的文章返回未找到且不执行删除")
    void deleteArticleRejectsMissingArticle() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.deleteArticle(ARTICLE_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND,
                Messages.UNDEFINED_ARTICLE_ID + ARTICLE_ID))
            .verify();

        verify(articleRepository, never()).delete(any(Article.class));
    }

    @Test
    @DisplayName("删除已存在的文章返回成功并执行删除")
    void deleteArticleRemovesExistingArticle() {
        Article article = article();
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article));
        when(articleRepository.delete(article)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.deleteArticle(ARTICLE_ID))
            .expectNext(true)
            .verifyComplete();

        verify(articleRepository).delete(article);
    }

    @Test
    @DisplayName("批量删除时空入参直接返回成功且不访问数据库")
    void deleteArticlesSkipsEmptyInput() {
        StepVerifier.create(articleService.deleteArticles(List.of())).expectNext(true).verifyComplete();
        StepVerifier.create(articleService.deleteArticles(null)).expectNext(true).verifyComplete();

        verify(transactionalOperator, never()).transactional(any(Mono.class));
        verify(articleRepository, never()).deleteAllById(anyIterable());
    }

    @Test
    @DisplayName("批量删除时存在不存在的文章则整体拒绝")
    void deleteArticlesRejectsPartiallyMissingArticles() {
        when(articleRepository.findAllById(List.of(1L, 2L))).thenReturn(Flux.just(article()));
        when(articleRepository.deleteAllById(List.of(1L, 2L))).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.deleteArticles(List.of(1L, 2L)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_ARTICLES))
            .verify();

        verify(articleRepository).findAllById(List.of(1L, 2L));
    }

    @Test
    @DisplayName("发布不存在的文章返回未找到")
    void publishRejectsMissingArticle() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.publishArticle(ARTICLE_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_ARTICLE))
            .verify();

        verify(articleRepository).findById(ARTICLE_ID);
    }

    @Test
    @DisplayName("已发布文章重复发布不重复创建通知事件")
    void publishSkipsNotificationForAlreadyPublishedArticle() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article()));
        stubTransactional();

        StepVerifier.create(articleService.publishArticle(ARTICLE_ID))
            .verifyComplete();

        verify(articleNotificationOutboxService, never()).enqueue(any(ArticlePublishedNotificationEvent.class));
    }

    @Test
    @DisplayName("首次发布在同一事务写入持久通知事件")
    void publishEnqueuesNotificationForFirstTransition() {
        Article article = article();
        article.setStatus(0);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article));
        when(articleRepository.publishById(ARTICLE_ID)).thenReturn(Mono.just(1));
        User author = new User();
        author.setId(USER_ID);
        author.setName("alice");
        when(userRepository.findById(USER_ID)).thenReturn(Mono.just(author));
        when(articleNotificationOutboxService.enqueue(any(ArticlePublishedNotificationEvent.class)))
            .thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleService.publishArticle(ARTICLE_ID))
            .verifyComplete();

        ArgumentCaptor<ArticlePublishedNotificationEvent> eventCaptor = ArgumentCaptor
            .forClass(ArticlePublishedNotificationEvent.class);
        verify(articleNotificationOutboxService).enqueue(eventCaptor.capture());
        assertThat(eventCaptor.getValue().articleId()).isEqualTo(ARTICLE_ID);
        assertThat(eventCaptor.getValue().authorId()).isEqualTo(USER_ID);
        assertThat(eventCaptor.getValue().authorName()).isEqualTo("alice");
        assertThat(eventCaptor.getValue().eventId()).startsWith("article-published:");
    }

    @Test
    @DisplayName("增加阅读量时未发布文章返回不可处理错误且不更新")
    void addViewRejectsUnpublishedArticle() {
        Article article = article();
        article.setStatus(0);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article));
        stubTransactional();

        StepVerifier.create(articleService.addViewArticle(ARTICLE_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNPROCESSABLE_ENTITY,
                Messages.UNPUBLISH_ADD_VIEW))
            .verify();

        verify(articleRepository, never()).incrementViews(any());
    }

    @Test
    @DisplayName("增加阅读量成功时提交更新")
    void addViewIncrementsPublishedArticle() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article()));
        when(articleRepository.incrementViews(ARTICLE_ID)).thenReturn(Mono.just(1));
        stubTransactional();

        StepVerifier.create(articleService.addViewArticle(ARTICLE_ID)).verifyComplete();

        verify(articleRepository).incrementViews(ARTICLE_ID);
    }

    @Test
    @DisplayName("增加阅读量时更新行数为零返回不可处理错误")
    void addViewRejectsWhenNoRowUpdated() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article()));
        when(articleRepository.incrementViews(ARTICLE_ID)).thenReturn(Mono.just(0));
        stubTransactional();

        StepVerifier.create(articleService.addViewArticle(ARTICLE_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNPROCESSABLE_ENTITY,
                Messages.ADD_VIEW_ARTICLE))
            .verify();
    }

    @Test
    @DisplayName("文章总数与总阅读量只统计已发布文章")
    void statisticsOnlyCountPublishedArticles() {
        when(articleRepository.countByStatus(1)).thenReturn(Mono.just(2L));
        when(articleRepository.findByStatusOrderByCreateAtAsc(1))
            .thenReturn(Flux.just(articleWithViews(3), articleWithViews(4)));

        StepVerifier.create(articleService.getTotalArticles()).expectNext(2L).verifyComplete();
        StepVerifier.create(articleService.getTotalViews()).expectNext(7).verifyComplete();
    }

    @Test
    @DisplayName("没有已发布文章时平均阅读量返回零")
    void getAverageViewsReturnsZeroWhenEmpty() {
        when(articleRepository.findByStatusOrderByCreateAtAsc(1)).thenReturn(Flux.empty());

        StepVerifier.create(articleService.getAverageViews()).expectNext(0.0).verifyComplete();
    }

    @Test
    @DisplayName("平均阅读量按两位小数四舍五入")
    void getAverageViewsRoundsToTwoDecimals() {
        when(articleRepository.findByStatusOrderByCreateAtAsc(1))
            .thenReturn(Flux.just(articleWithViews(1), articleWithViews(2)));

        StepVerifier.create(articleService.getAverageViews()).expectNext(1.5).verifyComplete();
    }

    @Test
    @DisplayName("用户文章统计组合已发布数量与总阅读量")
    void getUserArticleStatsCombinesCountAndViews() {
        when(articleRepository.countByUserIdAndStatus(USER_ID, 1)).thenReturn(Mono.just(3L));
        when(articleRepository.sumViewsByUserIdAndStatus(USER_ID, 1)).thenReturn(Mono.just(42L));

        StepVerifier.create(articleService.getUserArticleStats(USER_ID))
            .assertNext(stats -> {
                assertThat(stats.getTotal()).isEqualTo(3L);
                assertThat(stats.getTotalViews()).isEqualTo(42L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("查询他人文章时只查已发布且无记录时不查询关联表")
    void listArticlesWithCategorySkipsRelationsWhenEmpty() {
        when(articleRepository.findByUserIdAndStatusOrderByCreateAtAsc(USER_ID, 1, PageRequest.of(0, 10)))
            .thenReturn(Flux.empty());
        when(articleRepository.countByUserIdAndStatus(USER_ID, 1)).thenReturn(Mono.just(0L));

        StepVerifier.create(articleService.listArticlesByIdWithCategory(1, 10, USER_ID, false))
            .assertNext(page -> {
                assertThat(page.getRecords()).isEmpty();
                assertThat(page.getTotal()).isZero();
            })
            .verifyComplete();

        verify(userService, never()).getUserNamesByIds(any());
    }

    @Test
    @DisplayName("查询本人文章时包含草稿")
    void listOwnArticlesIncludesDraft() {
        when(articleRepository.findByUserIdOrderByCreateAtAsc(USER_ID, PageRequest.of(0, 10)))
            .thenReturn(Flux.empty());
        when(articleRepository.countByUserId(USER_ID)).thenReturn(Mono.just(0L));

        StepVerifier.create(articleService.listArticlesByIdWithCategory(1, 10, USER_ID, true))
            .assertNext(page -> {
                assertThat(page.getRecords()).isEmpty();
                assertThat(page.getTotal()).isZero();
            })
            .verifyComplete();

        verify(articleRepository).countByUserId(USER_ID);
    }

    @Test
    @DisplayName("导出文章时执行 JOIN SQL 并映射作者、分类与互动列")
    void getArticlesForExcelExportMapsJoinColumns() {
        LocalDateTime createdAt = LocalDateTime.of(2026, 1, 2, 3, 4, 5);
        ArticleExcelRow row = new ArticleExcelRow(
            1L, "标题", "正文", USER_ID, "alice", "go,java", 1, createdAt, createdAt, 10,
            2, "子分类", 3L, "分类", 4L, 5L, 6L);
        when(databaseClient.sql(Scripts.EXPORT_ARTICLES_EXCEL_SQL)).thenReturn(executeSpec);
        doReturn(rowsFetchSpec).when(executeSpec).map(any(BiFunction.class));
        when(rowsFetchSpec.all()).thenReturn(Flux.just(row));

        StepVerifier.create(articleService.getArticlesForExcelExport())
            .assertNext(list -> {
                assertThat(list).hasSize(1);
                ArticleExportVO vo = list.get(0);
                assertThat(vo.getId()).isEqualTo(1L);
                assertThat(vo.getUsername()).isEqualTo("alice");
                assertThat(vo.getSubCategoryName()).isEqualTo("子分类");
                assertThat(vo.getCategoryName()).isEqualTo("分类");
                assertThat(vo.getLikeCount()).isEqualTo(4L);
                assertThat(vo.getCollectCount()).isEqualTo(5L);
                assertThat(vo.getAuthorFollowCount()).isEqualTo(6L);
            })
            .verifyComplete();
    }

    private void stubTransactional() {
        when(transactionalOperator.transactional(any(Mono.class)))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    private Article article() {
        Article article = new Article();
        article.setId(ARTICLE_ID);
        article.setUserId(USER_ID);
        article.setStatus(1);
        article.setViews(10);
        return article;
    }

    private Article articleWithViews(int views) {
        Article article = article();
        article.setViews(views);
        return article;
    }

    private boolean isBusinessError(Throwable error, int expectedStatus, String expectedMessage) {
        return error instanceof BusinessException businessException
            && businessException.getHttpStatus() == expectedStatus
            && expectedMessage.equals(businessException.getErrorMessage());
    }
}
