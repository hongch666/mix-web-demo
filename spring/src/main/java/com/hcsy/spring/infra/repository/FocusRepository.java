package com.hcsy.spring.infra.repository;

import java.time.LocalDateTime;
import java.util.Collection;

import org.springframework.data.domain.Pageable;
import org.springframework.data.r2dbc.repository.Modifying;
import org.springframework.data.r2dbc.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.data.repository.reactive.ReactiveCrudRepository;

import com.hcsy.spring.entity.po.Focus;
import com.hcsy.spring.entity.projection.AuthorFollowCounts;
import com.hcsy.spring.entity.vo.IdCountVO;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * 负责用户关注关系实体（Focus）的响应式数据访问，含关注与粉丝的查询统计及同步抓取
 */
public interface FocusRepository extends ReactiveCrudRepository<Focus, Long> {
    /**
     * 按关注关系主键游标查询作者粉丝实体，避免 DTO 投影列名映射为空
     */
    @Query("SELECT * FROM focus WHERE focus_id = :authorId AND id > :afterId ORDER BY id ASC LIMIT :limit")
    Flux<Focus> findFollowerIdsAfterId(
        @Param("authorId") Long authorId,
        @Param("afterId") Long afterId,
        @Param("limit") int limit);

    /**
     * 判断用户是否已关注指定用户
     */
    Mono<Boolean> existsByUserIdAndFocusId(Long userId, Long focusId);

    /** 按业务键查询互动关系 */
    Mono<Focus> findByUserIdAndFocusId(Long userId, Long focusId);

    /** 删除指定关系并返回实际删除行数 */
    @Modifying
    @Query("DELETE FROM focus WHERE id = :id")
    Mono<Integer> deleteRelationById(@Param("id") Long id);

    /**
     * 按关注时间倒序分页查询用户关注的人列表
     */
    Flux<Focus> findByUserIdOrderByCreatedTimeDesc(Long userId, Pageable pageable);

    /**
     * 按关注时间倒序分页查询关注指定用户的粉丝列表
     */
    Flux<Focus> findByFocusIdOrderByCreatedTimeDesc(Long focusId, Pageable pageable);

    /**
     * 统计用户关注他人的数量
     */
    Mono<Long> countByUserId(Long userId);

    /**
     * 统计指定用户的被关注（粉丝）数量
     */
    Mono<Long> countByFocusId(Long focusId);

    /**
     * 批量统计多个用户的被关注数，避免 N+1 查询
     */
    @Query("""
        SELECT focus_id AS id, COUNT(*) AS count
        FROM focus
        WHERE focus_id IN (:ids)
        GROUP BY focus_id
        """)
    Flux<IdCountVO> countGroupByFocusIdIn(@Param("ids") Collection<Long> userIds);

    @Query("SELECT focus_id FROM focus WHERE user_id = :viewer AND focus_id IN (:ids)")
    Flux<Long> listFocusedUserIds(@Param("viewer") Long viewer, @Param("ids") Collection<Long> ids);

    /**
     * 统计指定用户在时间段内新增的粉丝数量
     */
    @Query("""
        SELECT COUNT(*) FROM focus
        WHERE focus_id = :userId AND created_time >= :startDate AND created_time <= :endDate
        """)
    Mono<Long> countFollowersInPeriod(
        @Param("userId") Long userId,
        @Param("startDate") LocalDateTime startDate,
        @Param("endDate") LocalDateTime endDate);

    /** 按用户聚合当前关注总数及四个区间的计数，复用 idx_user_created 覆盖索引 */
    @Query("""
        SELECT COUNT(*) AS total_authors,
               COUNT(CASE WHEN created_time >= :firstStart AND created_time < :secondStart THEN 1 END) AS first_week,
               COUNT(CASE WHEN created_time >= :secondStart AND created_time < :thirdStart THEN 1 END) AS second_week,
               COUNT(CASE WHEN created_time >= :thirdStart AND created_time < :fourthStart THEN 1 END) AS third_week,
               COUNT(CASE WHEN created_time >= :fourthStart AND created_time < :endExclusive THEN 1 END) AS fourth_week
        FROM focus
        WHERE user_id = :userId
        """)
    Mono<AuthorFollowCounts> countAuthorFollows(
        @Param("userId") Long userId,
        @Param("firstStart") LocalDateTime firstStart,
        @Param("secondStart") LocalDateTime secondStart,
        @Param("thirdStart") LocalDateTime thirdStart,
        @Param("fourthStart") LocalDateTime fourthStart,
        @Param("endExclusive") LocalDateTime endExclusive);

    /**
     * 查询最近 :limit 条关注记录（按 id 倒序），用于Neo4j同步全量抓取
     * 关注表数据量较大，一次性全量加载会耗时过长并拖垮同步任务
     */
    @Query("SELECT * FROM focus ORDER BY id DESC LIMIT :limit")
    Flux<Focus> findLatestForSync(@Param("limit") int limit);

    /**
     * 查询 created_time > :after 且不超过 :limit 条的关注记录，用于Neo4j增量同步
     * 排序键与 idx_created_time_id (created_time, id) 一致，避免排序回退到 filesort
     */
    @Query("SELECT * FROM focus WHERE created_time > :after ORDER BY created_time DESC, id DESC LIMIT :limit")
    Flux<Focus> findLatestAfterForSync(
        @Param("after") LocalDateTime after, @Param("limit") int limit);

    /** 获取数仓同步的最新水位线记录 */
    Mono<Focus> findFirstByOrderByCreatedTimeDescIdDesc();

    /** 查询数仓水位线范围内的记录，包含空水位线 */
    @Query("""
        SELECT * FROM `focus`
        WHERE created_time IS NULL OR (created_time <= :upperBound AND (:updatedAfter IS NULL OR created_time > :updatedAfter))
        ORDER BY created_time, id
        LIMIT :limit OFFSET :offset
        """)
    Flux<Focus> findWarehousePage(LocalDateTime updatedAfter, LocalDateTime upperBound, int offset, int limit);
}
