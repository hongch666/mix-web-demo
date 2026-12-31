package com.hcsy.spring.web.graphql;

import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;

import org.springframework.graphql.data.federation.EntityMapping;
import org.springframework.graphql.data.method.annotation.Argument;
import org.springframework.graphql.data.method.annotation.BatchMapping;
import org.springframework.graphql.data.method.annotation.QueryMapping;
import org.springframework.graphql.data.method.annotation.SchemaMapping;
import org.springframework.stereotype.Controller;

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
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.common.utils.UserContext;
import com.hcsy.spring.entity.po.Category;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.vo.AICommentsVO;
import com.hcsy.spring.entity.vo.ArticleWithCategoryVO;
import com.hcsy.spring.entity.vo.CommentsVO;
import com.hcsy.spring.entity.vo.SubCategoryWithParentVO;
import com.hcsy.spring.entity.vo.UserVO;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/** 复用业务服务实现页面只读查询 */
@Controller
@RequiredArgsConstructor
public class ReadQueries {
    private final ArticleService articles;
    private final ArticleLikeService likes;
    private final ArticleCollectService collects;
    private final CommentsService comments;
    private final UserService users;
    private final FocusService focus;
    private final CategoryService categories;
    private final PermissionChecker permissions;

    /** 文章与评论分页共享的 GraphQL 响应结构 */
    public record QueryPage<T>(List<T> list, long total, int page, int pageSize) {
    }

    /** 搜索上下文按当前用户实体键联邦拼接 */
    public record SearchContext(String userId) {
    }

