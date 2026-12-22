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
import com.hcsy.spring.entity.po.ArticleCollect;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.infra.repository.ArticleCollectRepository;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class ArticleCollectServiceImplTest {

    private static final Long ARTICLE_ID = 7L;
    private static final Long USER_ID = 3L;
    private static final LocalDateTime COLLECTED_TIME = LocalDateTime.parse("2026-02-02T09:00:00");

    @Mock
    private ArticleCollectRepository articleCollectRepository;
    @Mock
    private ArticleInteractionAssembler assembler;
    @Mock
    private TransactionalOperator transactionalOperator;
    @Mock
    private ArticleService articleService;

    private ArticleCollectServiceImpl articleCollectService;

    @Mock
    private NotificationOutboxService notificationOutboxService;

    @Mock
    private ArticleRepository notificationArticleRepository;
    @Mock
    private UserRepository notificationUserRepository;

    @BeforeEach
    void setUp() {
        articleCollectService = new ArticleCollectServiceImpl(articleCollectRepository, assembler,
            transactionalOperator, articleService, notificationOutboxService, notificationArticleRepository,
            notificationUserRepository);
    }

    @Test
    @DisplayName("重复收藏返回失败且不写入记录")
    void addCollectRejectsDuplicate() {
        when(articleService.getById(ARTICLE_ID)).thenReturn(Mono.just(article(1)));
        when(articleCollectRepository.existsByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.just(true));
        stubTransactional();

        StepVerifier.create(articleCollectService.addCollect(ARTICLE_ID, USER_ID))
            .expectNext(false)
            .verifyComplete();

        verify(articleCollectRepository, never()).save(any(ArticleCollect.class));
    }

    @Test
    @DisplayName("首次收藏写入记录并返回成功")
    void addCollectPersistsNewRecord() {
        when(articleService.getById(ARTICLE_ID)).thenReturn(Mono.just(article(1)));
        when(articleCollectRepository.existsByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.just(false));
        stubTransactional();
        when(articleCollectRepository.save(any(ArticleCollect.class))).thenAnswer(invocation -> {
            ArticleCollect saved = invocation.getArgument(0);
            saved.setId(1L);
            return Mono.just(saved);
        });
        when(notificationArticleRepository.findById(ARTICLE_ID)).thenReturn(Mono.empty());
        when(notificationUserRepository.findById(USER_ID)).thenReturn(Mono.empty());

        StepVerifier.create(articleCollectService.addCollect(ARTICLE_ID, USER_ID))
            .expectNext(true)
            .verifyComplete();

        ArgumentCaptor<ArticleCollect> captor = ArgumentCaptor.forClass(ArticleCollect.class);
        verify(articleCollectRepository).save(captor.capture());
        assertThat(captor.getValue().getArticleId()).isEqualTo(ARTICLE_ID);
        assertThat(captor.getValue().getUserId()).isEqualTo(USER_ID);
        assertThat(captor.getValue().getCreatedTime()).isNotNull();
    }

    @Test
    @DisplayName("草稿文章不能收藏")
    void addCollectRejectsDraftArticle() {
        when(articleService.getById(ARTICLE_ID)).thenReturn(Mono.just(article(0)));

        StepVerifier.create(articleCollectService.addCollect(ARTICLE_ID, USER_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.UNPROCESSABLE_ENTITY,
                Messages.ARTICLE_INTERACTION_UNPUBLISHED))
            .verify();

        verify(articleCollectRepository, never()).save(any(ArticleCollect.class));
    }

    @Test
    @DisplayName("取消未收藏的记录返回失败且不执行删除")
    void removeCollectRejectsMissingRecord() {
        when(articleCollectRepository.findByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(articleCollectService.removeCollect(ARTICLE_ID, USER_ID))
            .expectNext(false)
            .verifyComplete();

        verify(articleCollectRepository, never()).deleteRelationById(any());
    }

    @Test
    @DisplayName("取消已收藏的记录返回成功并执行删除")
    void removeCollectDeletesExistingRecord() {
        ArticleCollect relation = new ArticleCollect();
        relation.setId(1L);
        relation.setArticleId(ARTICLE_ID);
        relation.setUserId(USER_ID);
        when(articleCollectRepository.findByArticleIdAndUserId(ARTICLE_ID, USER_ID)).thenReturn(Mono.just(relation));
        when(notificationArticleRepository.findById(ARTICLE_ID)).thenReturn(Mono.empty());
        when(notificationUserRepository.findById(USER_ID)).thenReturn(Mono.empty());
        when(articleCollectRepository.deleteRelationById(1L)).thenReturn(Mono.just(1));
        stubTransactional();

        StepVerifier.create(articleCollectService.removeCollect(ARTICLE_ID, USER_ID))
            .expectNext(true)
            .verifyComplete();

        verify(articleCollectRepository).deleteRelationById(1L);
    }

    @Test
    @DisplayName("没有文章时平均收藏数返回零")
    void getAverageCollectsReturnsZeroWhenNoArticle() {
        when(articleService.getTotalArticles()).thenReturn(Mono.just(0L));
        when(articleCollectRepository.count()).thenReturn(Mono.just(5L));

        StepVerifier.create(articleCollectService.getAverageCollects()).expectNext(0.0).verifyComplete();
    }

    @Test
    @DisplayName("平均收藏数按两位小数四舍五入")
    void getAverageCollectsRoundsToTwoDecimals() {
        when(articleService.getTotalArticles()).thenReturn(Mono.just(3L));
        when(articleCollectRepository.count()).thenReturn(Mono.just(1L));

        StepVerifier.create(articleCollectService.getAverageCollects()).expectNext(0.33).verifyComplete();
    }

    @Test
    @DisplayName("全量同步收藏时按上限抓取最近记录并转换关系视图")
    void getNeo4jSyncCollectsUsesLimitedLatestQuery() {
        ArticleCollect collect = new ArticleCollect();
        collect.setUserId(USER_ID);
        collect.setArticleId(ARTICLE_ID);
        collect.setCreatedTime(COLLECTED_TIME);
        when(articleCollectRepository.findLatestForSync(Defaults.NEO4J_SYNC_LIMIT)).thenReturn(Flux.just(collect));

        StepVerifier.create(articleCollectService.getNeo4jSyncCollects("  "))
            .assertNext(list -> {
                assertThat(list).hasSize(1);
                ArticleRelationSyncVO vo = list.get(0);
                assertThat(vo.getUserId()).isEqualTo(USER_ID);
                assertThat(vo.getArticleId()).isEqualTo(ARTICLE_ID);
                assertThat(vo.getCreatedTime()).isEqualTo(COLLECTED_TIME);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("增量同步收藏时按时间戳过滤")
    void getNeo4jSyncCollectsUsesAfterWhenProvided() {
        when(articleCollectRepository.findLatestAfterForSync(COLLECTED_TIME, Defaults.NEO4J_SYNC_LIMIT))
            .thenReturn(Flux.empty());

        StepVerifier.create(articleCollectService.getNeo4jSyncCollects("2026-02-02T09:00:00"))
            .assertNext(list -> assertThat(list).isEmpty())
            .verifyComplete();
    }

    private void stubTransactional() {
        when(transactionalOperator.transactional(any(Mono.class)))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    @Test
    @DisplayName("用户收藏总数按用户统计")
    void getUserTotalCollectsCountsByUser() {
        when(articleCollectRepository.countByUserId(USER_ID)).thenReturn(Mono.just(4L));

        StepVerifier.create(articleCollectService.getUserTotalCollects(USER_ID)).expectNext(4L).verifyComplete();
    }

    @Test
    @DisplayName("作者文章获收藏总数按其已发布文章统计")
    void getAuthorReceivedCollectsCountsByArticleAuthor() {
        when(articleCollectRepository.countByArticleAuthorId(USER_ID)).thenReturn(Mono.just(2L));

        StepVerifier.create(articleCollectService.getAuthorReceivedCollects(USER_ID)).expectNext(2L).verifyComplete();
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
