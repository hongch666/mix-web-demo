package com.hcsy.spring.web.graphql;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.AdditionalMatchers.aryEq;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyCollection;
import static org.mockito.ArgumentMatchers.anyList;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.util.List;
import java.util.Map;
import java.util.Set;

import org.assertj.core.api.ThrowableAssert.ThrowingCallable;
import org.junit.jupiter.api.Test;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.core.io.ClassPathResource;
import org.springframework.graphql.data.federation.FederationSchemaFactory;
import org.springframework.graphql.data.method.annotation.support.AnnotatedControllerConfigurer;
import org.springframework.graphql.execution.DefaultBatchLoaderRegistry;
import org.springframework.graphql.execution.DefaultExecutionGraphQlService;
import org.springframework.graphql.execution.GraphQlSource;
import org.springframework.graphql.support.DefaultExecutionGraphQlRequest;

import com.hcsy.spring.application.service.ArticleCollectService;
import com.hcsy.spring.application.service.ArticleLikeService;
import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.CategoryService;
import com.hcsy.spring.application.service.CommentsService;
import com.hcsy.spring.application.service.FocusService;
import com.hcsy.spring.application.service.PermissionChecker;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.common.constants.BusinessType;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.po.Category;
import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.vo.AICommentsVO;
import com.hcsy.spring.entity.vo.ArticleWithCategoryVO;
import com.hcsy.spring.entity.vo.CommentsVO;
import com.hcsy.spring.entity.vo.PageVO;
import com.hcsy.spring.entity.vo.SubCategoryWithParentVO;
import com.hcsy.spring.entity.vo.UserVO;

import graphql.scalars.ExtendedScalars;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

class ReadQueriesTest {
    @Test
    void resolvesFederatedUserRepresentationsInOneBatchAndPreservesOrder() {
        var ada = new User();
        ada.setId(11L);
        ada.setName("Ada");
        var grace = new User();
        grace.setId(22L);
        grace.setName("Grace");
        var users = mock(UserService.class);
        when(users.listByIds(anyCollection())).thenReturn(Flux.just(ada, grace));
        var focus = mock(FocusService.class);
        when(focus.getFollowerCountsByUserIds(List.of(22L, 11L))).thenReturn(Mono.just(Map.of(22L, 3L)));
        when(focus.listFocusedUserIds(42L, List.of(22L, 11L))).thenReturn(Mono.just(Set.of(11L)));

        try (var context = new AnnotationConfigApplicationContext()) {
            context.registerBean(AnnotatedControllerConfigurer.class);
            context.registerBean(FederationSchemaFactory.class);
            context.registerBean(DefaultBatchLoaderRegistry.class);
            context.registerBean(ReadQueries.class, () -> new ReadQueries(
                mock(ArticleService.class), mock(ArticleLikeService.class), mock(ArticleCollectService.class),
                mock(CommentsService.class), users, focus,
                mock(CategoryService.class), mock(PermissionChecker.class)));
            context.refresh();

            var source = GraphQlSource.schemaResourceBuilder()
                .schemaResources(new ClassPathResource("graphql/query.graphqls"))
                .schemaFactory(context.getBean(FederationSchemaFactory.class)::createGraphQLSchema)
                .configureRuntimeWiring(context.getBean(AnnotatedControllerConfigurer.class))
                .configureRuntimeWiring(wiring -> wiring.scalar(ExtendedScalars.GraphQLLong))
                .build();
            var service = new DefaultExecutionGraphQlService(source);
            service.addDataLoaderRegistrar(context.getBean(DefaultBatchLoaderRegistry.class));
            var request = new DefaultExecutionGraphQlRequest("""
                {
                  _entities(representations: [
                    {__typename: "User", id: "22"}, {__typename: "User", id: "11"}
                  ]) {
                    ... on User { id name followerCount viewerFocused }
                  }
                }
                """, null, Map.of(), Map.of(), "test-user-entities", null);
            var response = service.execute(request).contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 42L))
                .block();

