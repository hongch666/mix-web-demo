package com.hcsy.spring.application.service.impl;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.ArticleLikeService;
import com.hcsy.spring.application.service.ArticleService;
import com.hcsy.spring.application.service.NotificationOutboxService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.assembler.ArticleInteractionAssembler;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.event.InteractionNotificationEvent;
import com.hcsy.spring.entity.po.ArticleLike;
import com.hcsy.spring.entity.vo.ArticleLikeVO;
import com.hcsy.spring.entity.vo.ArticleRelationSyncVO;
import com.hcsy.spring.entity.vo.IdCountVO;
import com.hcsy.spring.entity.vo.MapDataVO;
import com.hcsy.spring.infra.repository.ArticleLikeRepository;
import com.hcsy.spring.infra.repository.ArticleRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Mono;

/**
 * ArticleLikeService 的实现，在事务中完成文章点赞的查重写入与取消删除，并组装点赞分页视图与各类点赞统计数据
 */
@Service
@RequiredArgsConstructor
public class ArticleLikeServiceImpl implements ArticleLikeService {

    private final ArticleLikeRepository articleLikeRepository;
    private final ArticleInteractionAssembler assembler;
    private final TransactionalOperator transactionalOperator;
    private final ArticleService articleService;

    private final NotificationOutboxService notificationOutboxService;
    private final ArticleRepository notificationArticleRepository;
    private final UserRepository notificationUserRepository;

    /**
     * 实现点赞文章，仅已发布文章可点赞，在事务中查重后写入点赞记录，已存在返回 false
     */
    @Override
    public Mono<Boolean> addLike(Long articleId, Long userId) {
        return ensurePublished(articleId).then(Mono.defer(() -> {
            Mono<Boolean> operation = articleLikeRepository.existsByArticleIdAndUserId(articleId, userId)
                .flatMap(exists -> {
                    if (exists) {
                        return Mono.just(false);
                    }
                    ArticleLike like = new ArticleLike();
                    like.setArticleId(articleId);
                    like.setUserId(userId);
                    like.setCreatedTime(LocalDateTime.now());
                    return articleLikeRepository.save(like)
                        .onErrorResume(DuplicateKeyException.class, ignored -> Mono.empty())
                        .flatMap(saved -> notifyInteraction(saved, InteractionNotificationEvent.Type.ARTICLE_LIKED,
                            saved.getCreatedTime()).thenReturn(true))
                        .defaultIfEmpty(false);
                });
            return transactionalOperator.transactional(operation);
        }));
    }

    /**
     * 实现取消点赞，在事务中确认存在后删除，未点赞返回 false
     */
    @Override
    public Mono<Boolean> removeLike(Long articleId, Long userId) {
        return transactionalOperator.transactional(articleLikeRepository.findByArticleIdAndUserId(articleId, userId)
            .flatMap(relation -> articleLikeRepository.deleteRelationById(relation.getId())
                .flatMap(deleted -> deleted == 1
                    ? notifyInteraction(relation, InteractionNotificationEvent.Type.ARTICLE_UNLIKED,
                        LocalDateTime.now())
                        .thenReturn(true)
                    : Mono.just(false)))
            .defaultIfEmpty(false));
    }

    /**
     * 实现查询用户是否已点赞指定文章
     */
    @Override
    public Mono<Boolean> isLiked(Long articleId, Long userId) {
        return articleLikeRepository.existsByArticleIdAndUserId(articleId, userId);
    }

    @Override
    public Mono<Map<Long, Long>> getLikeCountsByArticleIds(List<Long> ids) {
        return ids.isEmpty()
            ? Mono.just(Map.of())
            : articleLikeRepository.countGroupByArticleIdIn(ids).collectMap(IdCountVO::getId, IdCountVO::getCount);
    }

    @Override
    public Mono<Set<Long>> listLikedArticleIds(Long viewer, List<Long> ids) {
        return ids.isEmpty()
            ? Mono.just(Set.of())
            : articleLikeRepository.listLikedArticleIds(viewer, ids).collectList().map(Set::copyOf);
    }

    /**
     * 实现分页查询用户点赞列表，组装点赞视图与总数
     */
    @Override
    public Mono<PageDTO<ArticleLikeVO>> listUserLikes(Long userId, long page, long size) {
        Mono<List<ArticleLikeVO>> records = articleLikeRepository
            .findByUserIdOrderByCreatedTimeDesc(userId, pageRequest(page, size))
            .collectList()
            .flatMap(assembler::toLikeVOs);
        return Mono.zip(records, articleLikeRepository.countByUserId(userId))
            .map(result -> page(page, size, result.getT2(), result.getT1()));
    }

    /**
     * 实现统计指定文章的点赞总数
     */
    @Override
    public Mono<Long> getLikeCountByArticleId(Long articleId) {
        return articleLikeRepository.countByArticleId(articleId);
    }

    // ==================== 统计方法 ====================

    /** 统计全部文章点赞记录数量 */
    @Override
    public Mono<Long> getTotalLikes() {
        return articleLikeRepository.count();
    }

    /**
     * 实现统计指定用户的点赞记录总数
     */
    @Override
    public Mono<Long> getUserTotalLikes(Long userId) {
        return articleLikeRepository.countByUserId(userId);
    }

    /**
     * 实现统计指定作者已发布文章收到的点赞总数
     */
    @Override
    public Mono<Long> getAuthorReceivedLikes(Long userId) {
        return articleLikeRepository.countByArticleAuthorId(userId);
    }

