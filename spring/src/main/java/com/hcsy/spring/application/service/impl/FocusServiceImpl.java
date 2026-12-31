package com.hcsy.spring.application.service.impl;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;

import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.domain.PageRequest;
import org.springframework.stereotype.Service;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.FocusService;
import com.hcsy.spring.application.service.NotificationOutboxService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.event.InteractionNotificationEvent;
import com.hcsy.spring.entity.po.Focus;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.vo.AuthorFollowStatisticsVO;
import com.hcsy.spring.entity.vo.AuthorFollowStatisticsVO.Week;
import com.hcsy.spring.entity.vo.FocusFollowerIdsVO;
import com.hcsy.spring.entity.vo.FocusSyncVO;
import com.hcsy.spring.entity.vo.FocusUserVO;
import com.hcsy.spring.entity.vo.IdCountVO;
import com.hcsy.spring.infra.repository.FocusRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import cn.hutool.core.bean.BeanUtil;
import lombok.RequiredArgsConstructor;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;

/**
 * FocusService 的实现，在事务中维护用户关注关系的查重写入与取消删除，并提供关注粉丝列表分页、计数统计与时段趋势查询
 */
@Service
@RequiredArgsConstructor
public class FocusServiceImpl implements FocusService {

    private final FocusRepository focusRepository;
    private final UserRepository userRepository;
    private final TransactionalOperator transactionalOperator;

    private final NotificationOutboxService notificationOutboxService;

    /**
     * 按关注记录 ID 游标获取粉丝 ID，并用额外一条记录判断是否还有后续结果
     */
    @Override
    public Mono<FocusFollowerIdsVO> getFollowerIds(Long authorId, long afterId, int limit) {
        if (authorId == null || authorId <= 0 || afterId < 0 || limit < 1 || limit > 500) {
            return Mono.error(BusinessException.builder().httpStatus(HttpCode.BAD_REQUEST)
                .errorMessage(Messages.FOLLOWER_CURSOR_PARAM_INVALID).build());
        }
        return focusRepository.findFollowerIdsAfterId(authorId, afterId, limit + 1)
            .collectList()
            .map(rows -> toFollowerIds(rows, limit));
    }

    /**
     * 实现关注用户，在事务中查重后写入关注记录，已关注返回 false
     */
    @Override
    public Mono<Boolean> addFocus(Long userId, Long focusId) {
        Mono<Boolean> operation = focusRepository.existsByUserIdAndFocusId(userId, focusId)
            .flatMap(exists -> {
                if (exists) {
                    return Mono.just(false);
                }
                Focus focus = new Focus();
                focus.setUserId(userId);
                focus.setFocusId(focusId);
                focus.setCreatedTime(LocalDateTime.now());
                return focusRepository.save(focus)
                    .onErrorResume(DuplicateKeyException.class, ignored -> Mono.empty())
                    .flatMap(saved -> notifyInteraction(saved, InteractionNotificationEvent.Type.USER_FOLLOWED,
                        saved.getCreatedTime()).thenReturn(true))
                    .defaultIfEmpty(false);
            });
        return transactionalOperator.transactional(operation);
    }

    /**
     * 实现取消关注，在事务中确认存在后删除，未关注返回 false
     */
    @Override
    public Mono<Boolean> removeFocus(Long userId, Long focusId) {
        return transactionalOperator.transactional(focusRepository.findByUserIdAndFocusId(userId, focusId)
            .flatMap(relation -> focusRepository.deleteRelationById(relation.getId())
                .flatMap(deleted -> deleted == 1
                    ? notifyInteraction(relation, InteractionNotificationEvent.Type.USER_UNFOLLOWED,
                        LocalDateTime.now())
                        .thenReturn(true)
                    : Mono.just(false)))
            .defaultIfEmpty(false));
    }

    /**
     * 实现查询用户是否已关注目标用户
     */
    @Override
    public Mono<Boolean> isFocused(Long userId, Long focusId) {
        return focusRepository.existsByUserIdAndFocusId(userId, focusId);
    }

