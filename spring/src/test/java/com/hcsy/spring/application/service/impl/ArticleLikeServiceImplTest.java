package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDateTime;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.NotificationOutboxService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.assembler.ArticleInteractionAssembler;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.po.ArticleLike;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.infra.repository.ArticleLikeRepository;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class ArticleLikeServiceImplTest {

    private static final Long ARTICLE_ID = 7L;
    private static final Long USER_ID = 3L;
    private static final LocalDateTime LIKED_TIME = LocalDateTime.parse("2026-02-01T08:30:00");

    @Mock
    private ArticleLikeRepository articleLikeRepository;
    @Mock
    private ArticleInteractionAssembler assembler;
    @Mock
    private TransactionalOperator transactionalOperator;
    @Mock
    private ArticleService articleService;

    private ArticleLikeServiceImpl articleLikeService;

    @Mock
    private NotificationOutboxService notificationOutboxService;

    @Mock
    private ArticleRepository notificationArticleRepository;
    @Mock
    private UserRepository notificationUserRepository;

    @BeforeEach
    void setUp() {
        articleLikeService = new ArticleLikeServiceImpl(articleLikeRepository, assembler, transactionalOperator,
            articleService, notificationOutboxService, notificationArticleRepository, notificationUserRepository);
    }

    @Test
    @DisplayName("重复点赞返回失败且不写入记录")
    void addLikeRejectsDuplicate() {
        when(articleService.getById(ARTICLE_ID)).thenReturn(Mono.just(article(1)));
        when(articleLikeRepository.existsByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.just(true));
        stubTransactional();

        StepVerifier.create(articleLikeService.addLike(ARTICLE_ID, USER_ID))
            .expectNext(false)
            .verifyComplete();

        verify(articleLikeRepository, never()).save(any(ArticleLike.class));
    }

    @Test
    @DisplayName("首次点赞写入记录并返回成功")
    void addLikePersistsNewRecord() {
        when(articleService.getById(ARTICLE_ID)).thenReturn(Mono.just(article(1)));
        when(articleLikeRepository.existsByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.just(false));
        stubTransactional();
        when(articleLikeRepository.save(any(ArticleLike.class))).thenAnswer(invocation -> {
            ArticleLike saved = invocation.getArgument(0);
            saved.setId(1L);
            return Mono.just(saved);
        });
        when(notificationArticleRepository.findById(ARTICLE_ID)).thenReturn(Mono.empty());
        when(notificationUserRepository.findById(USER_ID)).thenReturn(Mono.empty());

        StepVerifier.create(articleLikeService.addLike(ARTICLE_ID, USER_ID))
            .expectNext(true)
            .verifyComplete();

        ArgumentCaptor<ArticleLike> captor = ArgumentCaptor.forClass(ArticleLike.class);
        verify(articleLikeRepository).save(captor.capture());
        assertThat(captor.getValue().getArticleId()).isEqualTo(ARTICLE_ID);
        assertThat(captor.getValue().getUserId()).isEqualTo(USER_ID);
        assertThat(captor.getValue().getCreatedTime()).isNotNull();
    }

    @Test
    @DisplayName("草稿文章不能点赞")
    void addLikeRejectsDraftArticle() {
        when(articleService.getById(ARTICLE_ID)).thenReturn(Mono.just(article(0)));

        StepVerifier.create(articleLikeService.addLike(ARTICLE_ID, USER_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNPROCESSABLE_ENTITY,
                Messages.ARTICLE_INTERACTION_UNPUBLISHED))
            .verify();

        verify(articleLikeRepository, never()).save(any(ArticleLike.class));
    }

    @Test
    @DisplayName("取消未点赞的记录返回失败且不执行删除")
    void removeLikeRejectsMissingRecord() {
        when(articleLikeRepository.findByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleLikeService.removeLike(ARTICLE_ID, USER_ID))
            .expectNext(false)
            .verifyComplete();

        verify(articleLikeRepository, never()).deleteRelationById(any());
    }

    @Test
    @DisplayName("取消已点赞的记录返回成功并执行删除")
    void removeLikeDeletesExistingRecord() {
        ArticleLike relation = new ArticleLike();
        relation.setId(1L);
        relation.setArticleId(ARTICLE_ID);
        relation.setUserId(USER_ID);
        when(articleLikeRepository.findByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.just(relation));
        when(notificationArticleRepository.findById(ARTICLE_ID)).thenReturn(Mono.empty());
        when(notificationUserRepository.findById(USER_ID)).thenReturn(Mono.empty());
        when(articleLikeRepository.deleteRelationById(1L)).thenReturn(Mono.just(1));
        stubTransactional();

        StepVerifier.create(articleLikeService.removeLike(ARTICLE_ID, USER_ID))
            .expectNext(true)
            .verifyComplete();

        verify(articleLikeRepository).deleteRelationById(1L);
    }

    @Test
    @DisplayName("没有文章时平均点赞数返回零")
    void getAverageLikesReturnsZeroWhenNoArticle() {
        when(articleService.getTotalArticles()).thenReturn(Mono.just(0L));
        when(articleLikeRepository.count()).thenReturn(Mono.just(5L));

        StepVerifier.create(articleLikeService.getAverageLikes()).expectNext(0.0).verifyComplete();
    }

    @Test
    @DisplayName("平均点赞数按两位小数四舍五入")
    void getAverageLikesRoundsToTwoDecimals() {
        when(articleService.getTotalArticles()).thenReturn(Mono.just(4L));
        when(articleLikeRepository.count()).thenReturn(Mono.just(6L));

        StepVerifier.create(articleLikeService.getAverageLikes()).expectNext(1.5).verifyComplete();
    }

    @Test
    @DisplayName("全量同步点赞时按上限抓取最近记录并转换关系视图")
    void getNeo4jSyncLikesUsesLimitedLatestQuery() {
        ArticleLike like = new ArticleLike();
        like.setUserId(USER_ID);
        like.setArticleId(ARTICLE_ID);
        like.setCreatedTime(LIKED_TIME);
        when(articleLikeRepository.findLatestForSync(Defaults.NEO4J_SYNC_LIMIT)).thenReturn(Flux.just(like));

        StepVerifier.create(articleLikeService.getNeo4jSyncLikes(null))
            .assertNext(list -> {
                assertThat(list).hasSize(1);
                ArticleRelationSyncVO vo = list.get(0);
                assertThat(vo.getUserId()).isEqualTo(USER_ID);
                assertThat(vo.getArticleId()).isEqualTo(ARTICLE_ID);
                assertThat(vo.getCreatedTime()).isEqualTo(LIKED_TIME);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("增量同步点赞时按时间戳过滤")
    void getNeo4jSyncLikesUsesAfterWhenProvided() {
        when(articleLikeRepository.findLatestAfterForSync(LIKED_TIME, Defaults.NEO4J_SYNC_LIMIT))
            .thenReturn(Flux.empty());

        StepVerifier.create(articleLikeService.getNeo4jSyncLikes("2026-02-01T08:30:00"))
            .assertNext(list -> assertThat(list).isEmpty())
            .verifyComplete();
    }

    private void stubTransactional() {
        when(transactionalOperator.transactional(any(Mono.class)))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    @Test
    @DisplayName("用户点赞总数按用户统计")
    void getUserTotalLikesCountsByUser() {
        when(articleLikeRepository.countByUserId(USER_ID)).thenReturn(Mono.just(5L));

        StepVerifier.create(articleLikeService.getUserTotalLikes(USER_ID)).expectNext(5L).verifyComplete();
    }

    @Test
    @DisplayName("作者文章获赞总数按其已发布文章统计")
    void getAuthorReceivedLikesCountsByArticleAuthor() {
        when(articleLikeRepository.countByArticleAuthorId(USER_ID)).thenReturn(Mono.just(3L));

        StepVerifier.create(articleLikeService.getAuthorReceivedLikes(USER_ID)).expectNext(3L).verifyComplete();
    }

    /**
     * 构造指定发布状态的文章实体
     */
    private Article article(int status) {
        Article article = new Article();
        article.setId(ARTICLE_ID);
        article.setUserId(USER_ID);
        article.setStatus(status);
        return article;
    }

    /**
     * 判断异常是否为指定状态码与文案的业务异常
     */
    private boolean isBusinessError(Throwable error, int expectedStatus, String expectedMessage) {
        return error instanceof BusinessException businessException
            && businessException.getHttpStatus() == expectedStatus
            && expectedMessage.equals(businessException.getErrorMessage());
    }
}
