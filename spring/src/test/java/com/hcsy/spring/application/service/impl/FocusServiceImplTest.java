package com.hcsy.spring.application.service.impl;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Set;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.data.domain.PageRequest;
import org.springframework.transaction.reactive.TransactionalOperator;

import com.hcsy.spring.application.service.NotificationOutboxService;
import com.hcsy.spring.common.constants.Defaults;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.constants.Messages;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.po.Focus;
import com.hcsy.spring.entity.po.User;
import com.hcsy.spring.entity.projection.AuthorFollowCounts;
import com.hcsy.spring.entity.vo.AuthorFollowStatisticsVO.Week;
import com.hcsy.spring.entity.vo.FocusSyncVO;
import com.hcsy.spring.infra.repository.FocusRepository;
import com.hcsy.spring.infra.repository.UserRepository;

import reactor.core.publisher.Flux;
import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class FocusServiceImplTest {

    private static final Long USER_ID = 3L;
    private static final Long TARGET_ID = 4L;
    private static final LocalDateTime CREATED_TIME = LocalDateTime.parse("2026-03-01T12:00:00");

    @Mock
    private FocusRepository focusRepository;
    @Mock
    private UserRepository userRepository;
    @Mock
    private TransactionalOperator transactionalOperator;

    private FocusServiceImpl focusService;

    @Mock
    private NotificationOutboxService notificationOutboxService;

    @BeforeEach
    void setUp() {
        focusService = new FocusServiceImpl(focusRepository, userRepository, transactionalOperator,
            notificationOutboxService);
    }

    @Test
    @DisplayName("四周关注统计使用连续的半开区间并返回零计数周")
    void authorFollowStatisticsIncludesTodayAndEmptyWeeks() {
        LocalDate asOf = LocalDate.of(2026, 12, 22);
        LocalDate start = LocalDate.of(2026, 11, 25);
        when(focusRepository.countAuthorFollows(USER_ID, start.atStartOfDay(),
            start.plusWeeks(1).atStartOfDay(), start.plusWeeks(2).atStartOfDay(),
            start.plusWeeks(3).atStartOfDay(), asOf.plusDays(1).atStartOfDay()))
            .thenReturn(Mono.just(new AuthorFollowCounts(9, 1, 0, 2, 3)));

        StepVerifier.create(focusService.getAuthorFollowStatistics(USER_ID, asOf))
            .assertNext(statistics -> {
                assertThat(statistics.totalAuthors()).isEqualTo(9);
                assertThat(statistics.newActiveFollows()).isEqualTo(6);
                assertThat(statistics.weeklyNewActiveFollows()).isEqualTo(List.of(
                    new Week(start, LocalDate.of(2026, 12, 1), 1),
                    new Week(LocalDate.of(2026, 12, 2), LocalDate.of(2026, 12, 8), 0),
                    new Week(LocalDate.of(2026, 12, 9), LocalDate.of(2026, 12, 15), 2),
                    new Week(LocalDate.of(2026, 12, 16), asOf, 3)));
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("无关注时仍返回四周零计数")
    void authorFollowStatisticsWithNoRelationsHasFourZeroCounts() {
        when(focusRepository.countAuthorFollows(any(), any(), any(), any(), any(), any()))
            .thenReturn(Mono.just(new AuthorFollowCounts(0, 0, 0, 0, 0)));

        StepVerifier.create(focusService.getAuthorFollowStatistics(USER_ID, LocalDate.of(2026, 12, 22)))
            .assertNext(statistics -> {
                assertThat(statistics.totalAuthors()).isZero();
                assertThat(statistics.newActiveFollows()).isZero();
                assertThat(statistics.weeklyNewActiveFollows()).extracting(Week::count).containsExactly(0L, 0L, 0L, 0L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("重复关注返回失败且不写入记录")
    void addFocusRejectsDuplicate() {
        when(focusRepository.existsByUserIdAndFocusId(USER_ID, TARGET_ID)).thenReturn(Mono.just(true));
        stubTransactional();

        StepVerifier.create(focusService.addFocus(USER_ID, TARGET_ID))
            .expectNext(false)
            .verifyComplete();

        verify(focusRepository, never()).save(any(Focus.class));
    }

    @Test
    @DisplayName("首次关注写入记录并返回成功")
    void addFocusPersistsNewRecord() {
        when(focusRepository.existsByUserIdAndFocusId(USER_ID, TARGET_ID)).thenReturn(Mono.just(false));
        stubTransactional();
        when(focusRepository.save(any(Focus.class))).thenAnswer(invocation -> {
            Focus saved = invocation.getArgument(0);
            saved.setId(1L);
            return Mono.just(saved);
        });
        when(userRepository.findById(USER_ID)).thenReturn(Mono.empty());
        when(notificationOutboxService.enqueue(any(), any(), any())).thenReturn(Mono.empty());

        StepVerifier.create(focusService.addFocus(USER_ID, TARGET_ID))
            .expectNext(true)
            .verifyComplete();

        ArgumentCaptor<Focus> captor = ArgumentCaptor.forClass(Focus.class);
        verify(focusRepository).save(captor.capture());
        assertThat(captor.getValue().getUserId()).isEqualTo(USER_ID);
        assertThat(captor.getValue().getFocusId()).isEqualTo(TARGET_ID);
        assertThat(captor.getValue().getCreatedTime()).isNotNull();
    }

    @Test
    @DisplayName("取消未关注的记录返回失败且不执行删除")
    void removeFocusRejectsMissingRecord() {
        when(focusRepository.findByUserIdAndFocusId(USER_ID, TARGET_ID)).thenReturn(Mono.empty());
        stubTransactional();

        StepVerifier.create(focusService.removeFocus(USER_ID, TARGET_ID))
            .expectNext(false)
            .verifyComplete();

        verify(focusRepository, never()).deleteRelationById(any());
    }

    @Test
    @DisplayName("关注列表按被关注用户装配用户名与关注时间")
    void listUserFocusesMapsTargetUser() {
        when(focusRepository.findByUserIdOrderByCreatedTimeDesc(USER_ID, PageRequest.of(0, 10)))
            .thenReturn(Flux.just(focus()));
        when(focusRepository.countByUserId(USER_ID)).thenReturn(Mono.just(1L));
        when(userRepository.findAllById(Set.of(TARGET_ID)))
            .thenReturn(Flux.just(user(TARGET_ID, "bob")));

        StepVerifier.create(focusService.listUserFocuses(USER_ID, 1, 10))
            .assertNext(page -> {
                assertThat(page.getTotal()).isEqualTo(1L);
                assertThat(page.getRecords()).hasSize(1);
                assertThat(page.getRecords().get(0).getId()).isEqualTo(TARGET_ID);
                assertThat(page.getRecords().get(0).getName()).isEqualTo("bob");
                assertThat(page.getRecords().get(0).getFocusedTime()).isEqualTo(CREATED_TIME);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("并发取消未删除关注关系时不发送通知")
    void removeFocusSkipsNotificationWhenNoRowWasDeleted() {
        Focus relation = focus();
        relation.setId(1L);
        when(focusRepository.findByUserIdAndFocusId(USER_ID, TARGET_ID)).thenReturn(Mono.just(relation));
        when(focusRepository.deleteRelationById(1L)).thenReturn(Mono.just(0));
        stubTransactional();

        StepVerifier.create(focusService.removeFocus(USER_ID, TARGET_ID))
            .expectNext(false)
            .verifyComplete();

        verify(notificationOutboxService, never()).enqueue(any(), any(), any());
    }

    @Test
    @DisplayName("关注列表存在已删除用户时返回未找到")
    void listUserFocusesRejectsMissingTargetUser() {
        when(focusRepository.findByUserIdOrderByCreatedTimeDesc(USER_ID, PageRequest.of(0, 10)))
            .thenReturn(Flux.just(focus()));
        when(focusRepository.countByUserId(USER_ID)).thenReturn(Mono.just(1L));
        when(userRepository.findAllById(Set.of(TARGET_ID))).thenReturn(Flux.empty());

        StepVerifier.create(focusService.listUserFocuses(USER_ID, 1, 10))
            .expectErrorMatches(error -> isBusinessError(error, HttpCode.NOT_FOUND, Messages.UNDEFINED_USER))
            .verify();
    }

    @Test
    @DisplayName("时间段内没有新增关注时返回零")
    void getFollowersInPeriodDefaultsToZero() {
        LocalDateTime start = LocalDateTime.parse("2026-03-01T00:00:00");
        LocalDateTime end = LocalDateTime.parse("2026-04-01T00:00:00");
        when(focusRepository.countFollowersInPeriod(USER_ID, start, end)).thenReturn(Mono.empty());

        StepVerifier.create(focusService.getFollowersInPeriod(USER_ID, start, end))
            .expectNext(0L)
            .verifyComplete();
    }

    @Test
    @DisplayName("全量同步关注时按上限抓取最近记录并转换关系视图")
    void getNeo4jSyncFocusUsesLimitedLatestQuery() {
        when(focusRepository.findLatestForSync(Defaults.NEO4J_SYNC_LIMIT)).thenReturn(Flux.just(focus()));

        StepVerifier.create(focusService.getNeo4jSyncFocus(null))
            .assertNext(list -> {
                assertThat(list).hasSize(1);
                FocusSyncVO vo = list.get(0);
                assertThat(vo.getUserId()).isEqualTo(USER_ID);
                assertThat(vo.getFocusId()).isEqualTo(TARGET_ID);
                assertThat(vo.getCreatedTime()).isEqualTo(CREATED_TIME);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("作者粉丝游标分页只返回本页粉丝并提供下一游标")
    void getFollowerIdsReturnsCursorPage() {
        Focus first = new Focus();
        first.setId(11L);
        first.setUserId(20L);
        Focus second = new Focus();
        second.setId(12L);
        second.setUserId(21L);
        Focus third = new Focus();
        third.setId(13L);
        third.setUserId(22L);
        when(focusRepository.findFollowerIdsAfterId(TARGET_ID, 10L, 3))
            .thenReturn(Flux.just(first, second, third));

        StepVerifier.create(focusService.getFollowerIds(TARGET_ID, 10L, 2))
            .assertNext(page -> {
                assertThat(page.getIds()).containsExactly(20L, 21L);
                assertThat(page.getNextCursor()).isEqualTo(12L);
                assertThat(page.isHasMore()).isTrue();
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("作者粉丝游标参数超出范围时拒绝查询")
    void getFollowerIdsRejectsInvalidLimit() {
        StepVerifier.create(focusService.getFollowerIds(TARGET_ID, 0L, 501))
            .expectErrorMatches(
                error -> isBusinessError(error, HttpCode.BAD_REQUEST, Messages.FOLLOWER_CURSOR_PARAM_INVALID))
            .verify();

        verify(focusRepository, never()).findFollowerIdsAfterId(any(Long.class), any(Long.class), anyInt());
    }

    private void stubTransactional() {
        when(transactionalOperator.transactional(any(Mono.class)))
            .thenAnswer(invocation -> invocation.getArgument(0));
    }

    private Focus focus() {
        Focus focus = new Focus();
        focus.setUserId(USER_ID);
        focus.setFocusId(TARGET_ID);
        focus.setCreatedTime(CREATED_TIME);
        return focus;
    }

    private User user(Long id, String name) {
        User user = new User();
        user.setId(id);
        user.setName(name);
        user.setRole("user");
        return user;
    }

    private boolean isBusinessError(Throwable error, int expectedStatus, String expectedMessage) {
        return error instanceof BusinessException businessException
            && businessException.getHttpStatus() == expectedStatus
            && expectedMessage.equals(businessException.getErrorMessage());
    }
}
