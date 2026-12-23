package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyIterable;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.NotificationOutboxService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.AiCommentsReplaceDTO;
import com.hcsy.spring.entity.dto.CommentCreateDTO;
import com.hcsy.spring.entity.dto.CommentUpdateDTO;
import com.hcsy.spring.entity.dto.CommentsQueryDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.vo.DateCountVO;
import com.hcsy.spring.infra.client.FastAPIClient;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.CommentsRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class CommentsServiceImplTest {

    private static final Long COMMENT_ID = 3L;
    private static final Long ARTICLE_ID = 8L;
    private static final Long NORMAL_USER_ID = 9L;

    @Mock
    private CommentsRepository commentsRepository;
    @Mock
    private ArticleRepository articleRepository;
    @Mock
    private UserRepository userRepository;
    @Mock
    private TransactionalOperator transactionalOperator;

    @Mock
    private FastAPIClient fastAPIClient;

    private CommentsServiceImpl commentsService;

    @Mock
    private NotificationOutboxService notificationOutboxService;

    @BeforeEach
    void setUp() {
        commentsService = new CommentsServiceImpl(commentsRepository, articleRepository, userRepository,
            transactionalOperator, fastAPIClient, notificationOutboxService);
    }

    @Test
    @DisplayName("创建评论时解析文章与用户并保存关联主键")
    void createCommentResolvesRelationsAndSaves() {
        Article article = new Article();
        article.setId(ARTICLE_ID);
        article.setUserId(99L);
        User author = user(NORMAL_USER_ID, "user");
        when(articleRepository.findFirstByTitleAndStatus("文章", 1)).thenReturn(Mono.just(article));
        when(userRepository.findByName("alice")).thenReturn(Mono.just(author));
        when(commentsRepository.save(any(Comments.class)))
            .thenAnswer(invocation -> {
                Comments saved = invocation.getArgument(0);
                saved.setId(COMMENT_ID);
                return Mono.just(saved);
            });
        when(notificationOutboxService.enqueue(any(), any(), any())).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(commentsService.createComment(new CommentCreateDTO("内容", 5D, "文章", "alice")))
            .assertNext(saved -> {
                assertThat(saved.getArticleId()).isEqualTo(ARTICLE_ID);
                assertThat(saved.getUserId()).isEqualTo(NORMAL_USER_ID);
                assertThat(saved.getContent()).isEqualTo("内容");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("创建评论时文章不存在则不保存")
    void createCommentSkipsSaveWhenArticleMissing() {
        when(articleRepository.findFirstByTitleAndStatus("不存在", 1)).thenReturn(Mono.empty());
        when(userRepository.findByName("alice")).thenReturn(Mono.just(user(NORMAL_USER_ID, "user")));

        StepVerifier.create(commentsService.createComment(new CommentCreateDTO("内容", 5D, "不存在", "alice")))
            .verifyComplete();

        verify(commentsRepository, never()).save(any(Comments.class));
    }

    @Test
    @DisplayName("更新评论时关联名不存在则不更新原评论")
    void updateCommentSkipsWriteWhenRelatedNameMissing() {
        CommentUpdateDTO dto = new CommentUpdateDTO(3);
        dto.setArticleTitle("不存在");
        dto.setUsername("alice");
        dto.setContent("新内容");
        dto.setStar(5D);
        when(articleRepository.findFirstByTitleAndStatus("不存在", 1)).thenReturn(Mono.empty());
        when(userRepository.findByName("alice")).thenReturn(Mono.just(user(NORMAL_USER_ID, "user")));

        StepVerifier.create(commentsService.updateComment(dto)).verifyComplete();

        verify(commentsRepository, never()).findById(any(Long.class));
    }

    @Test
    @DisplayName("评论详情缺失用户时补默认名称")
    void getCommentDetailUsesDefaultsForMissingRelations() {
        when(commentsRepository.findById(COMMENT_ID)).thenReturn(Mono.just(comment(NORMAL_USER_ID)));
        when(userRepository.findById(NORMAL_USER_ID)).thenReturn(Mono.empty());
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article(1, "文章")));

        StepVerifier.create(commentsService.getCommentDetail(COMMENT_ID))
            .assertNext(detail -> {
                assertThat(detail.getUsername()).isEqualTo(Defaults.DEFAULT_USER);
                assertThat(detail.getArticleTitle()).isEqualTo("文章");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("草稿文章的评论详情不返回")
    void getCommentDetailSkipsDraftArticle() {
        when(commentsRepository.findById(COMMENT_ID)).thenReturn(Mono.just(comment(NORMAL_USER_ID)));
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article(0, "草稿")));

        StepVerifier.create(commentsService.getCommentDetail(COMMENT_ID)).verifyComplete();

        verify(userRepository, never()).findById(any(Long.class));
    }

    @Test
    @DisplayName("评论分页详情批量补全用户与文章名称")
    void listCommentDetailsEnrichesRelations() {
        PageDTO<Comments> page = new PageDTO<>();
        page.setTotal(1L);
        page.setRecords(List.of(comment(NORMAL_USER_ID)));
        User author = user(NORMAL_USER_ID, "user");
        author.setName("alice");
        Article article = new Article();
        article.setId(ARTICLE_ID);
        article.setTitle("文章");
        article.setStatus(1);
        when(userRepository.findAllById(anyIterable())).thenReturn(Flux.just(author));
        when(articleRepository.findAllById(anyIterable())).thenReturn(Flux.just(article));

        StepVerifier.create(commentsService.listCommentDetails(page))
            .assertNext(result -> {
                assertThat(result.getTotal()).isEqualTo(1L);
                assertThat(result.getList()).hasSize(1);
                assertThat(result.getList().get(0).getUsername()).isEqualTo("alice");
                assertThat(result.getList().get(0).getArticleTitle()).isEqualTo("文章");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("草稿文章的评论不进入分页结果")
    void listCommentDetailsHidesDraftComments() {
        PageDTO<Comments> page = new PageDTO<>();
        page.setTotal(1L);
        page.setRecords(List.of(comment(NORMAL_USER_ID)));
        when(userRepository.findAllById(anyIterable()))
            .thenReturn(Flux.just(user(NORMAL_USER_ID, "alice")));
        when(articleRepository.findAllById(anyIterable()))
            .thenReturn(Flux.just(article(0, "草稿")));

        StepVerifier.create(commentsService.listCommentDetails(page))
            .assertNext(result -> assertThat(result.getList()).isEmpty())
            .verifyComplete();
    }

    @Test
    @DisplayName("内部评论同步按字段映射且保留评论主键")
    void getCommentSyncByIdsMapsRecords() {
        Comments source = comment(NORMAL_USER_ID);
        source.setStar(8D);
        when(commentsRepository.findAllById(List.of(COMMENT_ID))).thenReturn(Flux.just(source));

        StepVerifier.create(commentsService.getCommentSyncByIds(List.of(COMMENT_ID)))
            .assertNext(records -> {
                assertThat(records).hasSize(1);
                assertThat(records.get(0).getId()).isEqualTo(COMMENT_ID);
                assertThat(records.get(0).getUserId()).isEqualTo(NORMAL_USER_ID);
                assertThat(records.get(0).getArticleId()).isEqualTo(ARTICLE_ID);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("更新不存在的评论返回未找到且不落库")
    void updateRejectsMissingComment() {
        Comments incoming = new Comments();
        incoming.setId(COMMENT_ID);
        when(commentsRepository.findById(COMMENT_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(commentsService.update(incoming))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND,
                Messages.COMMENT_ID + COMMENT_ID))
            .verify();

        verify(commentsRepository, never()).save(any(Comments.class));
    }

    @Test
    @DisplayName("更新评论只允许改内容与评分并保留归属与创建时间")
    void updateKeepsOwnershipFields() {
        LocalDateTime createTime = LocalDateTime.parse("2026-01-01T10:00:00");
        Comments existing = comment(NORMAL_USER_ID);
        existing.setCreateTime(createTime);

        Comments incoming = new Comments();
        incoming.setId(COMMENT_ID);
        incoming.setContent("更新后的内容");
        incoming.setStar(5D);
        incoming.setUserId(999L);
        incoming.setArticleId(999L);

        when(commentsRepository.findById(COMMENT_ID)).thenReturn(Mono.just(existing));
        stubTransactional();
        when(commentsRepository.save(any(Comments.class)))
            .thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));

        StepVerifier.create(commentsService.update(incoming))
            .assertNext(saved -> {
                assertThat(saved.getContent()).isEqualTo("更新后的内容");
                assertThat(saved.getStar()).isEqualTo(5D);
                assertThat(saved.getUserId()).isEqualTo(NORMAL_USER_ID);
                assertThat(saved.getArticleId()).isEqualTo(ARTICLE_ID);
                assertThat(saved.getCreateTime()).isEqualTo(createTime);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("删除不存在的评论返回未找到")
    void deleteCommentRejectsMissingComment() {
        when(commentsRepository.findById(COMMENT_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(commentsService.deleteComment(COMMENT_ID))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND,
                Messages.COMMENT_ID + COMMENT_ID))
            .verify();

        verify(commentsRepository, never()).delete(any(Comments.class));
    }

    @Test
    @DisplayName("批量删除时空入参直接完成且不开启事务")
    void deleteCommentsSkipsEmptyInput() {
        StepVerifier.create(commentsService.deleteComments(List.of())).verifyComplete();
        StepVerifier.create(commentsService.deleteComments(null)).verifyComplete();

        verify(transactionalOperator, never()).transactional(any(Mono.class));
        verify(commentsRepository, never()).deleteAllById(anyIterable());
    }

    @Test
    @DisplayName("批量删除时存在不存在的评论则整体拒绝")
    void deleteCommentsRejectsPartiallyMissingComments() {
        when(commentsRepository.findAllById(List.of(1L, 2L))).thenReturn(Flux.just(comment(NORMAL_USER_ID)));
        when(commentsRepository.deleteAllById(List.of(1L, 2L))).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(commentsService.deleteComments(List.of(1L, 2L)))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_COMMENTS))
            .verify();

        verify(commentsRepository).findAllById(List.of(1L, 2L));
    }

    @Test
    @DisplayName("按 ID 批量查询时空入参直接返回空流")
    void listByIdsSkipsEmptyInput() {
        StepVerifier.create(commentsService.listByIds(List.of())).verifyComplete();
        StepVerifier.create(commentsService.listByIds(null)).verifyComplete();

        verify(commentsRepository, never()).findAllById(anyIterable());
    }

    @Test
    @DisplayName("按文章查询评论时没有普通用户直接返回空分页")
    void listCommentsByArticleIdReturnsEmptyWithoutNormalUsers() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article(1, "文章")));
        when(userRepository.findIdsByRoleNot(Defaults.AI_ROLE)).thenReturn(Flux.empty());

        StepVerifier.create(commentsService.listCommentsByArticleId(1, 10, ARTICLE_ID, "star"))
            .assertNext(page -> {
                assertThat(page.getRecords()).isEmpty();
                assertThat(page.getTotal()).isZero();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("草稿文章不返回任何评论")
    void listCommentsByArticleIdReturnsEmptyForDraftArticle() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article(0, "草稿")));

        StepVerifier.create(commentsService.listCommentsByArticleId(1, 10, ARTICLE_ID, "star"))
            .assertNext(page -> {
                assertThat(page.getRecords()).isEmpty();
                assertThat(page.getTotal()).isZero();
            })
            .verifyComplete();

        verify(userRepository, never()).findIdsByRoleNot(Defaults.AI_ROLE);
    }

    @Test
    @DisplayName("AI 评论筛选在没有 AI 用户时直接返回空分页")
    void listAiCommentsWithFilterReturnsEmptyWithoutAiUsers() {
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of()));

        StepVerifier.create(commentsService.listAICommentsWithFilter(1, 10, new CommentsQueryDTO()))
            .assertNext(page -> assertThat(page.getRecords()).isEmpty())
            .verifyComplete();
    }

    @Test
    @DisplayName("没有 AI 用户时 AI 评论数直接返回零")
    void getAiCommentsNumReturnsZeroWithoutAiUsers() {
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of()));

        StepVerifier.create(commentsService.getAiCommentsNumByArticleId(ARTICLE_ID))
            .expectNext(0L)
            .verifyComplete();

        verify(commentsRepository, never()).countByArticleIdAndUserIdIn(any(), anyList());
    }

    @Test
    @DisplayName("没有 AI 用户时删除 AI 评论直接完成且不访问评论表")
    void deleteAiCommentsSkipsWithoutAiUsers() {
        when(userRepository.findIdsByRole(Defaults.AI_ROLE)).thenReturn(Flux.empty());

        StepVerifier.create(commentsService.deleteAiCommentsByArticleId(ARTICLE_ID)).verifyComplete();

        verify(commentsRepository, never()).deleteByArticleIdAndUserIdIn(any(), anyList());
    }

    @Test
    @DisplayName("用户评论总数按用户统计")
    void getUserTotalCommentsCountsByUser() {
        when(commentsRepository.countByUserId(NORMAL_USER_ID)).thenReturn(Mono.just(6L));

        StepVerifier.create(commentsService.getUserTotalComments(NORMAL_USER_ID))
            .expectNext(6L)
            .verifyComplete();
    }

    @Test
    @DisplayName("AI 作者创建评论不投递互动通知")
    void createCommentForAiAuthorSkipsNotification() {
        Article article = new Article();
        article.setId(ARTICLE_ID);
        article.setUserId(99L);
        article.setTitle("文章");
        User aiAuthor = user(NORMAL_USER_ID, Defaults.AI_ROLE);
        aiAuthor.setName("ai-bot");
        when(articleRepository.findFirstByTitleAndStatus("文章", 1)).thenReturn(Mono.just(article));
        when(userRepository.findByName("ai-bot")).thenReturn(Mono.just(aiAuthor));
        when(commentsRepository.save(any(Comments.class))).thenAnswer(invocation -> {
            Comments saved = invocation.getArgument(0);
            saved.setId(COMMENT_ID);
            return Mono.just(saved);
        });
        stubTransactional();

        StepVerifier.create(commentsService.createComment(new CommentCreateDTO("内容", 5D, "文章", "ai-bot")))
            .assertNext(saved -> assertThat(saved.getUserId()).isEqualTo(NORMAL_USER_ID))
            .verifyComplete();

        verify(notificationOutboxService, never()).enqueue(any(), any(), any());
    }

    @Test
    @DisplayName("更新评论解析关联后写入新内容与评分")
    void updateCommentResolvesRelationsAndSaves() {
        Article article = article(1, "文章");
        CommentUpdateDTO dto = new CommentUpdateDTO();
        dto.setId(COMMENT_ID.intValue());
        dto.setArticleTitle("文章");
        dto.setUsername("alice");
        dto.setContent("新内容");
        dto.setStar(8D);
        Comments existing = comment(NORMAL_USER_ID);
        when(articleRepository.findFirstByTitleAndStatus("文章", 1)).thenReturn(Mono.just(article));
        when(userRepository.findByName("alice")).thenReturn(Mono.just(user(NORMAL_USER_ID, "user")));
        when(commentsRepository.findById(COMMENT_ID.longValue())).thenReturn(Mono.just(existing));
        stubTransactional();
        when(commentsRepository.save(any(Comments.class)))
            .thenAnswer(invocation -> Mono.just(invocation.getArgument(0)));

        StepVerifier.create(commentsService.updateComment(dto))
            .assertNext(saved -> {
                assertThat(saved.getContent()).isEqualTo("新内容");
                assertThat(saved.getStar()).isEqualTo(8D);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("评论详情补全存在的用户名称与头像")
    void getCommentDetailMapsExistingUser() {
        Comments source = comment(NORMAL_USER_ID);
        source.setContent("内容");
        User author = user(NORMAL_USER_ID, "user");
        author.setName("alice");
        author.setImg("avatar");
        when(commentsRepository.findById(COMMENT_ID)).thenReturn(Mono.just(source));
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article(1, "文章")));
        when(userRepository.findById(NORMAL_USER_ID)).thenReturn(Mono.just(author));

        StepVerifier.create(commentsService.getCommentDetail(COMMENT_ID))
            .assertNext(detail -> {
                assertThat(detail.getUsername()).isEqualTo("alice");
                assertThat(detail.getPic()).isEqualTo("avatar");
                assertThat(detail.getArticleTitle()).isEqualTo("文章");
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("AI 评论详情按配置用户补全作者与默认值")
    void listAiCommentDetailsMapsUsers() {
        Comments byConfigured = comment(10L);
        byConfigured.setId(1L);
        Comments byUnknown = comment(99L);
        byUnknown.setId(2L);
        User aiUser = user(10L, Defaults.AI_ROLE);
        aiUser.setName("ai-writer");
        aiUser.setImg("ai-avatar");
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(article(1, "文章")));
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of(10L)));
        when(userRepository.findByRoleOrderByIdAsc(Defaults.AI_ROLE)).thenReturn(Flux.just(aiUser));
        when(commentsRepository.findByArticleIdAndUserIdInOrderByCreateTimeDesc(ARTICLE_ID, List.of(10L)))
            .thenReturn(Flux.just(byConfigured, byUnknown));
        when(userRepository.findAllById(anyIterable())).thenReturn(Flux.just(aiUser));

        StepVerifier.create(commentsService.listAICommentDetailsByArticleId(ARTICLE_ID))
            .assertNext(list -> {
                assertThat(list).hasSize(2);
                assertThat(list.get(0).getAiType()).isEqualTo("ai-writer");
                assertThat(list.get(0).getPic()).isEqualTo("ai-avatar");
                assertThat(list.get(1).getAiType()).isEqualTo(Defaults.DEFAULT_AI);
                assertThat(list.get(1).getPic()).isNull();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("文章 AI 评论流在未配置AI用户与草稿文章时为空")
    void listAiCommentsByArticleIdReturnsEmptyForDraftOrNoAiUsers() {
        when(articleRepository.findById(1L)).thenReturn(Mono.just(draftArticle(1L)));
        when(articleRepository.findById(2L)).thenReturn(Mono.just(publishedArticle(2L)));
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of()));

        StepVerifier.create(commentsService.listAICommentsByArticleId(1L)).verifyComplete();
        StepVerifier.create(commentsService.listAICommentsByArticleId(2L)).verifyComplete();

        verify(commentsRepository, never()).findByArticleIdAndUserIdInOrderByCreateTimeDesc(any(), anyList());
    }

    @Test
    @DisplayName("文章 AI 评论流查询配置作者评论")
    void listAiCommentsByArticleIdReturnsConfiguredComments() {
        Comments source = comment(10L);
        User aiUser = user(10L, Defaults.AI_ROLE);
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(publishedArticle(ARTICLE_ID)));
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of(10L)));
        when(userRepository.findByRoleOrderByIdAsc(Defaults.AI_ROLE)).thenReturn(Flux.just(aiUser));
        when(commentsRepository.findByArticleIdAndUserIdInOrderByCreateTimeDesc(ARTICLE_ID, List.of(10L)))
            .thenReturn(Flux.just(source));

        StepVerifier.create(commentsService.listAICommentsByArticleId(ARTICLE_ID))
            .expectNext(source)
            .verifyComplete();
    }

    @Test
    @DisplayName("普通评论条件筛选按用户名文章标题与内容拼装查询")
    void listCommentsWithFilterAppliesUserArticleAndContentFilters() {
        CommentsQueryDTO query = new CommentsQueryDTO();
        query.setPage(2);
        query.setSize(5);
        query.setUsername("bob");
        query.setArticleTitle("标题");
        query.setContent("内容");
        when(userRepository.findByNameContaining("bob"))
            .thenReturn(Flux.just(user(5L, "user")));
        when(articleRepository.findByTitleContainingAndStatus("标题", 1))
            .thenReturn(Flux.just(publishedArticle(ARTICLE_ID)));
        when(commentsRepository.findFiltered(List.of(5L), true, List.of(ARTICLE_ID), "%内容%", false, 5, 5L))
            .thenReturn(Flux.just(comment(5L)));
        when(commentsRepository.countFiltered(List.of(5L), true, List.of(ARTICLE_ID), "%内容%"))
            .thenReturn(Mono.just(1L));

        StepVerifier.create(commentsService.listCommentsWithFilter(2, 5, query))
            .assertNext(page -> {
                assertThat(page.getCurrent()).isEqualTo(2L);
                assertThat(page.getSize()).isEqualTo(5L);
                assertThat(page.getTotal()).isEqualTo(1L);
                assertThat(page.getRecords()).hasSize(1);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("文章标题筛选无匹配文章时返回空分页")
    void listCommentsWithFilterReturnsEmptyWhenArticleFilterEmpty() {
        CommentsQueryDTO query = new CommentsQueryDTO();
        query.setArticleTitle("不存在");
        when(userRepository.findIdsByRoleNot(Defaults.AI_ROLE)).thenReturn(Flux.just(5L));
        when(articleRepository.findByTitleContainingAndStatus("不存在", 1)).thenReturn(Flux.empty());

        StepVerifier.create(commentsService.listCommentsWithFilter(1, 10, query))
            .assertNext(page -> {
                assertThat(page.getRecords()).isEmpty();
                assertThat(page.getTotal()).isZero();
            })
            .verifyComplete();

        verify(commentsRepository, never()).findFiltered(anyList(), eq(true), anyList(), any(), eq(false),
            eq(10), eq(0L));
    }

    @Test
    @DisplayName("普通评论默认筛选不限制文章与内容")
    void listCommentsWithFilterUsesDefaults() {
        when(userRepository.findIdsByRoleNot(Defaults.AI_ROLE)).thenReturn(Flux.just(5L));
        when(commentsRepository.findFiltered(List.of(5L), false, List.of(0L), null, false, 1, 0L))
            .thenReturn(Flux.empty());
        when(commentsRepository.countFiltered(List.of(5L), false, List.of(0L), null)).thenReturn(Mono.just(0L));

        StepVerifier.create(commentsService.listCommentsWithFilter(0, 0, new CommentsQueryDTO()))
            .assertNext(page -> {
                assertThat(page.getRecords()).isEmpty();
                assertThat(page.getTotal()).isZero();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("AI 评论筛选按用户名与作者ID过滤配置用户")
    void listAiCommentsWithFilterFiltersByAuthorAndUsername() {
        CommentsQueryDTO query = new CommentsQueryDTO();
        query.setUsername("ai");
        query.setAuthorId(10L);
        User configured = user(10L, Defaults.AI_ROLE);
        User notConfigured = user(11L, Defaults.AI_ROLE);
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of(10L, 11L)));
        when(userRepository.findByNameContaining("ai")).thenReturn(Flux.just(configured, notConfigured));
        when(commentsRepository.findFiltered(List.of(10L), false, List.of(0L), null, false, 10, 0L))
            .thenReturn(Flux.just(comment(10L)));
        when(commentsRepository.countFiltered(List.of(10L), false, List.of(0L), null)).thenReturn(Mono.just(1L));

        StepVerifier.create(commentsService.listAICommentsWithFilter(1, 10, query))
            .assertNext(page -> assertThat(page.getTotal()).isEqualTo(1L))
            .verifyComplete();
    }

    @Test
    @DisplayName("AI 评论筛选在作者不匹配时返回空分页")
    void listAiCommentsWithFilterReturnsEmptyWhenAuthorMismatch() {
        CommentsQueryDTO query = new CommentsQueryDTO();
        query.setAuthorId(99L);
        User configured = user(10L, Defaults.AI_ROLE);
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of(10L)));
        when(userRepository.findByRoleOrderByIdAsc(Defaults.AI_ROLE)).thenReturn(Flux.just(configured));

        StepVerifier.create(commentsService.listAICommentsWithFilter(1, 10, query))
            .assertNext(page -> assertThat(page.getRecords()).isEmpty())
            .verifyComplete();
    }

    @Test
    @DisplayName("按文章与按用户分页查询评论成功命中普通用户")
    void listCommentsByArticleAndUserQueryPages() {
        when(articleRepository.findById(ARTICLE_ID)).thenReturn(Mono.just(publishedArticle(ARTICLE_ID)));
        when(userRepository.findIdsByRoleNot(Defaults.AI_ROLE)).thenReturn(Flux.just(5L));
        when(commentsRepository.findFiltered(List.of(5L), true, List.of(ARTICLE_ID), null, true, 10, 0L))
            .thenReturn(Flux.just(comment(5L)));
        when(commentsRepository.countFiltered(List.of(5L), true, List.of(ARTICLE_ID), null))
            .thenReturn(Mono.just(1L));
        when(commentsRepository.findFiltered(List.of(NORMAL_USER_ID), false, List.of(0L), null, false, 10, 0L))
            .thenReturn(Flux.empty());
        when(commentsRepository.countFiltered(List.of(NORMAL_USER_ID), false, List.of(0L), null))
            .thenReturn(Mono.just(0L));

        StepVerifier.create(commentsService.listCommentsByArticleId(1, 10, ARTICLE_ID, "star"))
            .assertNext(page -> assertThat(page.getTotal()).isEqualTo(1L))
            .verifyComplete();
        StepVerifier.create(commentsService.listCommentsByUserId(1, 10, NORMAL_USER_ID))
            .assertNext(page -> assertThat(page.getTotal()).isZero())
            .verifyComplete();
    }

    @Test
    @DisplayName("替换 AI 评论拒绝同一作者多条评论")
    void replaceAiCommentsRejectsDuplicateAuthors() {
        AiCommentsReplaceDTO dto = new AiCommentsReplaceDTO(List.of(
            new AiCommentsReplaceDTO.Item(10L, "一", 5D),
            new AiCommentsReplaceDTO.Item(10L, "二", 6D)));

        StepVerifier.create(commentsService.replaceAiComments(ARTICLE_ID, dto))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST, "同一作者只能提交一条 AI 评论"))
            .verify();

        verify(articleRepository, never()).lockById(any());
    }

    @Test
    @DisplayName("替换 AI 评论文章不存在时返回未找到")
    void replaceAiCommentsRejectsMissingArticle() {
        AiCommentsReplaceDTO dto = new AiCommentsReplaceDTO(List.of(
            new AiCommentsReplaceDTO.Item(10L, "一", 5D)));
        when(articleRepository.lockById(ARTICLE_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(commentsService.replaceAiComments(ARTICLE_ID, dto))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, "文章不存在"))
            .verify();
    }

    @Test
    @DisplayName("替换 AI 评论作者无效时返回参数错误")
    void replaceAiCommentsRejectsInvalidAuthor() {
        AiCommentsReplaceDTO dto = new AiCommentsReplaceDTO(List.of(
            new AiCommentsReplaceDTO.Item(10L, "一", 5D)));
        when(articleRepository.lockById(ARTICLE_ID)).thenReturn(Mono.just(ARTICLE_ID));
        when(userRepository.findAllById(anyIterable())).thenReturn(Flux.just(user(10L, "user")));
        stubTransactional();

        StepVerifier.create(commentsService.replaceAiComments(ARTICLE_ID, dto))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.BAD_REQUEST, "AI 评论作者无效"))
            .verify();
    }

    @Test
    @DisplayName("替换 AI 评论先删除旧评论再保存新评论")
    void replaceAiCommentsDeletesOldAndSavesNew() {
        AiCommentsReplaceDTO dto = new AiCommentsReplaceDTO(List.of(
            new AiCommentsReplaceDTO.Item(10L, "新评论", 9D)));
        User aiUser = user(10L, Defaults.AI_ROLE);
        when(articleRepository.lockById(ARTICLE_ID)).thenReturn(Mono.just(ARTICLE_ID));
        when(userRepository.findAllById(anyIterable())).thenReturn(Flux.just(aiUser));
        when(commentsRepository.deleteByArticleIdAndUserIdIn(ARTICLE_ID, List.of(10L))).thenReturn(Mono.just(1));
        when(commentsRepository.saveAll(anyIterable())).thenReturn(Flux.empty());
        stubTransactional();

        StepVerifier.create(commentsService.replaceAiComments(ARTICLE_ID, dto)).verifyComplete();

        verify(commentsRepository).deleteByArticleIdAndUserIdIn(ARTICLE_ID, List.of(10L));
        verify(commentsRepository).saveAll(anyIterable());
    }

    @Test
    @DisplayName("月度评论趋势按日期聚合与统计总数")
    void getMonthlyCommentTrendAggregatesRows() {
        when(commentsRepository.countMonthlyByUserIdGroupByDate(eq(NORMAL_USER_ID), any(), any()))
            .thenReturn(Flux.just(new DateCountVO(LocalDate.of(2026, 1, 1), 2L),
                new DateCountVO(LocalDate.of(2026, 1, 2), 3L)));

        StepVerifier.create(commentsService.getMonthlyCommentTrend(NORMAL_USER_ID))
            .assertNext(result -> {
                List<?> trends = (List<?>) result.getData().get("daily_trends");
                assertThat(trends).hasSize(2);
                assertThat(result.getData().get("total")).isEqualTo(5L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("Neo4j 全量同步评论包含非空与空列表")
    void getNeo4jSyncCommentsHandlesFullSync() {
        when(commentsRepository.findLatestForSync(Defaults.NEO4J_SYNC_LIMIT))
            .thenReturn(Flux.just(comment(NORMAL_USER_ID)))
            .thenReturn(Flux.empty());

        StepVerifier.create(commentsService.getNeo4jSyncComments(null))
            .assertNext(list -> assertThat(list).hasSize(1))
            .verifyComplete();
        StepVerifier.create(commentsService.getNeo4jSyncComments("  "))
            .assertNext(list -> assertThat(list).isEmpty())
            .verifyComplete();
    }

    @Test
    @DisplayName("Neo4j 增量同步评论按时间解析并返回列表")
    void getNeo4jSyncCommentsHandlesIncrementalSync() {
        LocalDateTime after = LocalDateTime.parse("2026-01-01T00:00:00");
        when(commentsRepository.findLatestAfterForSync(after, Defaults.NEO4J_SYNC_LIMIT))
            .thenReturn(Flux.just(comment(NORMAL_USER_ID)))
            .thenReturn(Flux.empty());

        StepVerifier.create(commentsService.getNeo4jSyncComments("2026-01-01T00:00:00"))
            .assertNext(list -> assertThat(list).hasSize(1))
            .verifyComplete();
        StepVerifier.create(commentsService.getNeo4jSyncComments("2026-01-01T00:00:00"))
            .assertNext(list -> assertThat(list).isEmpty())
            .verifyComplete();
    }

    @Test
    @DisplayName("存在 AI 用户时统计并删除 AI 评论")
    void aiCommentCountAndDeleteWhenAiUsersExist() {
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of(10L)));
        when(userRepository.findByRoleOrderByIdAsc(Defaults.AI_ROLE))
            .thenReturn(Flux.just(user(10L, Defaults.AI_ROLE)));
        when(commentsRepository.countByArticleIdAndUserIdIn(ARTICLE_ID, List.of(10L)))
            .thenReturn(Mono.just(4L));
        when(userRepository.findIdsByRole(Defaults.AI_ROLE)).thenReturn(Flux.just(10L));
        when(commentsRepository.deleteByArticleIdAndUserIdIn(ARTICLE_ID, List.of(10L))).thenReturn(Mono.just(2));

        StepVerifier.create(commentsService.getAiCommentsNumByArticleId(ARTICLE_ID))
            .expectNext(4L)
            .verifyComplete();
        StepVerifier.create(commentsService.deleteAiCommentsByArticleId(ARTICLE_ID)).verifyComplete();
    }

    @Test
    @DisplayName("AI 评论数为空时默认为零")
    void aiCommentCountDefaultsToZero() {
        when(fastAPIClient.getConfiguredAiUserIds()).thenReturn(Mono.just(Set.of(10L)));
        when(userRepository.findByRoleOrderByIdAsc(Defaults.AI_ROLE))
            .thenReturn(Flux.just(user(10L, Defaults.AI_ROLE)));
        when(commentsRepository.countByArticleIdAndUserIdIn(ARTICLE_ID, List.of(10L))).thenReturn(Mono.empty());

        StepVerifier.create(commentsService.getAiCommentsNumByArticleId(ARTICLE_ID))
            .expectNext(0L)
            .verifyComplete();
    }

    @Test
    @DisplayName("批量删除评论过滤空ID并按去重结果删除")
    void deleteCommentsNormalizesAndDeletes() {
        when(commentsRepository.findAllById(List.of(1L, 2L)))
            .thenReturn(Flux.just(comment(NORMAL_USER_ID), comment(NORMAL_USER_ID)));
        when(commentsRepository.deleteAllById(List.of(1L, 2L))).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(commentsService.deleteComments(Arrays.asList(1L, null, 1L, 2L))).verifyComplete();

        verify(commentsRepository).deleteAllById(List.of(1L, 2L));
    }

    @Test
    @DisplayName("直接保存评论通过事务委托仓储")
    void saveDelegatesToRepositoryInTransaction() {
        Comments comment = comment(NORMAL_USER_ID);
        when(commentsRepository.save(comment)).thenReturn(Mono.just(comment));
        stubTransactional();

        StepVerifier.create(commentsService.save(comment))
            .expectNext(comment)
            .verifyComplete();
    }

    private Article publishedArticle(Long id) {
        Article article = article(1, "文章");
        article.setId(id);
        return article;
    }

    private Article draftArticle(Long id) {
        Article article = article(0, "草稿");
        article.setId(id);
        return article;
    }

    private void stubTransactional() {
        when(transactionalOperator.transactional(any(Mono.class)))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    private Comments comment(Long userId) {
        Comments comments = new Comments();
        comments.setId(COMMENT_ID);
        comments.setUserId(userId);
        comments.setArticleId(ARTICLE_ID);
        return comments;
    }

    private User user(Long id, String role) {
        User user = new User();
        user.setId(id);
        user.setRole(role);
        return user;
    }

    /**
     * 构造指定发布状态的文章实体
     */
    private Article article(int status, String title) {
        Article article = new Article();
        article.setId(ARTICLE_ID);
        article.setTitle(title);
        article.setStatus(status);
        return article;
    }

    private boolean isBusinessError(Throwable error, int expectedStatus, String expectedMessage) {
        return error instanceof BusinessException businessException
            && businessException.getHttpStatus() == expectedStatus
            && expectedMessage.equals(businessException.getErrorMessage());
    }
}
