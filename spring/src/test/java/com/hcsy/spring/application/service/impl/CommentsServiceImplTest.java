package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyIterable;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDateTime;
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
import com.hcsy.spring.entity.dto.CommentCreateDTO;
import com.hcsy.spring.entity.dto.CommentUpdateDTO;
import com.hcsy.spring.entity.dto.CommentsQueryDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.po.User;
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
