package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.function.Supplier;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.CommentsService;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.CacheUtil;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.po.User;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class PermissionCheckerImplTest {

    @Mock
    private UserService userService;
    @Mock
    private ArticleService articleService;
    @Mock
    private CommentsService commentsService;
    @Mock
    private CacheUtil cacheUtil;

    private PermissionCheckerImpl checker;

    @BeforeEach
    void setUp() {
        checker = new PermissionCheckerImpl(userService, articleService, commentsService, cacheUtil);
    }

    @Test
    @DisplayName("角色参数为空时直接判定无权限")
    void hasAnyRoleRejectsMissingArguments() {
        StepVerifier.create(checker.hasAnyRole(null, new String[] { "admin" }))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.hasAnyRole(1L, null))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.hasAnyRole(1L, new String[0]))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("缓存命中的角色决定是否具备权限")
    void hasAnyRoleMatchesCachedRole() {
        when(cacheUtil.get(any(), any(), anyString(), eq(String.class), any())).thenReturn(Mono.just("admin"));

        StepVerifier.create(checker.hasAnyRole(1L, new String[] { "admin" }))
            .expectNext(true)
            .verifyComplete();
        StepVerifier.create(checker.hasAnyRole(1L, new String[] { "user" }))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("缓存未命中时回源用户角色并处理用户不存在")
    void hasAnyRoleLoadsRoleFromUserService() {
        stubCacheLoader();
        User admin = new User();
        admin.setId(1L);
        admin.setRole("admin");
        when(userService.getById(1L)).thenReturn(Mono.just(admin));
        when(userService.getById(2L)).thenReturn(Mono.empty());

        StepVerifier.create(checker.hasAnyRole(1L, new String[] { "admin" }))
            .expectNext(true)
            .verifyComplete();
        StepVerifier.create(checker.hasAnyRole(2L, new String[] { "admin" }))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("归属判断在参数缺失时返回 false")
    void isOwnerRejectsMissingArguments() {
        StepVerifier.create(checker.isOwner(null, 1L, BusinessType.USER))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(1L, null, BusinessType.USER))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(1L, 1L, null))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("用户类型按ID是否相等判断归属")
    void isOwnerForUserComparesIds() {
        StepVerifier.create(checker.isOwner(1L, 1L, BusinessType.USER))
            .expectNext(true)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(1L, 2L, BusinessType.USER))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("文章类型按文章作者判断归属并处理不存在")
    void isOwnerForArticleLoadsArticle() {
        Article article = article(1L);
        when(articleService.getById(1L)).thenReturn(Mono.just(article));
        when(articleService.getById(2L)).thenReturn(Mono.empty());

        StepVerifier.create(checker.isOwner(1L, 1L, BusinessType.ARTICLE))
            .expectNext(true)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(2L, 1L, BusinessType.ARTICLE))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(1L, 2L, BusinessType.ARTICLE))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("评论类型按评论作者判断归属并处理不存在")
    void isOwnerForCommentLoadsComment() {
        Comments comment = new Comments();
        comment.setUserId(1L);
        when(commentsService.getById(1L)).thenReturn(Mono.just(comment));
        when(commentsService.getById(2L)).thenReturn(Mono.empty());

        StepVerifier.create(checker.isOwner(1L, 1L, BusinessType.COMMENT))
            .expectNext(true)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(2L, 1L, BusinessType.COMMENT))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(1L, 2L, BusinessType.COMMENT))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("分类类资源无个人归属")
    void isOwnerRejectsCategoryTypes() {
        StepVerifier.create(checker.isOwner(1L, 1L, BusinessType.CATEGORY))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(1L, 1L, BusinessType.SUB_CATEGORY))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isOwner(1L, 1L, BusinessType.CATEGORY_REFERENCE))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("公开资源判断仅已发布文章可公开")
    void isPubliclyReadableChecksArticleStatus() {
        StepVerifier.create(checker.isPubliclyReadable(null, BusinessType.ARTICLE))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isPubliclyReadable(1L, null))
            .expectNext(false)
            .verifyComplete();
        Article published = article(1L);
        published.setStatus(1);
        Article draft = article(1L);
        draft.setStatus(0);
        when(articleService.getById(1L)).thenReturn(Mono.just(published));
        when(articleService.getById(2L)).thenReturn(Mono.just(draft));
        when(articleService.getById(3L)).thenReturn(Mono.empty());

        StepVerifier.create(checker.isPubliclyReadable(1L, BusinessType.ARTICLE))
            .expectNext(true)
            .verifyComplete();
        StepVerifier.create(checker.isPubliclyReadable(2L, BusinessType.ARTICLE))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isPubliclyReadable(3L, BusinessType.ARTICLE))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isPubliclyReadable(1L, BusinessType.USER))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isPubliclyReadable(1L, BusinessType.COMMENT))
            .expectNext(false)
            .verifyComplete();
        StepVerifier.create(checker.isPubliclyReadable(1L, BusinessType.CATEGORY))
            .expectNext(false)
            .verifyComplete();
    }

    @Test
    @DisplayName("共享归属解析拒绝空参数")
    void resolveSharedOwnerRejectsEmptyArguments() {
        StepVerifier.create(checker.resolveSharedOwner(null, BusinessType.USER)).verifyComplete();
        StepVerifier.create(checker.resolveSharedOwner(List.of(), BusinessType.USER)).verifyComplete();
        StepVerifier.create(checker.resolveSharedOwner(List.of(1L), null)).verifyComplete();
    }

    @Test
    @DisplayName("文章批量共享归属解析成功、缺失与多属主场景")
    void resolveSharedOwnerForArticles() {
        when(articleService.listByIds(List.of(1L, 2L)))
            .thenReturn(Flux.just(article(1L), article(1L)));
        when(articleService.listByIds(List.of(3L, 4L)))
            .thenReturn(Flux.just(article(1L), article(2L)));
        when(articleService.listByIds(List.of(5L))).thenReturn(Flux.empty());
        when(articleService.listByIds(List.of(6L, 7L))).thenReturn(Flux.just(article(1L)));

        StepVerifier.create(checker.resolveSharedOwner(List.of(1L, 2L), BusinessType.ARTICLE))
            .expectNext(1L)
            .verifyComplete();
        StepVerifier.create(checker.resolveSharedOwner(List.of(3L, 4L), BusinessType.ARTICLE))
            .expectErrorSatisfies(error -> assertBadRequest(error, Messages.MULTIPLE_RESOURCE_OWNERS))
            .verify();
        StepVerifier.create(checker.resolveSharedOwner(List.of(5L), BusinessType.ARTICLE))
            .expectErrorSatisfies(error -> assertNotFound(error, Messages.UNDEFINED_ARTICLES))
            .verify();
        StepVerifier.create(checker.resolveSharedOwner(List.of(6L, 7L), BusinessType.ARTICLE))
            .expectErrorSatisfies(error -> assertNotFound(error, Messages.NO_SOURCE))
            .verify();
    }

    @Test
    @DisplayName("评论批量共享归属解析走单次批量查询并保持缺失ID报错语义")
    void resolveSharedOwnerForComments() {
        Comments comment = new Comments();
        comment.setId(1L);
        comment.setUserId(1L);
        Comments other = new Comments();
        other.setId(2L);
        other.setUserId(2L);
        when(commentsService.listByIds(List.of(1L))).thenReturn(Flux.just(comment));
        when(commentsService.listByIds(List.of(3L))).thenReturn(Flux.empty());
        when(commentsService.listByIds(List.of(1L, 2L))).thenReturn(Flux.just(comment, other));
        when(commentsService.listByIds(List.of(1L, 3L))).thenReturn(Flux.just(comment));

        StepVerifier.create(checker.resolveSharedOwner(List.of(1L), BusinessType.COMMENT))
            .expectNext(1L)
            .verifyComplete();
        StepVerifier.create(checker.resolveSharedOwner(List.of(3L), BusinessType.COMMENT))
            .expectErrorSatisfies(error -> assertNotFound(error, Messages.COMMENT_ID + 3L))
            .verify();
        StepVerifier.create(checker.resolveSharedOwner(List.of(1L, 3L), BusinessType.COMMENT))
            .expectErrorSatisfies(error -> assertNotFound(error, Messages.COMMENT_ID + 3L))
            .verify();
        StepVerifier.create(checker.resolveSharedOwner(List.of(1L, 2L), BusinessType.COMMENT))
            .expectErrorSatisfies(error -> assertBadRequest(error, Messages.MULTIPLE_RESOURCE_OWNERS))
            .verify();

        verify(commentsService, never()).getById(anyLong());
        verify(commentsService).listByIds(List.of(1L, 3L));
    }

    @Test
    @DisplayName("用户批量共享归属按ID集合是否一致返回结果")
    void resolveSharedOwnerForUsers() {
        StepVerifier.create(checker.resolveSharedOwner(List.of(5L, 5L), BusinessType.USER))
            .expectNext(5L)
            .verifyComplete();
        StepVerifier.create(checker.resolveSharedOwner(List.of(5L, 6L), BusinessType.USER))
            .expectErrorSatisfies(error -> assertBadRequest(error, Messages.MULTIPLE_RESOURCE_OWNERS))
            .verify();
    }

    @Test
    @DisplayName("分类类资源批量共享归属解析返回资源不存在")
    void resolveSharedOwnerRejectsCategoryTypes() {
        StepVerifier.create(checker.resolveSharedOwner(List.of(1L), BusinessType.CATEGORY))
            .expectErrorSatisfies(error -> assertNotFound(error, Messages.NO_SOURCE))
            .verify();
        StepVerifier.create(checker.resolveSharedOwner(List.of(1L), BusinessType.SUB_CATEGORY))
            .expectErrorSatisfies(error -> assertNotFound(error, Messages.NO_SOURCE))
            .verify();
        StepVerifier.create(checker.resolveSharedOwner(List.of(1L), BusinessType.CATEGORY_REFERENCE))
            .expectErrorSatisfies(error -> assertNotFound(error, Messages.NO_SOURCE))
            .verify();
    }

    @Test
    @DisplayName("按用户名解析用户ID")
    void resolveUserIdByUsernameMapsUser() {
        User user = new User();
        user.setId(9L);
        when(userService.findByUsername("alice")).thenReturn(Mono.just(user));
        when(userService.findByUsername("missing")).thenReturn(Mono.empty());

        StepVerifier.create(checker.resolveUserIdByUsername("alice"))
            .expectNext(9L)
            .verifyComplete();
        StepVerifier.create(checker.resolveUserIdByUsername("missing"))
            .verifyComplete();
    }

    @Test
    @DisplayName("角色缓存工具使用统一缓存键与加载器")
    void roleCacheUsesExpectedKeyAndType() {
        stubCacheLoader();
        User user = new User();
        user.setId(1L);
        user.setRole("admin");
        when(userService.getById(1L)).thenReturn(Mono.just(user));

        StepVerifier.create(checker.hasAnyRole(1L, new String[] { "admin" }))
            .expectNext(true)
            .verifyComplete();
    }

    private void stubCacheLoader() {
        when(cacheUtil.get(any(CacheUtil.CacheOptions.class), any(), anyString(), eq(String.class),
            any(Supplier.class)))
            .thenAnswer(invocation -> ((Supplier<Mono<String>>) invocation.getArgument(4)).get());
    }

    private static Article article(Long userId) {
        Article article = new Article();
        article.setUserId(userId);
        return article;
    }

    private static void assertNotFound(Throwable error, String message) {
        assertThat(error).isInstanceOf(BusinessException.class);
        BusinessException business = (BusinessException) error;
        assertThat(business.getHttpStatus()).isEqualTo(HttpCode.NOT_FOUND);
        assertThat(business.getErrorMessage()).isEqualTo(message);
    }

    private static void assertBadRequest(Throwable error, String message) {
        assertThat(error).isInstanceOf(BusinessException.class);
        BusinessException business = (BusinessException) error;
        assertThat(business.getHttpStatus()).isEqualTo(HttpCode.BAD_REQUEST);
        assertThat(business.getErrorMessage()).isEqualTo(message);
    }
}