    /**
     * 实现计算每篇文章的平均点赞数，结果保留两位小数
     */
    @Override
    public Mono<Double> getAverageLikes() {
        return Mono.zip(articleService.getTotalArticles(), getTotalLikes())
            .flatMap(result -> {
                long totalArticles = result.getT1();
                long totalLikes = result.getT2();
                if (totalArticles == 0) {
                    return Mono.just(0.0);
                }
                return Mono.just(Math.round(totalLikes * 100.0 / totalArticles) / 100.0);
            });
    }

    /**
     * 实现统计用户本月每日点赞趋势与总数
     */
    @Override
    public Mono<MapDataVO> getMonthlyLikeTrend(Long userId) {
        LocalDate today = LocalDate.now();
        LocalDateTime firstDay = today.withDayOfMonth(1).atStartOfDay();
        LocalDateTime lastDay;
        if (today.getMonthValue() == 12) {
            lastDay = LocalDate.of(today.getYear() + 1, 1, 1).atStartOfDay();
        } else {
            lastDay = LocalDate.of(today.getYear(), today.getMonthValue() + 1, 1).atStartOfDay();
        }

        return articleLikeRepository.countMonthlyByUserIdGroupByDate(userId, firstDay, lastDay)
            .map(row -> {
                Map<String, Object> trend = new HashMap<>();
                trend.put("date", row.getDate().toString());
                trend.put("count", row.getCount());
                return trend;
            })
            .collectList()
            .map(dailyTrends -> {
                Map<String, Object> result = new HashMap<>();
                result.put("daily_trends", dailyTrends);
                long total = dailyTrends.stream()
                    .mapToLong(t -> ((Number) t.get("count")).longValue())
                    .sum();
                result.put("total", total);
                return new MapDataVO(result);
            });
    }

    /**
     * 实现查询点赞关系数据用于Neo4j同步，全量时仅取最近限定条数
     */
    @Override
    public Mono<List<ArticleRelationSyncVO>> getNeo4jSyncLikes(String updatedAfter) {
        // 点赞表数据量可达百万级，全量同步仅取最近 NEO4J_SYNC_LIMIT 条，避免一次性加载全部导致耗时过长、连接/令牌超时
        if (updatedAfter == null || updatedAfter.isBlank()) {
            return articleLikeRepository.findLatestForSync(Defaults.NEO4J_SYNC_LIMIT)
                .map(this::likeToVO)
                .collectList()
                .map(list -> list.isEmpty() ? new ArrayList<>() : list);
        }
        LocalDateTime after = LocalDateTime.parse(updatedAfter);
        return articleLikeRepository.findLatestAfterForSync(after, Defaults.NEO4J_SYNC_LIMIT)
            .map(this::likeToVO)
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }
    /**
     * 构造分页请求，页码从1起始转0起始并限制每页最大1000条
     */
    private PageRequest pageRequest(long page, long size) {
        return PageRequest.of((int) Math.max(0, page - 1), (int) Math.max(1, Math.min(size, 1000)));
    }

    /**
     * 组装点赞分页结果的当前页、页大小、总数与记录
     */
    private PageDTO<ArticleLikeVO> page(long current, long size, long total, List<ArticleLikeVO> records) {
        PageDTO<ArticleLikeVO> result = new PageDTO<>();
        result.setCurrent(current);
        result.setSize(size);
        result.setTotal(total);
        result.setRecords(records);
        return result;
    }

    /**
     * 点赞实体转同步视图对象，字段名与数据库列名保持一致，用于 Neo4j 同步
     */
    private ArticleRelationSyncVO likeToVO(ArticleLike like) {
        return new ArticleRelationSyncVO(like.getUserId(), like.getArticleId(), like.getCreatedTime());
    }

    /**
     * 校验文章已发布，文章不存在或未发布时抛出业务异常
     */
    private Mono<Void> ensurePublished(Long articleId) {
        return articleService.getById(articleId)
            .switchIfEmpty(Mono.error(BusinessException.builder().httpStatus(HttpCode.NOT_FOUND)
                .errorMessage(Messages.UNDEFINED_ARTICLE).build()))
            .filter(article -> Integer.valueOf(1).equals(article.getStatus()))
            .switchIfEmpty(Mono.error(BusinessException.builder().httpStatus(HttpCode.UNPROCESSABLE_ENTITY)
                .errorMessage(Messages.ARTICLE_INTERACTION_UNPUBLISHED).build()))
            .then();
    }

    /** 保存互动通知快照 */
    private Mono<Void> notifyInteraction(ArticleLike relation, InteractionNotificationEvent.Type type,
        LocalDateTime occurredAt) {
        return Mono.zip(notificationArticleRepository.findById(relation.getArticleId()),
            notificationUserRepository.findById(relation.getUserId()).map(user -> user.getName())
                .defaultIfEmpty(Messages.NOTIFICATION_USER_PREFIX + relation.getUserId()))
            .flatMap(snapshot -> notificationOutboxService.enqueue(type, relation.getId(),
                new InteractionNotificationEvent(relation.getUserId(), snapshot.getT2(), snapshot.getT1().getUserId(),
                    relation.getId(), relation.getArticleId(), snapshot.getT1().getTitle(), null, null,
                    DateTimeFormatter.ISO_LOCAL_DATE_TIME.format(occurredAt))));
    }

}