    @QueryMapping
    public Mono<ArticleWithCategoryVO> article(@Argument String id) {
        long articleId = positiveId(id);
        return articles.getArticleDetail(articleId)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_ARTICLE)))
            .flatMap(article -> Integer.valueOf(1).equals(article.getStatus())
                ? Mono.just(article)
                : requireArticleOwnerOrAdmin(articleId).thenReturn(article));
    }

    @QueryMapping
    public Mono<QueryPage<ArticleWithCategoryVO>> authorArticles(@Argument String userId, @Argument int page,
        @Argument int pageSize) {
        long author = positiveId(userId);
        validatePage(page, pageSize);
        return Mono.deferContextual(ctx -> articles.listArticlesByIdWithCategory(page, pageSize, author,
            Objects.equals(UserContext.getUserId(ctx), author)))
            .map(result -> new QueryPage<>(result.getRecords(), result.getTotal(), page, pageSize));
    }

    @QueryMapping
    public Mono<QueryPage<CommentsVO>> articleComments(@Argument String articleId, @Argument int page,
        @Argument int pageSize, @Argument String sortWay) {
        long id = positiveId(articleId);
        validatePage(page, pageSize);
        if (!"create_time".equals(sortWay) && !"star".equals(sortWay)) {
            return Mono.error(new BusinessException(HttpCode.BAD_REQUEST, Messages.SORT_WAY + sortWay));
        }
        return requireArticleReadable(id)
            .then(Mono.defer(() -> comments.listCommentsByArticleId(page, pageSize, id, sortWay)))
            .flatMap(comments::listCommentDetails)
            .map(result -> new QueryPage<>(result.getList(), result.getTotal(), page, pageSize));
    }

    @QueryMapping
    public Mono<List<AICommentsVO>> articleAiComments(@Argument String articleId) {
        long id = positiveId(articleId);
        return requireArticleReadable(id).then(Mono.defer(() -> comments.listAICommentDetailsByArticleId(id)));
    }

    @QueryMapping
    public Mono<User> userSocialSummary(@Argument String userId) {
        return users.getUserDetail(positiveId(userId)).map(this::publicUser)
            .switchIfEmpty(Mono.error(new BusinessException(HttpCode.NOT_FOUND, Messages.UNDEFINED_USER)));
    }

    @QueryMapping
    public Mono<User> currentUserAvatar() {
        return currentUserSummary();
    }

    @QueryMapping
    public Mono<User> currentUserSummary() {
        return Mono.deferContextual(ctx -> {
            Long viewer = UserContext.getUserId(ctx);
            return viewer == null || viewer <= 0
                ? Mono.error(new BusinessException(HttpCode.UNAUTHORIZED, Messages.USER_NOT_LOGIN))
                : userSocialSummary(viewer.toString());
        });
    }

    @QueryMapping
    public Mono<SearchContext> searchContext() {
        return Mono
            .deferContextual(ctx -> Mono.just(new SearchContext(Objects.toString(UserContext.getUserId(ctx), "0"))));
    }

    @EntityMapping("SearchContext")
    public Mono<SearchContext> searchContextEntity(@Argument String userId) {
        return searchContext().filter(context -> context.userId().equals(userId));
    }

    @EntityMapping("User")
    public Mono<List<User>> userEntities(@Argument List<String> id) {
        List<Long> ids = id.stream().map(this::positiveId).toList();
        return users.listByIds(ids.stream().distinct().toList())
            .collectMap(User::getId)
            .map(found -> ids.stream().map(found::get).toList());
    }

    @BatchMapping(typeName = "Article", field = "author")
    public Mono<Map<ArticleWithCategoryVO, User>> articleAuthors(List<ArticleWithCategoryVO> sources) {
        List<Long> ids = sources.stream().map(ArticleWithCategoryVO::getUserId)
            .filter(Objects::nonNull).distinct().toList();
        if (ids.isEmpty()) {
            return Mono.just(Map.of());
        }
        return users.listByIds(ids).collectMap(User::getId)
            .flatMap(found -> Flux.fromIterable(sources)
                .filter(article -> found.containsKey(article.getUserId()))
                .collectMap(article -> article, article -> found.get(article.getUserId())));
    }

    @BatchMapping(typeName = "Article")
    public Mono<Map<ArticleWithCategoryVO, Long>> likeCount(List<ArticleWithCategoryVO> sources) {
        return likes.getLikeCountsByArticleIds(articleIds(sources))
            .flatMap(counts -> Flux.fromIterable(sources)
                .collectMap(article -> article, article -> counts.getOrDefault(article.getId(), 0L)));
    }

    @BatchMapping(typeName = "Article")
    public Mono<Map<ArticleWithCategoryVO, Long>> collectCount(List<ArticleWithCategoryVO> sources) {
        return collects.getCollectCountsByArticleIds(articleIds(sources))
            .flatMap(counts -> Flux.fromIterable(sources)
                .collectMap(article -> article, article -> counts.getOrDefault(article.getId(), 0L)));
    }

    @BatchMapping(typeName = "Article")
    public Mono<Map<ArticleWithCategoryVO, Boolean>> viewerLiked(List<ArticleWithCategoryVO> sources) {
        return Mono.deferContextual(ctx -> {
            Long viewer = UserContext.getUserId(ctx);
            return viewer == null || viewer <= 0
                ? Mono.just(Set.<Long>of())
                : likes.listLikedArticleIds(viewer, articleIds(sources));
        }).flatMap(ids -> Flux.fromIterable(sources)
            .collectMap(article -> article, article -> ids.contains(article.getId())));
    }

    @BatchMapping(typeName = "Article")
    public Mono<Map<ArticleWithCategoryVO, Boolean>> viewerCollected(List<ArticleWithCategoryVO> sources) {
        return Mono.deferContextual(ctx -> {
            Long viewer = UserContext.getUserId(ctx);
            return viewer == null || viewer <= 0
                ? Mono.just(Set.<Long>of())
                : collects.listCollectedArticleIds(viewer, articleIds(sources));
        }).flatMap(ids -> Flux.fromIterable(sources)
            .collectMap(article -> article, article -> ids.contains(article.getId())));
    }

    @BatchMapping(typeName = "User")
    public Mono<Map<User, Long>> followerCount(List<User> sources) {
        return focus.getFollowerCountsByUserIds(sources.stream().map(User::getId).distinct().toList())
            .flatMap(counts -> Flux.fromIterable(sources)
                .collectMap(user -> user, user -> counts.getOrDefault(user.getId(), 0L)));
    }

    @BatchMapping(typeName = "User")
    public Mono<Map<User, Boolean>> viewerFocused(List<User> sources) {
        return Mono.deferContextual(ctx -> {
            Long viewer = UserContext.getUserId(ctx);
            return viewer == null || viewer <= 0
                ? Mono.just(Set.<Long>of())
                : focus.listFocusedUserIds(viewer, sources.stream().map(User::getId).distinct().toList());
        }).flatMap(ids -> Flux.fromIterable(sources).collectMap(user -> user, user -> ids.contains(user.getId())));
    }

    @SchemaMapping(typeName = "SearchContext")
    public Mono<List<Category>> categories(SearchContext source) {
        return categories.listAllCategories().collectList();
    }

    @BatchMapping(typeName = "Category")
    public Mono<Map<Category, List<SubCategoryWithParentVO>>> subCategories(List<Category> sources) {
        return categories.listAllSubCategoriesWithParent().collectMultimap(SubCategoryWithParentVO::getCategoryId)
            .flatMap(found -> Flux.fromIterable(sources)
                .collectMap(category -> category, category -> found.containsKey(category.getId())
                    ? List.copyOf(found.get(category.getId()))
                    : List.of()));
    }

    private List<Long> articleIds(List<ArticleWithCategoryVO> sources) {
        return sources.stream().map(ArticleWithCategoryVO::getId).distinct().toList();
    }

    private Mono<Void> requireArticleReadable(long id) {
        return permissions.isPubliclyReadable(id, BusinessType.ARTICLE)
            .flatMap(readable -> readable ? Mono.empty() : requireArticleOwnerOrAdmin(id));
    }

    private Mono<Void> requireArticleOwnerOrAdmin(long id) {
        return Mono.deferContextual(ctx -> {
            Long viewer = UserContext.getUserId(ctx);
            if (viewer == null || viewer <= 0) {
                return Mono.error(new BusinessException(HttpCode.FORBIDDEN, Messages.FORBIDDEN_DESCRIPTION));
            }
            return permissions.isOwner(viewer, id, BusinessType.ARTICLE)
                .flatMap(owner -> owner ? Mono.just(true) : permissions.hasAnyRole(viewer, new String[] { "admin" }))
                .filter(Boolean::booleanValue)
                .switchIfEmpty(Mono.error(new BusinessException(HttpCode.FORBIDDEN, Messages.FORBIDDEN_DESCRIPTION)))
                .then();
        });
    }

    private User publicUser(UserVO user) {
        User profile = new User();
        profile.setId(user.getId());
        profile.setName(user.getName());
        profile.setImg(user.getImg());
        profile.setSignature(user.getSignature());
        return profile;
    }

    private long positiveId(String id) {
        try {
            long value = Long.parseLong(id);
            if (value > 0) {
                return value;
            }
        } catch (NumberFormatException ignored) {
            // 统一返回 GraphQL 参数错误
        }
        throw new BusinessException(HttpCode.BAD_REQUEST, Messages.GRAPHQL_POSITIVE_ID_REQUIRED);
    }

    private void validatePage(int page, int pageSize) {
        if (page < 1 || pageSize < 1 || pageSize > 100) {
            throw new BusinessException(HttpCode.BAD_REQUEST, Messages.GRAPHQL_PAGE_INVALID);
        }
    }
}
