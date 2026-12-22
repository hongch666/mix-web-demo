package com.hcsy.spring.infra.repository;

import java.time.LocalDateTime;
import java.util.Collection;
import java.util.List;

import org.springframework.data.r2dbc.repository.Modifying;
import org.springframework.data.r2dbc.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.Comments;
import com.hcsy.spring.entity.vo.DateCountVO;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * 负责文章评论实体（Comments）的响应式数据访问，含评论查询、AI 评论清理与趋势统计
 */
public interface CommentsRepository extends ReactiveCrudRepository<Comments, Long> {
    /**
     * 统计指定用户发表的评论总数
     */
    Mono<Long> countByUserId(Long userId);

    /**
     * 统计指定文章下来自给定用户集合的评论数量，用于统计 AI 用户评论数
     */
    Mono<Long> countByArticleIdAndUserIdIn(@Param("articleId") Long articleId, @Param("userIds") List<Long> userIds);

    /**
     * 删除指定文章下来自给定用户集合的评论，用于清理 AI 评论
     */
    @Modifying
    Mono<Integer> deleteByArticleIdAndUserIdIn(@Param("articleId") Long articleId,
        @Param("userIds") List<Long> userIds);

    /**
     * 删除指定文章的全部评论，用于文章取消发布时清理互动数据
     */
    Mono<Void> deleteByArticleId(Long articleId);

    /**
     * 按天分组统计用户在指定时间段内的评论数量并按日期升序返回，用于评论月度趋势统计
     */
    @Query("""
        SELECT DATE(create_time) AS date, COUNT(*) AS count
        FROM comments
        WHERE user_id = :userId AND create_time >= :firstDay AND create_time < :lastDay
        GROUP BY DATE(create_time)
        ORDER BY DATE(create_time)
        """)
    Flux<DateCountVO> countMonthlyByUserIdGroupByDate(
        @Param("userId") Long userId,
        @Param("firstDay") LocalDateTime firstDay,
        @Param("lastDay") LocalDateTime lastDay);

    /**
     * 批量查询多篇文章中星级大于0的评论，用于统计文章评论评分
     * 一次 IN 查询拉取全部相关评论，避免逐篇文章查询导致的 N+1 问题
     */
    @Query("""
        SELECT * FROM comments
        WHERE article_id IN (:ids) AND star > 0
        """)
    Flux<Comments> findScoredByArticleIdIn(@Param("ids") Collection<Long> articleIds);

    /**
     * 查询最近 :limit 条评论（按 id 倒序），用于Neo4j同步全量抓取
     * 评论表数据量较大，一次性全量加载会耗时过长并拖垮同步任务
     */
    @Query("SELECT * FROM comments ORDER BY id DESC LIMIT :limit")
    Flux<Comments> findLatestForSync(@Param("limit") int limit);

    /**
     * 查询 update_time > :after 且不超过 :limit 条的评论，用于Neo4j增量同步
     * 排序键与 idx_update_time_id (update_time, id) 一致，避免排序回退到 filesort
     */
    @Query("SELECT * FROM comments WHERE update_time > :after ORDER BY update_time DESC, id DESC LIMIT :limit")
    Flux<Comments> findLatestAfterForSync(
        @Param("after") LocalDateTime after, @Param("limit") int limit);

    /** 评论筛选与计数共享的查询条件 */
    String FILTERED_COMMENTS = """
        FROM comments
        WHERE user_id IN (:userIds)
            AND (:matchArticle = FALSE OR article_id IN (:articleIds))
            AND (:contentPattern IS NULL OR content LIKE :contentPattern)
        """;

    /** 按用户、文章与可选内容筛选评论，使用固定排序列 */
    @Query("SELECT * " + FILTERED_COMMENTS + """
        ORDER BY CASE WHEN :byStar THEN star END DESC,
                 CASE WHEN NOT :byStar THEN create_time END DESC
        LIMIT :limit OFFSET :offset
        """)
    Flux<Comments> findFiltered(List<Long> userIds, boolean matchArticle, List<Long> articleIds,
        String contentPattern, boolean byStar, int limit, long offset);

    /** 统计与评论分页一致的记录 */
    @Query("SELECT COUNT(*) " + FILTERED_COMMENTS)
    Mono<Long> countFiltered(List<Long> userIds, boolean matchArticle, List<Long> articleIds, String contentPattern);

    /** 流式读取指定文章的用户评论 */
    Flux<Comments> findByArticleIdAndUserIdInOrderByCreateTimeDesc(Long articleId, Collection<Long> userIds);

    /** 获取数仓同步的最新水位线记录 */
    Mono<Comments> findFirstByOrderByUpdateTimeDescIdDesc();

    /** 查询数仓水位线范围内的记录，包含空水位线 */
    @Query("""
        SELECT * FROM `comments`
        WHERE update_time IS NULL OR (update_time <= :upperBound AND (:updatedAfter IS NULL OR update_time > :updatedAfter))
        ORDER BY update_time, id
        LIMIT :limit OFFSET :offset
        """)
    Flux<Comments> findWarehousePage(LocalDateTime updatedAfter, LocalDateTime upperBound, int offset, int limit);
}