            assertThat(response).isNotNull();
            assertThat(response.getErrors()).isEmpty();
            Map<String, Object> data = response.getData();
            assertThat(data).containsEntry("_entities", List.of(
                Map.of("id", "22", "name", "Grace", "followerCount", 3L, "viewerFocused", false),
                Map.of("id", "11", "name", "Ada", "followerCount", 0L, "viewerFocused", true)));
            verify(users).listByIds(List.of(22L, 11L));
            verify(focus).getFollowerCountsByUserIds(List.of(22L, 11L));
            verify(focus).listFocusedUserIds(42L, List.of(22L, 11L));
        }
    }

    @Test
    void articleValidatesIdAndMissingAndRequiresOwnerForUnpublished() {
        var articles = mock(ArticleService.class);
        var permissions = mock(PermissionChecker.class);
        var queries = createQueries(articles, mock(ArticleLikeService.class), mock(ArticleCollectService.class),
            mock(CommentsService.class), mock(UserService.class), mock(FocusService.class),
            mock(CategoryService.class), permissions);

        assertBusinessError(() -> queries.article("0"), HttpCode.BAD_REQUEST);
        assertBusinessError(() -> queries.article("abc"), HttpCode.BAD_REQUEST);

        when(articles.getArticleDetail(1L)).thenReturn(Mono.empty());
        StepVerifier.create(queries.article("1"))
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.NOT_FOUND))
            .verify();

        var published = article(1L, 5L, 1);
        when(articles.getArticleDetail(2L)).thenReturn(Mono.just(published));
        StepVerifier.create(queries.article("2")).expectNext(published).verifyComplete();
        verify(permissions, never()).isOwner(anyLong(),
            anyLong(), any());

        var draft = article(3L, 5L, 0);
        when(articles.getArticleDetail(3L)).thenReturn(Mono.just(draft));
        StepVerifier.create(queries.article("3"))
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.FORBIDDEN))
            .verify();

        when(permissions.isOwner(5L, 3L, BusinessType.ARTICLE)).thenReturn(Mono.just(true));
        StepVerifier.create(queries.article("3").contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 5L)))
            .expectNext(draft)
            .verifyComplete();

        when(permissions.isOwner(7L, 3L, BusinessType.ARTICLE)).thenReturn(Mono.just(false));
        when(permissions.hasAnyRole(eq(7L), aryEq(new String[] { "admin" }))).thenReturn(Mono.just(true));
        StepVerifier.create(queries.article("3").contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 7L)))
            .expectNext(draft)
            .verifyComplete();

        when(permissions.hasAnyRole(eq(8L), aryEq(new String[] { "admin" }))).thenReturn(Mono.just(false));
        when(permissions.isOwner(8L, 3L, BusinessType.ARTICLE)).thenReturn(Mono.just(false));
        StepVerifier.create(queries.article("3").contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 8L)))
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.FORBIDDEN))
            .verify();
    }

    @Test
    void authorArticlesValidatesPageAndPassesViewerScope() {
        var articles = mock(ArticleService.class);
        var queries = createQueries(articles, mock(ArticleLikeService.class), mock(ArticleCollectService.class),
            mock(CommentsService.class), mock(UserService.class), mock(FocusService.class),
            mock(CategoryService.class), mock(PermissionChecker.class));

        assertBusinessError(() -> queries.authorArticles("5", 0, 10), HttpCode.BAD_REQUEST);
        assertBusinessError(() -> queries.authorArticles("5", 1, 101), HttpCode.BAD_REQUEST);

        var page = articlePage(List.of(article(1L, 5L, 1)));
        when(articles.listArticlesByIdWithCategory(2, 10, 5L, true)).thenReturn(Mono.just(page));
        StepVerifier.create(queries.authorArticles("5", 2, 10)
            .contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 5L)))
            .assertNext(result -> {
                assertThat(result.list()).hasSize(1);
                assertThat(result.total()).isEqualTo(1L);
                assertThat(result.page()).isEqualTo(2);
                assertThat(result.pageSize()).isEqualTo(10);
            })
            .verifyComplete();

        when(articles.listArticlesByIdWithCategory(1, 10, 6L, false)).thenReturn(Mono.just(articlePage(List.of())));
        StepVerifier.create(queries.authorArticles("6", 1, 10)
            .contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 5L)))
            .assertNext(result -> assertThat(result.list()).isEmpty())
            .verifyComplete();
    }

    @Test
    void articleCommentsValidatesSortWayAndArticleReadability() {
        var comments = mock(CommentsService.class);
        var permissions = mock(PermissionChecker.class);
        var queries = createQueries(mock(ArticleService.class), mock(ArticleLikeService.class),
            mock(ArticleCollectService.class), comments, mock(UserService.class), mock(FocusService.class),
            mock(CategoryService.class), permissions);

        StepVerifier.create(queries.articleComments("1", 1, 10, "bad-sort"))
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.BAD_REQUEST))
            .verify();
        assertBusinessError(() -> queries.articleComments("1", 0, 10, "create_time"), HttpCode.BAD_REQUEST);

        when(permissions.isPubliclyReadable(1L, BusinessType.ARTICLE)).thenReturn(Mono.just(false));
        StepVerifier.create(queries.articleComments("1", 1, 10, "create_time"))
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.FORBIDDEN))
            .verify();

        when(permissions.isPubliclyReadable(1L, BusinessType.ARTICLE)).thenReturn(Mono.just(true));
        var commentPage = new PageDTO<Comments>();
        commentPage.setRecords(List.of(new Comments()));
        when(comments.listCommentsByArticleId(1, 10, 1L, "create_time")).thenReturn(Mono.just(commentPage));
        var comment = new CommentsVO();
        comment.setId(9L);
        comment.setContent("评论");
        when(comments.listCommentDetails(commentPage)).thenReturn(Mono.just(new PageVO<>(1L, List.of(comment))));
        StepVerifier.create(queries.articleComments("1", 1, 10, "create_time"))
            .assertNext(result -> {
                assertThat(result.list()).containsExactly(comment);
                assertThat(result.total()).isEqualTo(1L);
                assertThat(result.page()).isEqualTo(1);
                assertThat(result.pageSize()).isEqualTo(10);
            })
            .verifyComplete();
    }

    @Test
    void articleAiCommentsRequiresReadableArticle() {
        var comments = mock(CommentsService.class);
        var permissions = mock(PermissionChecker.class);
        var queries = createQueries(mock(ArticleService.class), mock(ArticleLikeService.class),
            mock(ArticleCollectService.class), comments, mock(UserService.class), mock(FocusService.class),
            mock(CategoryService.class), permissions);

        when(permissions.isPubliclyReadable(1L, BusinessType.ARTICLE)).thenReturn(Mono.just(false));
        StepVerifier.create(queries.articleAiComments("1"))
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.FORBIDDEN))
            .verify();

        var aiComment = new AICommentsVO();
        aiComment.setContent("AI 评论");
        when(permissions.isPubliclyReadable(1L, BusinessType.ARTICLE)).thenReturn(Mono.just(true));
        when(comments.listAICommentDetailsByArticleId(1L)).thenReturn(Mono.just(List.of(aiComment)));
        StepVerifier.create(queries.articleAiComments("1"))
            .expectNext(List.of(aiComment))
            .verifyComplete();
    }

    @Test
    void userQueriesRequireLoginAndOnlyExposePublicProfileFields() {
        var users = mock(UserService.class);
        var queries = createQueries(mock(ArticleService.class), mock(ArticleLikeService.class),
            mock(ArticleCollectService.class), mock(CommentsService.class), users, mock(FocusService.class),
            mock(CategoryService.class), mock(PermissionChecker.class));

        StepVerifier.create(queries.currentUserSummary())
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.UNAUTHORIZED))
            .verify();
        StepVerifier.create(queries.currentUserAvatar())
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.UNAUTHORIZED))
            .verify();

        var profile = new UserVO();
        profile.setId(3L);
        profile.setName("张三");
        profile.setImg("https://oss/img.png");
        profile.setSignature("签名");
        profile.setEmail("user@example.com");
        profile.setPhone("13800000000");
        profile.setPassword("secret-password");
        profile.setRole("admin");
        when(users.getUserDetail(3L)).thenReturn(Mono.just(profile));

        StepVerifier
            .create(queries.currentUserSummary().contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 3L)))
            .assertNext(result -> assertPublicUser(result, 3L))
            .verifyComplete();
        StepVerifier
            .create(queries.currentUserAvatar().contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 3L)))
            .assertNext(result -> assertPublicUser(result, 3L))
            .verifyComplete();
        StepVerifier.create(queries.userSocialSummary("3"))
            .assertNext(result -> assertPublicUser(result, 3L))
            .verifyComplete();

        when(users.getUserDetail(4L)).thenReturn(Mono.empty());
        StepVerifier.create(queries.userSocialSummary("4"))
            .expectErrorSatisfies(error -> assertBusinessError(error, HttpCode.NOT_FOUND))
            .verify();
    }

    @Test
    void searchContextAndEntityRespectViewerScope() {
        var queries = createQueries(mock(ArticleService.class), mock(ArticleLikeService.class),
            mock(ArticleCollectService.class), mock(CommentsService.class), mock(UserService.class),
            mock(FocusService.class), mock(CategoryService.class), mock(PermissionChecker.class));

        StepVerifier.create(queries.searchContext())
            .expectNext(new ReadQueries.SearchContext("0"))
            .verifyComplete();
        StepVerifier.create(queries.searchContext().contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 3L)))
            .expectNext(new ReadQueries.SearchContext("3"))
            .verifyComplete();
        StepVerifier.create(queries.searchContextEntity("3")
            .contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 3L)))
            .expectNext(new ReadQueries.SearchContext("3"))
            .verifyComplete();
        StepVerifier.create(queries.searchContextEntity("3")
            .contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 4L)))
            .verifyComplete();
    }

    @Test
    void batchMappingsReturnCountsAndAnonymousViewerState() {
        var articles = mock(ArticleService.class);
        var likes = mock(ArticleLikeService.class);
        var collects = mock(ArticleCollectService.class);
        var users = mock(UserService.class);
        var categories = mock(CategoryService.class);
        var queries = createQueries(articles, likes, collects, mock(CommentsService.class), users,
            mock(FocusService.class), categories, mock(PermissionChecker.class));

        var first = article(1L, 5L, 1);
        var second = article(2L, 6L, 1);
        List<ArticleWithCategoryVO> sources = List.of(first, second);
        var authorA = new User();
        authorA.setId(5L);
        var authorB = new User();
        authorB.setId(6L);

        when(users.listByIds(List.of(5L, 6L))).thenReturn(Flux.just(authorA, authorB));
        StepVerifier.create(queries.articleAuthors(sources))
            .assertNext(result -> {
                assertThat(result.get(first)).isSameAs(authorA);
                assertThat(result.get(second)).isSameAs(authorB);
            })
            .verifyComplete();

        when(likes.getLikeCountsByArticleIds(List.of(1L, 2L))).thenReturn(Mono.just(Map.of(1L, 10L)));
        StepVerifier.create(queries.likeCount(sources))
            .assertNext(result -> {
                assertThat(result.get(first)).isEqualTo(10L);
                assertThat(result.get(second)).isZero();
            })
            .verifyComplete();

        when(collects.getCollectCountsByArticleIds(List.of(1L, 2L))).thenReturn(Mono.just(Map.of(2L, 4L)));
        StepVerifier.create(queries.collectCount(sources))
            .assertNext(result -> {
                assertThat(result.get(first)).isZero();
                assertThat(result.get(second)).isEqualTo(4L);
            })
            .verifyComplete();

        StepVerifier.create(queries.viewerLiked(sources))
            .assertNext(result -> assertThat(result).containsEntry(first, false).containsEntry(second, false))
            .verifyComplete();
        verify(likes, never()).listLikedArticleIds(anyLong(),
            anyList());

        when(likes.listLikedArticleIds(7L, List.of(1L, 2L))).thenReturn(Mono.just(Set.of(1L)));
        StepVerifier.create(queries.viewerLiked(sources)
            .contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 7L)))
            .assertNext(result -> assertThat(result).containsEntry(first, true).containsEntry(second, false))
            .verifyComplete();

        StepVerifier.create(queries.viewerCollected(sources))
            .assertNext(result -> assertThat(result).containsEntry(first, false).containsEntry(second, false))
            .verifyComplete();
        when(collects.listCollectedArticleIds(7L, List.of(1L, 2L))).thenReturn(Mono.just(Set.of(2L)));
        StepVerifier.create(queries.viewerCollected(sources)
            .contextWrite(ctx -> ctx.put(UserContext.CONTEXT_KEY_USER_ID, 7L)))
            .assertNext(result -> assertThat(result).containsEntry(first, false).containsEntry(second, true))
            .verifyComplete();

        var categoryA = new Category();
        categoryA.setId(11L);
        categoryA.setName("后端");
        var categoryB = new Category();
        categoryB.setId(12L);
        categoryB.setName("前端");
        when(categories.listAllCategories()).thenReturn(Flux.just(categoryA, categoryB));
        StepVerifier.create(queries.categories(new ReadQueries.SearchContext("7")))
            .expectNext(List.of(categoryA, categoryB))
            .verifyComplete();

        var sub = new SubCategoryWithParentVO();
        sub.setId(21L);
        sub.setCategoryId(11L);
        sub.setName("Java");
        when(categories.listAllSubCategoriesWithParent()).thenReturn(Flux.just(sub));
        StepVerifier.create(queries.subCategories(List.of(categoryA, categoryB)))
            .assertNext(result -> {
                assertThat(result.get(categoryA)).containsExactly(sub);
                assertThat(result.get(categoryB)).isEmpty();
            })
            .verifyComplete();
    }

    private ReadQueries createQueries(ArticleService articles, ArticleLikeService likes,
        ArticleCollectService collects, CommentsService comments, UserService users, FocusService focus,
        CategoryService categories, PermissionChecker permissions) {
        return new ReadQueries(articles, likes, collects, comments, users, focus, categories, permissions);
    }

    private ArticleWithCategoryVO article(long id, long userId, int status) {
        var article = new ArticleWithCategoryVO();
        article.setId(id);
        article.setUserId(userId);
        article.setStatus(status);
        article.setTitle("文章" + id);
        return article;
    }

    private PageDTO<ArticleWithCategoryVO> articlePage(List<ArticleWithCategoryVO> records) {
        var page = new PageDTO<ArticleWithCategoryVO>();
        page.setCurrent(1);
        page.setSize(10);
        page.setTotal(records.size());
        page.setRecords(records);
        return page;
    }

    private void assertBusinessError(ThrowingCallable callable,
        int expectedStatus) {
        assertThatThrownBy(callable).isInstanceOf(BusinessException.class)
            .satisfies(error -> assertBusinessError(error, expectedStatus));
    }

    private void assertBusinessError(Throwable error, int expectedStatus) {
        assertThat(error).isInstanceOf(BusinessException.class);
        assertThat(((BusinessException) error).getHttpStatus()).isEqualTo(expectedStatus);
    }

    private void assertPublicUser(User user, long expectedId) {
        assertThat(user.getId()).isEqualTo(expectedId);
        assertThat(user.getName()).isEqualTo("张三");
        assertThat(user.getImg()).isEqualTo("https://oss/img.png");
        assertThat(user.getSignature()).isEqualTo("签名");
        assertThat(user.getPassword()).isNull();
        assertThat(user.getEmail()).isNull();
        assertThat(user.getPhone()).isNull();
        assertThat(user.getRole()).isNull();
    }
}
