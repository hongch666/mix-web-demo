package com.hcsy.spring.application.service.impl;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;

import org.springframework.data.domain.PageRequest;
import org.springframework.r2dbc.core.DatabaseClient;
import org.springframework.stereotype.Service;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.ArticleNotificationOutboxService;
import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.AsyncSyncService;
import com.hcsy.spring.application.service.CategoryService;
import com.hcsy.spring.application.service.UserService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.constants.Scripts;
import com.hcsy.spring.common.constants.SyncAction;
import com.hcsy.spring.common.constants.SyncChangeType;
import com.hcsy.spring.common.constants.SyncResource;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.ArticleCreateDTO;
import com.hcsy.spring.entity.dto.ArticleUpdateDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.event.ArticlePublishedNotificationEvent;
import com.hcsy.spring.entity.event.ChangeEvent;
import com.hcsy.spring.entity.po.Article;
import com.hcsy.spring.entity.projection.ArticleExcelRow;
import com.hcsy.spring.entity.vo.ArticleExportVO;
import com.hcsy.spring.entity.vo.ArticleSyncVO;
import com.hcsy.spring.entity.vo.ArticleWithCategoryVO;
import com.hcsy.spring.entity.vo.CategoryArticleCountVO;
import com.hcsy.spring.entity.vo.MonthlyPublishCountVO;
import com.hcsy.spring.entity.vo.SubCategoryWithParentVO;
import com.hcsy.spring.entity.vo.UserArticleStatsVO;
import com.hcsy.spring.infra.repository.ArticleCollectRepository;
import com.hcsy.spring.infra.repository.ArticleLikeRepository;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.CommentsRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import cn.hutool.core.bean.BeanUtil;
import io.r2dbc.spi.Row;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * ArticleService 的实现，基于 R2DBC 仓储在事务中完成文章创建更新删除、发布与阅读量处理、分页与标题检索及各类统计指标查询
 */
@Service
@RequiredArgsConstructor
public class ArticleServiceImpl implements ArticleService {

    private final ArticleRepository articleRepository;
    private final ArticleLikeRepository articleLikeRepository;
    private final ArticleCollectRepository articleCollectRepository;
    private final CommentsRepository commentsRepository;
    private final UserRepository userRepository;
    private final UserService userService;
    private final CategoryService categoryService;
    private final AsyncSyncService asyncSyncService;
    private final ArticleNotificationOutboxService articleNotificationOutboxService;
    private final TransactionalOperator transactionalOperator;
    private final DatabaseClient databaseClient;

    /**
     * 实现查询所有已发布文章并以 Flux 流式返回
     */
    @Override
    public Flux<Article> listPublishedArticles() {
        return articleRepository.findByStatusOrderByCreateAtAsc(1);
    }

    /**
     * 实现分页查询已发布文章
     */
    @Override
    public Mono<PageDTO<Article>> listPublishedArticles(long page, long size) {
        PageRequest pageable = pageRequest(page, size);
        return toPage(page, size,
            articleRepository.findByStatusOrderByCreateAtAsc(1, pageable).collectList(),
            articleRepository.countByStatus(1));
    }

    /**
     * 实现在事务中保存文章并返回带主键的实体供精确同步
     */
    @Override
    public Mono<Article> saveArticle(Article article) {
        // 返回保存后的实体，便于上层把新增文章主键用于精确同步
        return transactionalOperator.transactional(articleRepository.save(article));
    }

    /**
     * 实现根据用户名解析作者后创建文章，初始阅读量为0
     */
    @Override
    public Mono<Article> createArticle(ArticleCreateDTO dto) {
        return userRepository.findByName(dto.getUsername())
            .flatMap(user -> {
                Article article = BeanUtil.copyProperties(dto, Article.class);
                article.setUserId(user.getId());
                article.setViews(0);
                article.setStatus(dto.getStatus() == null ? 0 : dto.getStatus());
                Mono<Article> saveAndNotify = articleRepository.save(article)
                    .flatMap(saved -> isPublished(saved)
                        ? enqueuePublishedNotification(saved, user.getName(), LocalDateTime.now()).thenReturn(saved)
                        : Mono.just(saved));
                return transactionalOperator.transactional(saveAndNotify);
            });
    }

