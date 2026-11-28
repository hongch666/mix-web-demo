package com.hcsy.spring.entity.assembler;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.stereotype.Component;

import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.po.ArticleCollect;
import com.hcsy.spring.entity.po.ArticleLike;
import com.hcsy.spring.entity.po.Category;
import com.hcsy.spring.entity.po.SubCategory;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.vo.ArticleCollectVO;
import com.hcsy.spring.entity.vo.ArticleLikeVO;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.CategoryRepository;
import com.hcsy.spring.infra.repository.SubCategoryRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import cn.hutool.core.bean.BeanUtil;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * 将文章收藏与点赞记录组装为携带文章、作者及分类信息的收藏 VO 和点赞 VO
 */
@Component
@RequiredArgsConstructor
public class ArticleInteractionAssembler {

    private final ArticleRepository articleRepository;
    private final UserRepository userRepository;
    private final SubCategoryRepository subCategoryRepository;
    private final CategoryRepository categoryRepository;

    /**
     * 将收藏记录列表转换为携带文章、作者与分类信息的收藏 VO 列表，未发布文章的记录不参与组装
     */
    public Mono<List<ArticleCollectVO>> toCollectVOs(List<ArticleCollect> interactions) {
        return loadRelations(interactions.stream().map(ArticleCollect::getArticleId).collect(Collectors.toSet()))
            .map(relations -> interactions.stream()
                .filter(interaction -> isPublished(interaction.getArticleId(), relations))
                .map(interaction -> toCollectVO(interaction, relations))
                .toList());
    }

    /**
     * 将点赞记录列表转换为携带文章、作者与分类信息的点赞 VO 列表，未发布文章的记录不参与组装
     */
    public Mono<List<ArticleLikeVO>> toLikeVOs(List<ArticleLike> interactions) {
        return loadRelations(interactions.stream().map(ArticleLike::getArticleId).collect(Collectors.toSet()))
            .map(relations -> interactions.stream()
                .filter(interaction -> isPublished(interaction.getArticleId(), relations))
                .map(interaction -> toLikeVO(interaction, relations))
                .toList());
    }

    /**
     * 按文章 ID 批量加载文章、作者、子分类与分类关联数据，供收藏和点赞 VO 组装复用
     */
    private Mono<Relations> loadRelations(Set<Long> articleIds) {
        return articleRepository.findAllById(articleIds)
            .collectMap(Article::getId, Function.identity())
            .flatMap(articles -> {
                Set<Long> userIds = articles.values().stream().map(Article::getUserId)
                    .filter(id -> id != null).collect(Collectors.toSet());
                Set<Long> subCategoryIds = articles.values().stream().map(Article::getSubCategoryId)
                    .filter(id -> id != null).map(Integer::longValue).collect(Collectors.toSet());
                Mono<Map<Long, User>> users = userRepository.findAllById(userIds)
                    .collectMap(User::getId, Function.identity());
                Mono<Map<Long, SubCategory>> subCategories = subCategoryRepository.findAllById(subCategoryIds)
                    .collectMap(SubCategory::getId, Function.identity());
                return Mono.zip(users, subCategories).flatMap(result -> {
                    Set<Long> categoryIds = result.getT2().values().stream().map(SubCategory::getCategoryId)
                        .filter(id -> id != null).collect(Collectors.toSet());
                    return categoryRepository.findAllById(categoryIds)
                        .collectMap(Category::getId, Function.identity())
                        .map(categories -> new Relations(articles, result.getT1(), result.getT2(), categories));
                });
            });
    }

    /**
     * 将单条收藏记录与文章关联数据组装为收藏 VO，包含作者名、分类名与收藏时间
     */
    private ArticleCollectVO toCollectVO(ArticleCollect interaction, Relations relations) {
        Article article = requireArticle(interaction.getArticleId(), relations);
        ArticleCollectVO vo = BeanUtil.copyProperties(article, ArticleCollectVO.class);
        fillArticleRelations(article, vo, relations);
        vo.setId(interaction.getId());
        vo.setArticleId(interaction.getArticleId());
        vo.setArticleCreateAt(article.getCreateAt());
        vo.setArticleUpdateAt(article.getUpdateAt());
        vo.setCollectedTime(interaction.getCreatedTime());
        return vo;
    }

    /**
     * 将单条点赞记录与文章关联数据组装为点赞 VO，包含作者名、分类名与点赞时间
     */
    private ArticleLikeVO toLikeVO(ArticleLike interaction, Relations relations) {
        Article article = requireArticle(interaction.getArticleId(), relations);
        ArticleLikeVO vo = BeanUtil.copyProperties(article, ArticleLikeVO.class);
        fillArticleRelations(article, vo, relations);
        vo.setId(interaction.getId());
        vo.setArticleId(interaction.getArticleId());
        vo.setArticleCreateAt(article.getCreateAt());
        vo.setArticleUpdateAt(article.getUpdateAt());
        vo.setLikedTime(interaction.getCreatedTime());
        return vo;
    }

    /**
     * 向收藏或点赞 VO 填充文章作者名、子分类名与分类名，关联数据缺失时抛出资源不存在异常
     */
    private void fillArticleRelations(Article article, Object vo, Relations relations) {
        User author = relations.users().get(article.getUserId());
        if (author == null) {
            throw notFound(Messages.UNDEFINED_ARTICLE_AUTHOR_ID + article.getUserId());
        }
        SubCategory subCategory = article.getSubCategoryId() == null
            ? null
            : relations.subCategories().get(article.getSubCategoryId().longValue());
        if (subCategory == null) {
            throw notFound(Messages.UNDEFINED_SUB_CATEGORY_AUTHOR_ID + article.getSubCategoryId());
        }
        Category category = relations.categories().get(subCategory.getCategoryId());
        if (category == null) {
            throw notFound(Messages.UNDEFINED_CATEGORY_AUTHOR_ID + subCategory.getCategoryId());
        }
        if (vo instanceof ArticleCollectVO collectVO) {
            collectVO.setAuthorName(author.getName());
            collectVO.setSubCategoryName(subCategory.getName());
            collectVO.setCategoryName(category.getName());
        } else if (vo instanceof ArticleLikeVO likeVO) {
            likeVO.setAuthorName(author.getName());
            likeVO.setSubCategoryName(subCategory.getName());
            likeVO.setCategoryName(category.getName());
        }
    }

    /**
     * 判断指定文章是否存在且已发布，草稿与已删除文章不对外展示互动记录
     */
    private boolean isPublished(Long articleId, Relations relations) {
        Article article = relations.articles().get(articleId);
        return article != null && Integer.valueOf(1).equals(article.getStatus());
    }

    /**
     * 从关联数据中获取指定文章，不存在时抛出 404 业务异常
     */
    private Article requireArticle(Long articleId, Relations relations) {
        Article article = relations.articles().get(articleId);
        if (article == null) {
            throw notFound(Messages.UNDEFINED_ARTICLE_ID + articleId);
        }
        return article;
    }

    /**
     * 构造资源不存在的 404 业务异常
     */
    private BusinessException notFound(String message) {
        return BusinessException.builder().httpStatus(HttpCode.NOT_FOUND).errorMessage(message).build();
    }

    /**
     * 组装收藏和点赞 VO 所需的文章、用户、子分类与分类关联数据集合
     */
    private record Relations(
        Map<Long, Article> articles,
        Map<Long, User> users,
        Map<Long, SubCategory> subCategories,
        Map<Long, Category> categories) {
    }
}
