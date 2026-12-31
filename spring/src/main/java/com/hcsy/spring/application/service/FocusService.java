package com.hcsy.spring.application.service;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.vo.AuthorFollowStatisticsVO;
import com.hcsy.spring.entity.vo.FocusFollowerIdsVO;
import com.hcsy.spring.entity.vo.FocusSyncVO;
import com.hcsy.spring.entity.vo.FocusUserVO;

import reactor.core.publisher.Mono;

/**
 * 用户关注业务接口，定义关注与取关、关注与粉丝列表分页查询、关注数粉丝数统计、趋势分析及Neo4j同步数据获取等响应式操作
 */
public interface FocusService {
    /**
     * 按关注关系主键游标分页获取作者的粉丝用户 ID
     */
    Mono<FocusFollowerIdsVO> getFollowerIds(Long authorId, long afterId, int limit);

    /**
     * 让用户关注目标用户，已关注时返回 false
     */
    Mono<Boolean> addFocus(Long userId, Long focusId);

    /**
     * 取消用户对目标用户的关注，未关注时返回 false
     */
    Mono<Boolean> removeFocus(Long userId, Long focusId);

    /**
     * 查询用户是否已关注目标用户
     */
    Mono<Boolean> isFocused(Long userId, Long focusId);

    Mono<Map<Long, Long>> getFollowerCountsByUserIds(List<Long> ids);

    Mono<Set<Long>> listFocusedUserIds(Long viewer, List<Long> ids);

    /**
     * 分页查询用户的关注列表并补充被关注用户信息
     */
    Mono<PageDTO<FocusUserVO>> listUserFocuses(Long userId, long page, long size);

    /**
     * 分页查询用户的粉丝列表并补充粉丝用户信息
     */
    Mono<PageDTO<FocusUserVO>> listUserFollowers(Long userId, long page, long size);

    /**
     * 统计用户的关注数
     */
    Mono<Long> getFocusCountByUserId(Long userId);

    /**
     * 统计用户的粉丝数
     */
    Mono<Long> getFollowerCountByUserId(Long userId);

    /**
     * 获取指定时间段内的新增粉丝数
     */
    Mono<Long> getFollowersInPeriod(Long userId, LocalDateTime startDate, LocalDateTime endDate);

    /** 获取当前关注总数及截至指定日期的四周关注统计 */
    Mono<AuthorFollowStatisticsVO> getAuthorFollowStatistics(Long userId, LocalDate asOf);

    /**
     * 获取关注数据，用于Neo4j同步
     *
     * @param updatedAfter
     *                         增量同步时间（ISO格式），为空则全量
     */
    Mono<List<FocusSyncVO>> getNeo4jSyncFocus(String updatedAfter);
}