    @Override
    public Mono<Map<Long, Long>> getFollowerCountsByUserIds(List<Long> ids) {
        return ids.isEmpty()
            ? Mono.just(Map.of())
            : focusRepository.countGroupByFocusIdIn(ids).collectMap(IdCountVO::getId, IdCountVO::getCount);
    }

    @Override
    public Mono<Set<Long>> listFocusedUserIds(Long viewer, List<Long> ids) {
        return ids.isEmpty()
            ? Mono.just(Set.of())
            : focusRepository.listFocusedUserIds(viewer, ids).collectList().map(Set::copyOf);
    }

    /**
     * 实现分页查询用户关注列表并补充被关注用户信息
     */
    @Override
    public Mono<PageDTO<FocusUserVO>> listUserFocuses(Long userId, long page, long size) {
        Flux<Focus> query = focusRepository.findByUserIdOrderByCreatedTimeDesc(userId, pageRequest(page, size));
        return buildPage(query, focusRepository.countByUserId(userId), page, size, Focus::getFocusId);
    }

    /**
     * 实现分页查询用户粉丝列表并补充粉丝用户信息
     */
    @Override
    public Mono<PageDTO<FocusUserVO>> listUserFollowers(Long userId, long page, long size) {
        Flux<Focus> query = focusRepository.findByFocusIdOrderByCreatedTimeDesc(userId, pageRequest(page, size));
        return buildPage(query, focusRepository.countByFocusId(userId), page, size, Focus::getUserId);
    }

    /**
     * 实现统计用户的关注数
     */
    @Override
    public Mono<Long> getFocusCountByUserId(Long userId) {
        return focusRepository.countByUserId(userId);
    }

    /**
     * 实现统计用户的粉丝数
     */
    @Override
    public Mono<Long> getFollowerCountByUserId(Long userId) {
        return focusRepository.countByFocusId(userId);
    }

    // ==================== 统计方法 ====================

    /** 统计指定时间范围内的新增粉丝 */
    @Override
    public Mono<Long> getFollowersInPeriod(Long userId, LocalDateTime startDate, LocalDateTime endDate) {
        return focusRepository.countFollowersInPeriod(userId, startDate, endDate).defaultIfEmpty(0L);
    }

    /** 以当前关注关系为准，每七天一组并包含统计当天 */
    @Override
    public Mono<AuthorFollowStatisticsVO> getAuthorFollowStatistics(Long userId, LocalDate asOf) {
        if (userId == null || userId <= 0) {
            return Mono.error(BusinessException.builder().httpStatus(HttpCode.BAD_REQUEST)
                .errorMessage(Messages.AUTHOR_FOLLOW_USER_ID_INVALID).build());
        }
        LocalDate endExclusive = asOf.plusDays(1);
        LocalDate firstStart = endExclusive.minusWeeks(4);
        LocalDate secondStart = endExclusive.minusWeeks(3);
        LocalDate thirdStart = endExclusive.minusWeeks(2);
        LocalDate fourthStart = endExclusive.minusWeeks(1);

        return focusRepository.countAuthorFollows(userId, firstStart.atStartOfDay(), secondStart.atStartOfDay(),
            thirdStart.atStartOfDay(), fourthStart.atStartOfDay(), endExclusive.atStartOfDay())
            .map(counts -> new AuthorFollowStatisticsVO(
                counts.totalAuthors(),
                counts.firstWeek() + counts.secondWeek() + counts.thirdWeek() + counts.fourthWeek(),
                List.of(
                    new Week(firstStart, secondStart.minusDays(1), counts.firstWeek()),
                    new Week(secondStart, thirdStart.minusDays(1), counts.secondWeek()),
                    new Week(thirdStart, fourthStart.minusDays(1), counts.thirdWeek()),
                    new Week(fourthStart, asOf, counts.fourthWeek()))));
    }

