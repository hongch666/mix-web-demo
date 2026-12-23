package com.hcsy.spring.web.controller;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.when;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import com.hcsy.spring.application.service.FocusService;
import com.hcsy.spring.common.constants.HttpCode;
import com.hcsy.spring.common.exceptions.BusinessException;
import com.hcsy.spring.entity.dto.FocusDTO;
import com.hcsy.spring.entity.dto.PageDTO;
import com.hcsy.spring.entity.vo.AuthorFollowStatisticsVO;
import com.hcsy.spring.entity.vo.FocusFollowerIdsVO;
import com.hcsy.spring.entity.vo.FocusSyncVO;
import com.hcsy.spring.entity.vo.FocusUserVO;

import reactor.core.publisher.Mono;
import reactor.test.StepVerifier;

@ExtendWith(MockitoExtension.class)
class FocusControllerTest {

    @Mock
    private FocusService focusService;
    @InjectMocks
    private FocusController controller;

    @Test
    @DisplayName("内部获取作者粉丝ID返回游标分页结果")
    void getFollowerIdsReturnsCursorPage() {
        FocusFollowerIdsVO vo = new FocusFollowerIdsVO(List.of(1L, 2L), 2L, true);
        when(focusService.getFollowerIds(9L, 0L, 500)).thenReturn(Mono.just(vo));

        StepVerifier.create(controller.getFollowerIds(9L, 0L, 500))
            .assertNext(result -> {
                assertThat(result.getCode()).isEqualTo(HttpCode.OK);
                assertThat(result.getData().getIds()).containsExactly(1L, 2L);
            })
            .verifyComplete();
    }

    @Test
    @DisplayName("新增关注成功返回成功结果")
    void addFocusReturnsSuccess() {
        when(focusService.addFocus(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.addFocus(new FocusDTO(1L, 2L)))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("重复关注返回冲突错误")
    void addFocusReturnsConflictWhenFailed() {
        when(focusService.addFocus(1L, 2L)).thenReturn(Mono.just(false));

        StepVerifier.create(controller.addFocus(new FocusDTO(1L, 2L)))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("取消关注成功返回成功结果")
    void removeFocusReturnsSuccess() {
        when(focusService.removeFocus(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.removeFocus(1L, 2L))
            .assertNext(result -> assertThat(result.getCode()).isEqualTo(HttpCode.OK))
            .verifyComplete();
    }

    @Test
    @DisplayName("取消不存在的关注返回冲突错误")
    void removeFocusReturnsConflictWhenFailed() {
        when(focusService.removeFocus(1L, 2L)).thenReturn(Mono.just(false));

        StepVerifier.create(controller.removeFocus(1L, 2L))
            .expectErrorSatisfies(error -> assertThat(((BusinessException) error).getHttpStatus())
                .isEqualTo(HttpCode.CONFLICT))
            .verify();
    }

    @Test
    @DisplayName("查询关注状态返回布尔包装")
    void isFocusedReturnsCheck() {
        when(focusService.isFocused(1L, 2L)).thenReturn(Mono.just(true));

        StepVerifier.create(controller.isFocused(1L, 2L))
            .assertNext(result -> assertThat(result.getData().getFocused()).isTrue())
            .verifyComplete();
    }

    @Test
    @DisplayName("分页查询用户关注与粉丝列表")
    void listFocusesAndFollowersReturnPages() {
        PageDTO<FocusUserVO> page = new PageDTO<>();
        page.setTotal(3L);
        page.setRecords(List.of(new FocusUserVO()));
        when(focusService.listUserFocuses(1L, 1, 10)).thenReturn(Mono.just(page));
        when(focusService.listUserFollowers(1L, 1, 10)).thenReturn(Mono.just(page));

        StepVerifier.create(controller.listUserFocuses(1L, 1, 10))
            .assertNext(result -> {
                assertThat(result.getData().getTotal()).isEqualTo(3L);
                assertThat(result.getData().getList()).hasSize(1);
            })
            .verifyComplete();
        StepVerifier.create(controller.listUserFollowers(1L, 1, 10))
            .assertNext(result -> assertThat(result.getData().getTotal()).isEqualTo(3L))
            .verifyComplete();
    }

    @Test
    @DisplayName("关注数与粉丝数查询返回数量包装")
    void countEndpointsReturnCounts() {
        when(focusService.getFocusCountByUserId(1L)).thenReturn(Mono.just(4L));
        when(focusService.getFollowerCountByUserId(1L)).thenReturn(Mono.just(5L));

        StepVerifier.create(controller.getFocusCount(1L))
            .assertNext(result -> assertThat(result.getData().getCount()).isEqualTo(4L))
            .verifyComplete();
        StepVerifier.create(controller.getFollowerCount(1L))
            .assertNext(result -> assertThat(result.getData().getCount()).isEqualTo(5L))
            .verifyComplete();
    }

    @Test
    @DisplayName("内部统计与同步接口返回对应数据")
    void internalEndpointsReturnData() {
        when(focusService.getFollowerCountByUserId(1L)).thenReturn(Mono.just(5L));
        when(focusService.getFollowersInPeriod(1L, LocalDateTime.of(2026, 1, 1, 0, 0),
            LocalDateTime.of(2026, 1, 2, 0, 0))).thenReturn(Mono.just(2L));
        AuthorFollowStatisticsVO stats = new AuthorFollowStatisticsVO(3L, 1L, List.of());
        LocalDate asOf = LocalDate.of(2026, 1, 3);
        when(focusService.getAuthorFollowStatistics(1L, asOf)).thenReturn(Mono.just(stats));
        List<FocusSyncVO> sync = List.of(new FocusSyncVO());
        when(focusService.getNeo4jSyncFocus("2026-01-01")).thenReturn(Mono.just(sync));

        StepVerifier.create(controller.getFollowerCountInternal(1L))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(5L))
            .verifyComplete();
        StepVerifier.create(controller.getFollowersInPeriod(1L, LocalDateTime.of(2026, 1, 1, 0, 0),
            LocalDateTime.of(2026, 1, 2, 0, 0)))
            .assertNext(result -> assertThat(result.getData()).isEqualTo(2L))
            .verifyComplete();
        StepVerifier.create(controller.getAuthorFollowStatistics(1L, asOf))
            .assertNext(result -> assertThat(result.getData()).isSameAs(stats))
            .verifyComplete();
        StepVerifier.create(controller.getNeo4jSyncFocus("2026-01-01"))
            .assertNext(result -> assertThat(result.getData()).hasSize(1))
            .verifyComplete();
    }
}