    /**
     * 实现根据用户名解析作者并更新文章与更新时间，文章由已发布改为草稿时清空互动数据并从知识图谱删除节点
     * 非管理员不允许修改发布状态
     */
    @Override
    public Mono<Boolean> updateArticle(ArticleUpdateDTO dto, boolean allowStatusChange) {
        return articleRepository.findById(dto.getId())
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_ARTICLE)))
            .zipWith(userRepository.findByName(dto.getUsername()))
            .flatMap(relations -> {
                Article existing = relations.getT1();
                Article article = BeanUtil.copyProperties(dto, Article.class);
                article.setUserId(relations.getT2().getId());
                article.setUpdateAt(LocalDateTime.now());
                article.setStatus(dto.getStatus() == null ? existing.getStatus() : dto.getStatus());
                boolean statusChanged = !Objects.equals(existing.getStatus(), article.getStatus());
                if (statusChanged && !allowStatusChange) {
                    return Mono.error(BusinessException.builder().httpStatus(HttpCode.FORBIDDEN)
                        .errorMessage(Messages.ARTICLE_STATUS_ADMIN_ONLY).build());
                }
                boolean unpublish = isPublished(existing) && !isPublished(article);
                boolean publish = !isPublished(existing) && isPublished(article);
                Mono<Void> operation = articleRepository.updateArticle(
                    article.getId(),
                    article.getTitle(),
                    article.getContent(),
                    article.getUserId(),
                    article.getTags(),
                    article.getStatus(),
                    article.getSubCategoryId(),
                    article.getUpdateAt())
                    .then(unpublish ? clearArticleInteractions(article.getId()) : Mono.empty())
                    .then(publish
                        ? enqueuePublishedNotification(article, relations.getT2().getName(), LocalDateTime.now())
                        : Mono.empty());
                return transactionalOperator.transactional(operation)
                    .thenReturn(true)
                    .flatMap(updated -> unpublish
                        ? removeUnpublishedArticleFromGraph(article.getId()).thenReturn(updated)
                        : Mono.just(updated));
            });
    }

    /**
     * 实现查询文章详情并补充作者与子分类、父分类信息，无作者时用默认用户
     */
    @Override
    public Mono<ArticleWithCategoryVO> getArticleDetail(Long id) {
        return getById(id).flatMap(article -> {
            ArticleWithCategoryVO vo = BeanUtil.copyProperties(article, ArticleWithCategoryVO.class);
            Mono<Map<Long, String>> userNames = article.getUserId() == null
                ? Mono.just(Collections.emptyMap())
                : userService.getUserNamesByIds(List.of(article.getUserId()));
            return Mono.zip(userNames, categoryService.getSubCategorySnapshot())
                .map(relations -> {
                    fillAuthorAndCategory(vo, article, relations.getT1(), relations.getT2());
                    return vo;
                });
        });
    }

    /**
     * 实现按ID批量查询文章并转为视图对象列表，内部接口按全量返回（含草稿）供服务间同步使用
     */
    @Override
    public Mono<List<ArticleWithCategoryVO>> getArticleDetailsByIds(Collection<Long> ids) {
        return listByIds(ids).map(article -> BeanUtil.copyProperties(article, ArticleWithCategoryVO.class))
            .collectList();
    }

    /**
     * 实现按标题模糊查询文章并转为视图对象列表，内部接口按全量返回（含草稿）供管理端使用
     */
    @Override
    public Mono<List<ArticleWithCategoryVO>> getArticleDetailsByTitle(String title) {
        return listAllArticlesByTitle(title)
            .map(article -> BeanUtil.copyProperties(article, ArticleWithCategoryVO.class))
            .collectList();
    }

    /**
     * 实现删除指定文章，文章不存在时抛出404业务异常
     */
    @Override
    public Mono<Boolean> deleteArticle(Long id) {
        Mono<Void> operation = articleRepository.findById(id)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_ARTICLE_ID + id)))
            .flatMap(articleRepository::delete);
        return transactionalOperator.transactional(operation).thenReturn(true);
    }

    /**
     * 实现批量删除文章，任一ID不存在时抛出404业务异常
     */
    @Override
    public Mono<Boolean> deleteArticles(List<Long> ids) {
        List<Long> distinctIds = normalizeIds(ids);
        if (distinctIds.isEmpty()) {
            return Mono.just(true);
        }
        Mono<Void> operation = articleRepository.findAllById(distinctIds)
            .count()
            .filter(count -> count == distinctIds.size())
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_ARTICLES)))
            .then(articleRepository.deleteAllById(distinctIds));
        return transactionalOperator.transactional(operation).thenReturn(true);
    }

    /**
     * 实现分页查询指定用户的文章，includeDraft 为 true 时返回全部文章
     */
    @Override
    public Mono<PageDTO<Article>> listArticlesById(long page, long size, Long id, boolean includeDraft) {
        PageRequest pageable = pageRequest(page, size);
        if (includeDraft) {
            return toPage(page, size,
                articleRepository.findByUserIdOrderByCreateAtAsc(id, pageable).collectList(),
                articleRepository.countByUserId(id));
        }
        return toPage(page, size,
            articleRepository.findByUserIdAndStatusOrderByCreateAtAsc(id, 1, pageable).collectList(),
            articleRepository.countByUserIdAndStatus(id, 1));
    }

    /**
     * 实现分页查询指定用户文章并转换为带分类视图，includeDraft 为 true 时返回全部文章
     */
    @Override
    public Mono<PageDTO<ArticleWithCategoryVO>> listArticlesByIdWithCategory(
        long page, long size, Long id, boolean includeDraft) {
        return listArticlesById(page, size, id, includeDraft).flatMap(this::toArticleVoPage);
    }

    /**
     * 实现发布文章，文章不存在或更新行数为0时抛出业务异常
     */
    @Override
    public Mono<Void> publishArticle(Long id) {
        Mono<Void> operation = articleRepository.findById(id)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_ARTICLE)))
            .flatMap(article -> {
                if (isPublished(article)) {
                    return Mono.empty();
                }
                if (article.getUserId() == null) {
                    return Mono.error(unprocessable(Messages.UNDEFINED_USER));
                }
                LocalDateTime publishedAt = LocalDateTime.now();
                Mono<String> authorName = userRepository.findById(article.getUserId())
                    .map(user -> user.getName() == null ? "" : user.getName())
                    .defaultIfEmpty("");
                return Mono.zip(articleRepository.publishById(id), authorName)
                    .flatMap(result -> result.getT1() == 0
                        ? Mono.empty()
                        : enqueuePublishedNotification(article, result.getT2(), publishedAt))
                    .then();
            });
        return transactionalOperator.transactional(operation);
    }

    /**
     * 实现为已发布文章增加阅读量，未发布或更新失败时抛出业务异常
     */
    @Override
    public Mono<Void> addViewArticle(Long id) {
        Mono<Void> operation = articleRepository.findById(id)
            .switchIfEmpty(Mono.error(notFound(Messages.UNDEFINED_ARTICLE)))
            .flatMap(article -> {
                if (!Integer.valueOf(1).equals(article.getStatus())) {
                    return Mono.error(unprocessable(Messages.UNPUBLISH_ADD_VIEW));
                }
                return articleRepository.incrementViews(id);
            })
            .filter(updated -> updated > 0)
            .switchIfEmpty(Mono.error(unprocessable(Messages.ADD_VIEW_ARTICLE)))
            .then();
        return transactionalOperator.transactional(operation);
    }

    /**
     * 实现查询所有未发布文章并以 Flux 流式返回
     */
    @Override
    public Flux<Article> listUnpublishedArticles() {
        return articleRepository.findByStatusOrderByCreateAtAsc(0);
    }

    /**
     * 实现分页查询未发布文章
     */
    @Override
    public Mono<PageDTO<Article>> listUnpublishedArticles(long page, long size) {
        PageRequest pageable = pageRequest(page, size);
        return toPage(page, size,
            articleRepository.findByStatusOrderByCreateAtAsc(0, pageable).collectList(),
            articleRepository.countByStatus(0));
    }

    /**
     * 实现分页查询未发布文章并转换为带分类视图
     */
    @Override
    public Mono<PageDTO<ArticleWithCategoryVO>> listUnpublishedArticlesWithCategory(long page, long size) {
        return listUnpublishedArticles(page, size).flatMap(this::toArticleVoPage);
    }

    /**
     * 实现按标题模糊匹配并流式返回所有文章
     */
    @Override
    public Flux<Article> listAllArticlesByTitle(String articleTitle) {
        return articleRepository.findByTitleContaining(articleTitle);
    }

    /**
     * 实现按ID查询单篇文章
     */
    @Override
    public Mono<Article> getById(Long id) {
        return articleRepository.findById(id);
    }

    /**
     * 实现按ID批量流式查询文章
     */
    @Override
    public Flux<Article> listByIds(Collection<Long> ids) {
        return articleRepository.findAllById(ids);
    }

    /**
     * 实现统计已发布文章总数
     */
    @Override
    public Mono<Long> getTotalArticles() {
        return articleRepository.countByStatus(1);
    }

    // ==================== 统计方法 ====================

    /**
     * 实现统计已发布文章的总阅读量
     */
    @Override
    public Mono<Integer> getTotalViews() {
        return articleRepository.findByStatusOrderByCreateAtAsc(1)
            .map(article -> article.getViews() != null ? article.getViews() : 0)
            .reduce(0, Integer::sum);
    }

    /**
     * 实现统计有文章的活跃作者数
     */
    @Override
    public Mono<Long> getActiveAuthors() {
        return articleRepository.countDistinctUserId().defaultIfEmpty(0L);
    }

    /**
     * 实现计算已发布文章的平均阅读量，结果保留两位小数
     */
    @Override
    public Mono<Double> getAverageViews() {
        return articleRepository.findByStatusOrderByCreateAtAsc(1)
            .map(article -> article.getViews() != null ? article.getViews() : 0)
            .collectList()
            .map(views -> {
                if (views.isEmpty()) {
                    return 0.0;
                }
                double sum = views.stream().mapToInt(Integer::intValue).sum();
                return Math.round(sum / views.size() * 100.0) / 100.0;
            });
    }

    /**
     * 实现统计指定用户已发布文章的数量与总阅读量
     */
    @Override
    public Mono<UserArticleStatsVO> getUserArticleStats(Long userId) {
        return Mono.zip(
            articleRepository.countByUserIdAndStatus(userId, 1),
            articleRepository.sumViewsByUserIdAndStatus(userId, 1))
            .map(result -> new UserArticleStatsVO(result.getT1(), result.getT2()));
    }

    /**
     * 实现查询导出Excel所需的文章全量数据（含用户与分类关联列）
     */
    @Override
    public Mono<List<ArticleExportVO>> getArticlesForExcelExport() {
        return databaseClient.sql(Scripts.EXPORT_ARTICLES_EXCEL_SQL)
            .map((row, metadata) -> toExcelRow(row))
            .all()
            .map(this::toArticleExportVO)
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }

    /**
     * 实现查询已发布阅读量最高的Top10文章并转为同步视图
     */
    @Override
    public Mono<List<ArticleSyncVO>> getTop10Articles() {
        return articleRepository.findTop10ByStatusOrderByViewsDesc(1)
            .map(this::articleToVO)
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }

    /**
     * 实现按子分类分组统计文章数量
     */
    @Override
    public Mono<List<CategoryArticleCountVO>> getCategoryArticleCount() {
        return articleRepository.countBySubCategoryIdGroupBy()
            .map(row -> new CategoryArticleCountVO(row.getSubCategoryId(), row.getCount()))
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }

    /**
     * 实现统计全部月份每月发布文章数量
     */
    @Override
    public Mono<List<MonthlyPublishCountVO>> getMonthlyPublishCount() {
        return articleRepository.countMonthlyPublished()
            .map(row -> new MonthlyPublishCountVO(row.getYearMonth(), row.getCount()))
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }

    /**
     * 实现查询文章数据用于Neo4j同步，支持按更新时间增量
     * 内部接口保持全量返回（含草稿），由图谱侧按发布状态筛选
     */
    @Override
    public Mono<List<ArticleSyncVO>> getNeo4jSyncArticles(String updatedAfter) {
        if (updatedAfter == null || updatedAfter.isBlank()) {
            return articleRepository.findAll()
                .map(this::articleToVO)
                .collectList()
                .map(list -> list.isEmpty() ? new ArrayList<>() : list);
        }
        LocalDateTime after = LocalDateTime.parse(updatedAfter);
        return articleRepository.findByUpdateAtAfter(after)
            .map(this::articleToVO)
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }

    /**
     * 判断文章是否处于已发布状态
     */
    private boolean isPublished(Article article) {
        return article != null && Integer.valueOf(1).equals(article.getStatus());
    }

    /**
     * 在发布事务内写入文章发布通知 outbox 事件，首次发布与审核通过共用同一入口
     */
    private Mono<Void> enqueuePublishedNotification(Article article, String authorName, LocalDateTime publishedAt) {
        if (article == null || article.getId() == null || article.getUserId() == null) {
            return Mono.empty();
        }
        String normalizedAuthorName = authorName == null ? "" : authorName;
        String title = article.getTitle() == null ? "" : article.getTitle();
        return articleNotificationOutboxService.enqueue(new ArticlePublishedNotificationEvent(
            "article-published:" + UUID.randomUUID(),
            article.getId(),
            article.getUserId(),
            normalizedAuthorName,
            title,
            publishedAt.toString()));
    }

    /**
     * 清空文章关联的点赞、收藏与评论，用于取消发布
     */
    private Mono<Void> clearArticleInteractions(Long articleId) {
        return Mono.when(
            articleLikeRepository.deleteByArticleId(articleId),
            articleCollectRepository.deleteByArticleId(articleId),
            commentsRepository.deleteByArticleId(articleId));
    }

    /**
     * 取消发布后向知识图谱发送删除事件，重新发布时由常规同步重新写入节点
     */
    private Mono<Void> removeUnpublishedArticleFromGraph(Long articleId) {
        ChangeEvent event = ChangeEvent.of(SyncResource.ARTICLES, SyncChangeType.DELETE,
            List.of(articleId), SyncAction.UNPUBLISH.value());
        return asyncSyncService.syncNeo4jAsync("ArticleServiceImpl#updateArticle",
            Messages.UNPUBLISH_GRAPH_SYNC_DESCRIPTION, event);
    }

    /**
     * 将导出查询结果行逐列映射为文章 Excel 行模型
     */
    private ArticleExcelRow toExcelRow(Row row) {
        return new ArticleExcelRow(
            row.get("id", Long.class),
            row.get("title", String.class),
            row.get("content", String.class),
            row.get("user_id", Long.class),
            row.get("username", String.class),
            row.get("tags", String.class),
            row.get("status", Integer.class),
            row.get("create_at", LocalDateTime.class),
            row.get("update_at", LocalDateTime.class),
            row.get("views", Integer.class),
            row.get("sub_category_id", Integer.class),
            row.get("sub_category_name", String.class),
            row.get("category_id", Long.class),
            row.get("category_name", String.class),
            row.get("like_count", Long.class),
            row.get("collect_count", Long.class),
            row.get("author_follow_count", Long.class));
    }

    /**
     * 将文章 Excel 行模型转换为导出视图对象
     */
    private ArticleExportVO toArticleExportVO(ArticleExcelRow row) {
        return new ArticleExportVO(
            row.id(), row.title(), row.content(), row.userId(), row.username(),
            row.tags(), row.status(), row.createAt(), row.updateAt(), row.views(),
            row.subCategoryId(), row.subCategoryName(), row.categoryId(),
            row.categoryName(), row.likeCount(), row.collectCount(), row.authorFollowCount());
    }

    /**
     * 将文章分页结果批量补充作者与子分类、分类信息
     */
    private Mono<PageDTO<ArticleWithCategoryVO>> toArticleVoPage(PageDTO<Article> source) {
        List<Article> records = source.getRecords();
        if (records == null || records.isEmpty()) {
            return Mono.just(page(source.getCurrent(), source.getSize(), source.getTotal(), Collections.emptyList()));
        }

        Set<Long> userIds = records.stream().map(Article::getUserId).filter(id -> id != null)
            .collect(Collectors.toSet());
        return Mono.zip(userService.getUserNamesByIds(userIds), categoryService.getSubCategorySnapshot())
            .map(relations -> mapArticlePage(source, relations.getT1(), relations.getT2()));
    }

    /**
     * 将文章实体列表映射为带作者与分类名称的视图分页
     */
    private PageDTO<ArticleWithCategoryVO> mapArticlePage(
        PageDTO<Article> source,
        Map<Long, String> userNames,
        Map<Long, SubCategoryWithParentVO> subCategories) {
        List<ArticleWithCategoryVO> records = source.getRecords().stream().map(article -> {
            ArticleWithCategoryVO vo = BeanUtil.copyProperties(article, ArticleWithCategoryVO.class);
            fillAuthorAndCategory(vo, article, userNames, subCategories);
            return vo;
        }).toList();
        return page(source.getCurrent(), source.getSize(), source.getTotal(), records);
    }

    /**
     * 为文章视图补充作者名与子分类、父分类信息，缺少作者名时用默认用户
     */
    private void fillAuthorAndCategory(ArticleWithCategoryVO vo, Article article,
        Map<Long, String> userNames, Map<Long, SubCategoryWithParentVO> subCategories) {
        String username = article.getUserId() == null ? null : userNames.get(article.getUserId());
        vo.setUsername(username == null || username.isBlank() ? Defaults.DEFAULT_USER : username);
        if (article.getSubCategoryId() == null) {
            return;
        }
        SubCategoryWithParentVO subCategory = subCategories.get(article.getSubCategoryId().longValue());
        if (subCategory == null) {
            return;
        }
        vo.setSubCategoryName(subCategory.getName());
        if (subCategory.getCategoryName() != null) {
            vo.setCategoryId(subCategory.getCategoryId());
            vo.setCategoryName(subCategory.getCategoryName());
        }
    }

    /**
     * 合并记录与总数两个异步源并组装分页对象
     */
    private <T> Mono<PageDTO<T>> toPage(long current, long size, Mono<List<T>> records, Mono<Long> total) {
        return Mono.zip(records, total).map(result -> page(current, size, result.getT2(), result.getT1()));
    }

    /**
     * 组装分页结果的当前页、页大小、总数与记录
     */
    private <T> PageDTO<T> page(long current, long size, long total, List<T> records) {
        PageDTO<T> result = new PageDTO<>();
        result.setCurrent(current);
        result.setSize(size);
        result.setTotal(total);
        result.setRecords(records);
        return result;
    }

    /**
     * 构造分页请求，页码从1起始转0起始并限制每页最大1000条
     */
    private PageRequest pageRequest(long page, long size) {
        return PageRequest.of((int) Math.max(0, page - 1), (int) Math.max(1, Math.min(size, 1000)));
    }

    /**
     * 对ID列表去空并去重，空入参返回空列表
     */
    private List<Long> normalizeIds(List<Long> ids) {
        return ids == null ? List.of() : ids.stream().filter(id -> id != null).distinct().toList();
    }

    /**
     * 构造404资源不存在的业务异常
     */
    private BusinessException notFound(String message) {
        return BusinessException.builder().httpStatus(HttpCode.NOT_FOUND).errorMessage(message).build();
    }

    /**
     * 构造422不可处理实体的业务异常
     */
    private BusinessException unprocessable(String message) {
        return BusinessException.builder().httpStatus(HttpCode.UNPROCESSABLE_ENTITY).errorMessage(message).build();
    }

    /**
     * 文章实体转同步视图对象，用于内部接口返回通用数据
     */
    private ArticleSyncVO articleToVO(Article article) {
        return new ArticleSyncVO(
            article.getId(),
            article.getTitle(),
            article.getContent(),
            article.getUserId(),
            article.getTags(),
            article.getStatus(),
            article.getViews(),
            article.getSubCategoryId(),
            article.getCreateAt(),
            article.getUpdateAt());
    }
}
