package com.hcsy.spring.infra.repository;

import java.time.LocalDateTime;
import java.util.Collection;

import org.springframework.data.domain.Pageable;
import org.springframework.data.r2dbc.repository.Modifying;
import org.springframework.data.r2dbc.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.ArticleCollect;
import com.hcsy.spring.entity.vo.DateCountVO;
import com.hcsy.spring.entity.vo.IdCountVO;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * 负责文章收藏记录（ArticleCollect）的响应式数据访问，含收藏判断、统计与同步抓取
 */
public interface ArticleCollectRepository extends ReactiveCrudRepository<ArticleCollect, Long> {
    /**
     * 判断用户是否已收藏指定文章
     */
    Mono<Boolean> existsByArticleIdAndUserId(Long articleId, Long userId);

    /** 按业务键查询互动关系 */
    Mono<ArticleCollect> findByArticleIdAndUserId(Long articleId, Long userId);

    /** 删除指定关系并返回实际删除行数 */
    @Modifying
    @Query("DELETE FROM collects WHERE id = :id")
    Mono<Integer> deleteRelationById(@Param("id") Long id);

    /**
     * 删除指定文章的全部收藏记录，用于文章取消发布时清理互动数据
     */
    Mono<Void> deleteByArticleId(Long articleId);

    /**
     * 按收藏时间倒序分页查询用户收藏的文章记录
     */
    Flux<ArticleCollect> findByUserIdOrderByCreatedTimeDesc(Long userId, Pageable pageable);

    /**
     * 统计用户收藏的文章总数
     */
    Mono<Long> countByUserId(Long userId);

    /**
     * 统计指定文章的收藏总数
     */
    Mono<Long> countByArticleId(Long articleId);

    /**
     * 统计指定作者已发布文章收到的收藏总数
     */
    @Query("""
        SELECT COUNT(*) FROM collects AS c
        INNER JOIN articles AS a ON c.article_id = a.id
        WHERE a.user_id = :userId AND a.status = 1
        """)
    Mono<Long> countByArticleAuthorId(@Param("userId") Long userId);

    /**
     * 批量统计多篇文章的收藏数，避免 N+1 查询
     */
    @Query("""
        SELECT article_id AS id, COUNT(*) AS count
        FROM collects
        WHERE article_id IN (:ids)
        GROUP BY article_id
        """)
    Flux<IdCountVO> countGroupByArticleIdIn(@Param("ids") Collection<Long> articleIds);

    @Query("SELECT article_id FROM collects WHERE user_id = :viewer AND article_id IN (:ids)")
    Flux<Long> listCollectedArticleIds(@Param("viewer") Long viewer, @Param("ids") Collection<Long> ids);

    /**
     * 按天分组统计用户在指定时间段内的收藏数量并按日期升序返回，用于收藏月度趋势统计
     */
    @Query("""
        SELECT DATE(created_time) AS date, COUNT(*) AS count
        FROM collects
        WHERE user_id = :userId AND created_time >= :firstDay AND created_time < :lastDay
        GROUP BY DATE(created_time)
        ORDER BY DATE(created_time)
        """)
    Flux<DateCountVO> countMonthlyByUserIdGroupByDate(
        @Param("userId") Long userId,
        @Param("firstDay") LocalDateTime firstDay,
        @Param("lastDay") LocalDateTime lastDay);

    /**
     * 查询最近 :limit 条收藏记录（按 id 倒序），用于Neo4j同步全量抓取
     * 收藏表数据量可达百万级，一次性全量加载会耗时过长并拖垮同步任务
     */
    @Query("SELECT * FROM collects ORDER BY id DESC LIMIT :limit")
    Flux<ArticleCollect> findLatestForSync(@Param("limit") int limit);

    /**
     * 查询 created_time > :after 且不超过 :limit 条的收藏记录，用于Neo4j增量同步
     * 排序键与 idx_created_time_id (created_time, id) 一致，避免排序回退到 filesort
     */
    @Query("SELECT * FROM collects WHERE created_time > :after ORDER BY created_time DESC, id DESC LIMIT :limit")
    Flux<ArticleCollect> findLatestAfterForSync(
        @Param("after") LocalDateTime after, @Param("limit") int limit);

    /** 获取数仓同步的最新水位线记录 */
    Mono<ArticleCollect> findFirstByOrderByCreatedTimeDescIdDesc();

    /** 查询数仓水位线范围内的记录，包含空水位线 */
    @Query("""
        SELECT * FROM `collects`
        WHERE created_time IS NULL OR (created_time <= :upperBound AND (:updatedAfter IS NULL OR created_time > :updatedAfter))
        ORDER BY created_time, id
        LIMIT :limit OFFSET :offset
        """)
    Flux<ArticleCollect> findWarehousePage(LocalDateTime updatedAfter, LocalDateTime upperBound, int offset, int limit);
}