    /**
     * 实现查询关注关系数据用于Neo4j同步，全量时仅取最近限定条数
     */
    @Override
    public Mono<List<FocusSyncVO>> getNeo4jSyncFocus(String updatedAfter) {
        // 关注表数据量较大，全量同步仅取最近 NEO4J_SYNC_LIMIT 条，避免一次性加载全部导致耗时过长、连接/令牌超时
        if (updatedAfter == null || updatedAfter.isBlank()) {
            return focusRepository.findLatestForSync(Defaults.NEO4J_SYNC_LIMIT)
                .map(this::focusToVO)
                .collectList()
                .map(list -> list.isEmpty() ? new ArrayList<>() : list);
        }
        LocalDateTime after = LocalDateTime.parse(updatedAfter);
        return focusRepository.findLatestAfterForSync(after, Defaults.NEO4J_SYNC_LIMIT)
            .map(this::focusToVO)
            .collectList()
            .map(list -> list.isEmpty() ? new ArrayList<>() : list);
    }
    /**
     * 将关注记录分页结果批量补充用户信息并组装分页对象
     */
    private Mono<PageDTO<FocusUserVO>> buildPage(
        Flux<Focus> query,
        Mono<Long> total,
        long page,
        long size,
        Function<Focus, Long> relatedUserId) {
        Mono<List<FocusUserVO>> records = query.collectList().flatMap(focuses -> {
            Set<Long> userIds = focuses.stream().map(relatedUserId).collect(Collectors.toSet());
            return userRepository.findAllById(userIds)
                .collectMap(User::getId, Function.identity())
                .map(users -> toVOs(focuses, users, relatedUserId));
        });
        return Mono.zip(records, total).map(result -> {
            PageDTO<FocusUserVO> pageDTO = new PageDTO<>();
            pageDTO.setCurrent(page);
            pageDTO.setSize(size);
            pageDTO.setTotal(result.getT2());
            pageDTO.setRecords(result.getT1());
            return pageDTO;
        });
    }

    /** 将关注记录转换为粉丝 ID 分页结果 */
    private FocusFollowerIdsVO toFollowerIds(List<Focus> rows, int limit) {
        boolean hasMore = rows.size() > limit;
        List<Focus> page = hasMore ? rows.subList(0, limit) : rows;
        List<Long> ids = page.stream().map(Focus::getUserId).toList();
        long nextCursor = page.isEmpty() ? 0 : page.get(page.size() - 1).getId();
        return new FocusFollowerIdsVO(ids, nextCursor, hasMore);
    }

    /**
     * 将关注记录与用户信息映射为关注用户视图，用户缺失时抛404异常
     */
    private List<FocusUserVO> toVOs(
        List<Focus> focuses,
        Map<Long, User> users,
        Function<Focus, Long> relatedUserId) {
        return focuses.stream().map(focus -> {
            User user = users.get(relatedUserId.apply(focus));
            if (user == null) {
                throw BusinessException.builder().httpStatus(HttpCode.NOT_FOUND)
                    .errorMessage(Messages.UNDEFINED_USER).build();
            }
            FocusUserVO vo = BeanUtil.copyProperties(user, FocusUserVO.class);
            vo.setFocusedTime(focus.getCreatedTime());
            return vo;
        }).toList();
    }

    /**
     * 构造分页请求，页码从1起始转0起始并限制每页最大1000条
     */
    private PageRequest pageRequest(long page, long size) {
        return PageRequest.of((int) Math.max(0, page - 1), (int) Math.max(1, Math.min(size, 1000)));
    }

    /**
     * 关注实体转同步视图对象，字段名与数据库列名保持一致，用于 Neo4j 同步
     */
    private FocusSyncVO focusToVO(Focus focus) {
        return new FocusSyncVO(focus.getUserId(), focus.getFocusId(), focus.getCreatedTime());
    }

    /** 保存互动通知快照 */
    private Mono<Void> notifyInteraction(Focus relation, InteractionNotificationEvent.Type type,
        LocalDateTime occurredAt) {
        return userRepository.findById(relation.getUserId()).map(user -> user.getName())
            .defaultIfEmpty(Messages.NOTIFICATION_USER_PREFIX + relation.getUserId())
            .flatMap(name -> notificationOutboxService.enqueue(type, relation.getId(),
                new InteractionNotificationEvent(relation.getUserId(), name, relation.getFocusId(), relation.getId(),
                    null, null, null, null, DateTimeFormatter.ISO_LOCAL_DATE_TIME.format(occurredAt))));
    }

}
